"""Exercise task scope, omission, evidence and context using small synthetic projects."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from isolated_profile import isolate_preferences
from baliza.__main__ import main


class Planning(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text(text, encoding="utf8")

    def cli(self, *args, expected=0):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            status = main(["--root", str(self.root), *args])
        self.assertEqual(status, expected, err.getvalue())
        return (err if expected else out).getvalue()

    def plan(self, *args):
        return json.loads(self.cli("plan", *args, "--json"))

    def orders(self):
        self.write("api.py", """from fastapi import FastAPI
app = FastAPI()
@app.get("/api/orders")
def list_orders(store_id=1):
    return db.execute("SELECT * FROM orders LIMIT 1")
raise RuntimeError("do not run")
""")
        self.write("web.ts", 'export function lookup() { return fetch("/api/orders?token=opaque"); }')
        self.write("schema.sql", "CREATE TABLE orders (id INT, sku TEXT UNIQUE);")
        self.write("tests/test_orders.py", "from api import list_orders\ndef test_orders():\n    assert list_orders()\n")
        self.write("orders.sema", "module orders {\n task list {\n python: api.list_orders\n }\n}\n")

    def test_task_links_contracts_assumptions_tests_and_client_without_executing(self):
        self.orders()
        args = ("Múltiplas lojas", "--term", "orders", "--scope", "store_id")
        data = self.plan(*args)
        self.assertEqual(data["status"], "planned")
        self.assertEqual({c["kind"] for c in data["contracts"]}, {"route", "contract", "database"})
        self.assertEqual({c["kind"] for c in data["relations"]}, {"http", "database", "contract"})
        self.assertEqual(data["tests"][0]["path"], "tests/test_orders.py")
        self.assertEqual({a["kind"] for a in data["assumptions"]}, {"fixed_scope", "scope_query", "unique"})
        self.assertTrue(all(a["suggested_test"] and a["confidence"]=="candidate" for a in data["assumptions"]))
        self.assertTrue(all(s["line"] > 0 and (self.root/s["path"]).is_file() for s in data["steps"]))
        self.assertNotIn("opaque", str(data))
        self.assertNotIn("SELECT *", str(data))
        message = self.cli("plan", *args)
        self.assertIn("web.ts:1 -> api.py:3", message)
        self.assertIn("api.py:5", message)
        self.assertFalse((self.root/".baliza").exists())

    def test_no_unrelated_backlog_for_unmatched_task(self):
        self.write("complex.py", "def work(x):\n" + "    if x: return 1\n"*17)
        self.assertEqual(self.plan("unicorn migration")["status"], "no_match")
        self.assertEqual(self.plan()["priorities"][0]["path"], "complex.py")

    def test_new_partition_key_without_existing_names_finds_literal_sql(self):
        self.write("store.js", """db.query("SELECT * FROM docs WHERE kind='active' LIMIT 1");
db.query("SELECT * FROM docs WHERE tenant_id=?");
db.query("SELECT * FROM docs " + where);
db.query(`SELECT * FROM docs WHERE $`);
""".replace("WHERE $", "WHERE $" + "{filters}"))
        self.write("schema.sql", "CREATE UNIQUE INDEX by_tenant ON docs(tenant_id, slug);")
        data = self.plan("--scope", "tenant_id", "--limit", "10")
        self.assertEqual([(a["kind"], a["line"]) for a in data["assumptions"]],
                         [("scope_query", 1), ("single_row", 1)])
        self.assertNotIn("active", str(data))

    def test_introducing_a_new_key_can_surface_evidence_without_a_text_match(self):
        self.write("worker.py", 'db.execute("UPDATE items SET price=5")')
        report = self.plan("--scope", "partition_id")
        self.assertEqual(report["anchors"][0]["via"], "scope_candidate")
        self.assertEqual(report["assumptions"][0]["operation"], "UPDATE")

    def test_many_queries_in_one_file_do_not_hide_other_affected_sources(self):
        self.write("a.py", 'db.execute("SELECT * FROM orders")\n'*65)
        self.write("b.py", 'db.execute("SELECT * FROM tickets")')
        report = self.plan("--scope", "region_id")
        self.assertEqual([item["path"] for item in report["assumptions"]], ["a.py", "b.py"])

    def test_strings_comments_and_route_query_parameters_are_not_evidence(self):
        self.write("web.js", 'let n=4; // customeridentifier\n')
        self.write("api.py", 'from fastapi import FastAPI\napp=FastAPI()\n@app.get("/orders?token=synthetic")\n'
                             'def lookup():\n    sample = "customeridentifier"\n    return sample\n')
        self.assertEqual(self.plan("customeridentifier")["status"], "no_match")
        self.assertNotIn("synthetic", str(self.plan("--file", "api.py")))

    def test_scope_limits_ignore_comments_strings_and_range_guards(self):
        self.write("worker.py", """# branch_id = 1
