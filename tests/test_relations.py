"""Cross-language references use disposable source files, never an application runtime."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from baliza import planning, project_map, relations
from baliza.__main__ import main
from baliza.portable import Project


API = """from fastapi import FastAPI
app = FastAPI()
@app.get("/orders")
def list_orders():
    return db.execute("SELECT * FROM orders")
@app.post("/orders")
def add_order():
    db.execute("INSERT INTO orders VALUES (?)", (1,))
@app.get("/orders/{id}")
async def get_order(id): pass
raise RuntimeError("never execute")
"""


class Relations(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def project(self, files):
        for path, text in files.items():
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text, encoding="utf8")
        return Project(self.root, persist=False)

    def cli(self, *args):
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(main(["--root", str(self.root), "--portable", *args]), 0)
        return out.getvalue()

    def test_fetch_axios_and_decorators_are_bidirectional_and_symbol_specific(self):
        project = self.project({"api.py": API, "client.ts": """
export async function list() {
    return fetch("/orders?token=opaque");
}
export function save(item: Order) {
    return fetch("/orders", {
      headers: {method: "GET"},
      method: "post",
      body: JSON.stringify(item),
    });
}
const order = (id: number) => axios.get<Order>(`/orders/${id}`);
"""})
        links = relations.edges(project)
        self.assertEqual([(e["line"], e["name"], e["target_line"], e["confidence"]) for e in links], [
            (3, "GET /orders", 3, "high"), (6, "POST /orders", 6, "high"),
            (12, "GET /orders/{id}", 9, "candidate")])
        self.assertNotIn("opaque", str(links))
        self.assertEqual(project.query("api.py", "get_order")["relations"], [links[2]])
        self.assertEqual(project.query("api.py", "list_orders")["relations"], [links[0]])
        self.assertEqual(project.query("client.ts", "save")["relations"], [links[1]])

    def test_external_quoted_computed_and_wrong_method_requests_are_not_local_evidence(self):
        project = self.project({"api.py": API, "client.js": """
// fetch("/orders")
/* axios.get('/orders') */
const x = "fetch('/orders')";
const y = `axios.get('/orders')`;
fetch("https://elsewhere.invalid/orders");
fetch("//external.invalid/orders");
fetch("/orders" + path);
fetch("/orders", options);
fetch("/orders", {method});
fetch("/orders", {method: verb});
fetch("/orders", {method: "GET", ...overrides});
fetch("/orders", {method: "delete"});
fetch("/orders", {method: "GET", method: "POST"});
fetch("/orders", {method: "GET"} || overrides);
axios.delete('/orders');
other.fetch('/orders');
fetch('/orders/${id}');
"""})
        self.assertEqual(relations.edges(project), [])
        self.assertNotIn("relations", project.query("api.py"))

    def test_ambiguous_routes_and_dynamic_overlap_are_not_chosen_by_order(self):
        project = self.project({"api.py": API, "other.py": API,
                                "web.js": "fetch('/orders'); axios.post('/orders');"})
        self.assertFalse(relations.edges(project))
        project = self.project({"other.py": API.replace("/orders", "/new"),
                                "web.js": "fetch('/orders/me');", "api.py": API + """
@app.get("/orders/me")
def mine(): pass
"""})
        self.assertFalse(relations.edges(project))

    def test_shadowed_clients_custom_origins_and_plain_markup_are_not_calls(self):
        project = self.project({"api.py": API,
                                "client.js": "function request(fetch) { return fetch('/orders'); }",
                                "local.ts": "import axios from './local'; axios.get('/orders');",
                                "remote.js": "axios.get('/orders', {'baseURL': 'https://example.invalid'})",
                                "copy.vue": "<div>fetch('/orders')</div>",
                                "script.vue": "<script>fetch('/orders')</script>"})
        self.assertEqual([r["source"] for r in relations.edges(project)], ["script.vue"])

    def test_only_unique_sql_definitions_are_candidates_and_no_queries_escape(self):
        project = self.project({"api.py": API, "schema.sql": """
