import json
import unittest

from lab.metrics import inspect_tree


class SnapshotTests(unittest.TestCase):
    def test_http_transport_precedes_internal_dispatcher(self):
        files={"web/ui.js":"fetch('/api/' + path)", "service.py":"if path.startswith('/api/'): pass",
               "server.py":"""class Transport(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/api/'): dispatch()
"""}
        self.assertEqual(inspect_tree(files)['graph_links'],[['web/ui.js','server.py','http']])
        files['second.py']=files['server.py']
        self.assertEqual(inspect_tree(files)['graph_links'],[])

    def test_server_allowlist(self):
        m=inspect_tree({"app.py":"""ROOT = os.path.dirname(os.path.abspath(__file__))
if parsed.path in ("/", "/index.html", "/app.js"):
    with open(os.path.join(ROOT, name), "rb") as f: content=f.read()
""","index.html":"<script src='/app.js'></script>","app.js":""})
        self.assertEqual(m['graph_links'],[['app.py','app.js','asset'],['app.py','index.html','asset'],
                                           ['index.html','app.js','asset']])

    def test_server_mapping_against_local_web_root(self):
        files={"pkg/server.py":"""WEB = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'web')
filename = {'/': 'index.html', '/app.js': 'app.js'}.get(url)
with open(os.path.join(WEB,filename), 'rb') as f: pass
""","web/app.js":"","web/index.html":'<script src="/app.js"></script>',"app.js":""}
        self.assertEqual(inspect_tree(files)['graph_links'],[
            ['pkg/server.py','web/app.js','asset'],['pkg/server.py','web/index.html','asset'],
            ['web/index.html','web/app.js','asset']])

    def test_web_links_are_distinct_from_the_import_graph(self):
        files = {
            "app.py": """routes = {"/": ("web/index.html", "text/html"),
                "/client.js": ("web/app.js", "text/javascript"),
                "/styles.css": "web/styles.css"}
if path.startswith('/api/'): handle(path)
""",
            "web/index.html": """<script src="/client.js?v=2"></script>
                <link rel="stylesheet" href="./styles.css#colors">
                <script src="https://example.invalid/app.js"></script>""",
            "web/styles.css": "body{}",
            "web/app.js": """const escape = /['"]/g;
                const response = await fetch('/api' + path, options)""",
        }
        result = inspect_tree(files)
        self.assertEqual(result["graph_links"], [
            ["app.py", "web/app.js", "asset"],
            ["app.py", "web/index.html", "asset"],
            ["app.py", "web/styles.css", "asset"],
            ["web/app.js", "app.py", "http"],
            ["web/index.html", "web/app.js", "asset"],
            ["web/index.html", "web/styles.css", "asset"],
        ])
        self.assertEqual(result["graph_nodes"], result["details"]["module_lines"])
        self.assertEqual(result["edges"], [])
        self.assertEqual(result["cycles"], 0)

    def test_package_and_test_relationships(self):
        files = {
            "pkg/__init__.py": "",
            "pkg/api.py": "from .store import db",
            "pkg/store.py": "db = None",
            "tests/test_api.py": "from pkg import api\n\nfrom pkg.store import db",
            "web/app.js": "let x = 1",
            "web/app.test.js": "import './app.js'",
            "README.md": "",
        }
        result = inspect_tree(files)
        self.assertEqual(result["graph_links"], [
            ["pkg/api.py", "pkg/__init__.py", "package"],
            ["pkg/api.py", "pkg/store.py", "import"],
            ["pkg/store.py", "pkg/__init__.py", "package"],
            ["tests/test_api.py", "pkg/api.py", "test"],
            ["tests/test_api.py", "pkg/store.py", "test"],
            ["web/app.test.js", "web/app.js", "test"],
        ])
        self.assertEqual(result["graph_nodes"]["tests/test_api.py"], 2)
        self.assertEqual(result["graph_nodes"]["pkg/__init__.py"], 0)
        self.assertNotIn("README.md", result["graph_nodes"])
        self.assertEqual(result["edges"], [["pkg/api.py", "pkg/store.py"]])
        self.assertEqual(result["lines"], 3)
        self.assertEqual(result["prod"], 4)

    def test_unknown_and_ambiguous_web_targets_are_omitted(self):
        files = {
            "app.py": "if url == '/api/login': pass",
            "web/index.html": """<!-- <script src="app.js"></script> -->
                <script src="//example.invalid/app.js"></script>
                <script src="/missing.js"></script>
                <link rel="preload" href="app.js">""",
            "web/app.js": """// fetch('/api')
                /* await fetch('/api/me') */
                const sample = "fetch('/api/me')";
                fetch('/apiary'); fetch('https://example.invalid/api');""",
        }
        self.assertEqual(inspect_tree(files)["graph_links"], [])
        files["web/app.js"] = "fetch(`/api/items/${id}`)"
        self.assertEqual(inspect_tree(files)["graph_links"], [["web/app.js", "app.py", "http"]])
        files["alt.py"] = "@app.get('/api/data')\ndef data(): pass"
        self.assertEqual(inspect_tree(files)["graph_links"], [])

    def test_packages_cycles_and_order(self):
        files = {
            "main.py": "from pkg import store\nimport sqlite3\nimport pkg.store",
            "pkg/__init__.py": "from .store import save",
            "pkg/store.py": "from .views import page\nfrom . import log",
            "pkg/views/__init__.py": "from ..store import save",
            "pkg/log.py": "import pkg.store",
            "unused.py": "import unused",
        }
        result = inspect_tree(files)
        self.assertEqual(result["edges"], [
            ["main.py", "pkg/store.py"],
            ["pkg/__init__.py", "pkg/store.py"],
            ["pkg/log.py", "pkg/store.py"],
            ["pkg/store.py", "pkg/log.py"],
            ["pkg/store.py", "pkg/views/__init__.py"],
            ["pkg/views/__init__.py", "pkg/store.py"],
            ["unused.py", "unused.py"],
        ])
        self.assertEqual(result["cycles"], 2)
        self.assertEqual(result["details"]["cycle_groups"], [
            ["pkg/log.py", "pkg/store.py", "pkg/views/__init__.py"], ["unused.py"],
        ])
        self.assertEqual(json.dumps(result), json.dumps(inspect_tree(dict(reversed(files.items())))))

    def test_js_references_and_test_separation(self):
        result = inspect_tree({
            "web/app.js": """import { util } from './util.js?v=2'
                import './ui/panel'
                const sample = "import './fake.js'"
                // require('./fake.js')
                /* export * from './fake.js' */
                import 'external'""",
            "web/util.js": "export * from './ui/panel.js'",
            "web/ui/panel.js": "import('../app.js')",
            "web/fake.js": "",
            "web/app.test.js": "import './app.js'",
            "web/index.html": "<h1>Hello</h1>",
            "web/style.css": "body {}\n \n",
            "docs/demo.py": "import unused",
            "README.md": "# Demo",
            "tests/sample.py": "class TestWeb:\n    async def test_load(self): pass",
            "test_unit.py": "def test_ok(): pass\ndef helper(): pass",
        })
        self.assertEqual(result["prod"], 6)
        self.assertEqual(result["tests"], 2)
        self.assertEqual(result["functions"], 0)
        self.assertEqual(result["lines"], 10)
        self.assertEqual(result["largest"], 6)
        self.assertEqual(result["cycles"], 1)
        self.assertEqual(result["edges"], [
            ["web/app.js", "web/ui/panel.js"], ["web/app.js", "web/util.js"],
            ["web/ui/panel.js", "web/app.js"], ["web/util.js", "web/ui/panel.js"],
        ])

    def test_exact_bodies_and_branch_scores(self):
        body = "    if x and y:\n        return 1\n    return 0"
        result = inspect_tree({
            "a.py": f"def first(x,y):\n{body}\ndef second(x,y):\n    'Doc'\n{body}",
            "b.py": f"async def third(x,y):\n{body}",
            "c.py": "def changed(x,y):\n" + body.replace("1", "2"),
            "d.py": "def small(): return 0\ndef tiny(): return 0",
            "tests/test_a.py": f"def test_first(x,y):\n{body}",
        })
        self.assertEqual(result["functions"], 6)
        self.assertEqual(result["complexity"], 3)
        self.assertEqual(result["duplicates"], 2)
        self.assertEqual(result["details"]["duplicate_bodies"],
                         [["a.py:1 first", "a.py:5 second", "b.py:1 third"]])

    def test_empty_and_partial_snapshots(self):
        self.assertEqual(inspect_tree({})["largest"], 0)
        result = inspect_tree({"broken.py": "def incomplete(", "ok.py": "raise AssertionError"})
        self.assertEqual(result["lines"], 2)
        self.assertIn("broken.py", result["details"]["parse_errors"])