def run(branch_id):
    if branch_id <= 0:
        raise ValueError()
    return db.execute("SELECT * FROM task WHERE branch_id=?")
""")
        self.write("other.js", """// branch_id=1
const sample = "fake[0]";
const value = branches[0];
""")
        report = self.plan("--scope", "branch_id", "--file", "other.js")
        self.assertEqual([a["kind"] for a in report["assumptions"]], ["first_item", "boundary"])
        self.assertEqual(report["assumptions"][0]["line"], 3)

    def test_explicit_file_follows_two_hops_and_limits_results(self):
        self.write("page.ts", 'import {lookup} from "./web";\nexport function open(){ return lookup(); }')
        self.orders()
        data = self.plan("--file", "page.ts", "--limit", "1")
        self.assertEqual(data["tests"][0]["path"], "tests/test_orders.py")
        self.assertEqual(data["anchors"][0]["path"], "page.ts")
        self.assertEqual(len(data["contracts"]), 1)
        self.assertGreater(data["totals"]["contracts"], 1)

    def test_unrelated_neighbor_does_not_hide_seed_truncation(self):
        self.write("helper.py", "x=1")
        for i in range(7):
            self.write(f"invoice_{i}.py", "import helper" if i == 0 else "x=1")
        self.assertTrue(self.plan("invoice")["bounded"])

    def test_partial_or_ignored_sources_and_invalid_input(self):
        self.orders()
        self.write(".gitignore", "private/\n")
        self.write("private/hidden.py", 'secret = "x"')
        (self.root/"other.py").write_bytes(b"\0")
        result = self.plan("hidden")
        self.assertTrue(result["partial"])
        self.assertEqual(result["status"], "no_match")
        for args in (("--file", "private/hidden.py"), ("--scope", "../bad"), ("--limit", "21")):
            self.cli("plan", *args, expected=2)

    def test_repeated_text_is_silent_without_hiding_a_changed_contract(self):
        self.orders()
        self.cli("preference", "--answer", "Yes", "--apply")
        args = ("plan", "orders", "--session", "local")
        first = self.cli(*args)
        self.assertIn("GET /api/orders", first)
        self.assertEqual(self.cli(*args), "")
        self.assertEqual(self.cli(*args, "--full"), first)
        self.write("api.py", 'from fastapi import FastAPI\napp=FastAPI()\n@app.post("/api/orders")\ndef save(): pass\n')
        changed = self.cli(*args)
        self.assertIn("POST /api/orders", changed)
        self.assertNotIn("web.ts:1 -> api.py:3", changed)

    def test_generated_map_includes_bounded_connections_and_never_includes_query_parameters(self):
        self.orders()
        self.cli("preference", "--answer", "Yes", "--apply")
        doc = (self.root/"docs/BALIZA.md").read_text(encoding="utf8")
        self.assertIn("Component connections", doc)
        self.assertIn("web.ts:1", doc)
        self.assertIn("api.py:3", doc)
        self.assertNotIn("opaque", doc)
        self.assertEqual(json.loads(self.cli("sync"))["status"], "current")