-- CREATE TABLE orders(id);
CREATE TABLE IF NOT EXISTS orders(id integer);
CREATE TABLE shop.items(id integer, note text);
CREATE TABLE other.items(id integer);
""", "db.ts": """
db.query("SELECT * FROM shop.items JOIN orders ON id=1 WHERE note='opaque'");
db.query("SELECT * FROM items");
db.query("SELECT 'FROM orders'");
tool.run("get item from orders");
db.query(`SELECT * FROM ${table}`);
""", "setup.py": 'db.execute("CREATE TABLE payments(id int)")',
                                "log.js": 'db.prepare("UPDATE payments SET id = 2");'})
        links = relations.edges(project)
        self.assertNotIn("opaque", str(links))
        self.assertTrue(all(r["kind"] == "database" and r["confidence"] == "candidate" for r in links))
        self.assertCountEqual([(r["source"], r["line"], r["name"], r["target_line"]) for r in links],
                              [("api.py", 5, "orders", 3), ("api.py", 8, "orders", 3),
                               ("db.ts", 2, "shop.items", 4), ("db.ts", 2, "orders", 3),
                               ("log.js", 1, "payments", 1)])
        self.assertEqual(len(project.query("schema.sql", "orders")["relations"]), 3)
        other = self.project({"copy.sql": "CREATE TABLE orders(id int);"})
        self.assertNotIn("orders", [r["name"] for r in relations.edges(other)])

    def test_contract_language_disambiguates_but_duplicate_implementations_do_not(self):
        project = self.project({"api.py": "def save(): pass", "web.ts": "export function save() {}",
                                "ops.sema": """module store {
 task checkout {
  impl {
   python: api.save
   typescript: web.save
   javascript: web.save
   /*
   python: obsolete.save
   */
  }
 }
}
"""})
        self.assertCountEqual([(r["source"], r["target_line"], r["name"]) for r in relations.edges(project)],
                              [("api.py", 4, "store.checkout"), ("web.ts", 5, "store.checkout")])
        self.assertEqual(project.overview()["contracts"], 2)
        self.assertEqual(project.query("web.ts", "save")["contracts"][0]["line"], 5)
        document = project_map.generate(project, project.overview(), [], language="en").decode()
        self.assertIn("`ops.sema:4` → `api.py:1`", document)
        self.assertIn("`ops.sema:5` → `web.ts:1`", document)
        plan = planning.plan(project, files=["api.py"])
        self.assertCountEqual([r["source"] for r in plan["relations"]], ["api.py", "web.ts"])
        updated = self.project({"duplicate.py": "def save(): pass"})
        self.assertEqual([r["source"] for r in relations.edges(updated)], ["web.ts"])
        self.assertEqual(updated.query("api.py", "save")["contracts"], [])

    def test_script_calls_never_run_or_expose_arguments(self):
        project = self.project({"runner.mjs": """import { spawn } from 'node:child_process';
spawn('python3', ['./scripts/run.py', 'opaque']);
spawn('python3', ['../scripts/run.py']);
spawn('python3', [filename]);
""", "scripts/run.py": """import subprocess
subprocess.run(["node", "runner.mjs", "opaque"])
subprocess.run(["node", "runner.mjs"], cwd=another)
""", "fake.js": "spawn('python', ['scripts/run.py']);"})
        links = relations.edges(project)
        self.assertNotIn("opaque", str(links))
        self.assertEqual([(r["source"], r["line"], r["target"], r["kind"]) for r in links],
                         [("runner.mjs", 2, "scripts/run.py", "process"),
                          ("scripts/run.py", 2, "runner.mjs", "process")])

    def test_ignored_definitions_never_link_and_reuse_recomputes_links(self):
        project = self.project({"private/api.py": API, ".gitignore": "private/\n", "client.js": "fetch('/orders')"})
        self.assertFalse(relations.edges(project))
        self.assertFalse((self.root / ".baliza").exists())
        updated = Project(self.root, snapshot=({**project.files, "api.py": API}, []), reuse=project)
        self.assertEqual(len(relations.edges(updated)), 1)
        with patch("baliza.relations._build", side_effect=AssertionError("rebuilt graph")):
            self.assertEqual(updated.query("client.js")["relations"][0]["target"], "api.py")
            self.assertFalse(relations.edges(project))

    def test_cli_limits_totals_and_text_output(self):
        project = self.project({"api.py": API, "client.js": "fetch('/orders');\n" * 7})
        self.assertEqual(len(project.query("api.py")["relations"]), 5)
        args = ("impact", "api.py", "--symbol", "list_orders", "--limit", "2")
        data = json.loads(self.cli(*args, "--json"))
        self.assertEqual((len(data["relations"]), data["totals"]["relations"]), (2, 7))
        self.assertEqual(len(json.loads(self.cli(*args, "--json", "--full"))["relations"]), 7)
        self.assertIn("client.js:1 → api.py:3 (high)", self.cli(*args))
