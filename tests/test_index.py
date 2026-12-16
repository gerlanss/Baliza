"""A consulta pode usar o índice. A aprovação deve continuar independente dele."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from baliza.__main__ import main
from baliza.explain import explain, render
from baliza.index import DATABASE, collect, local_cache
from baliza.manifest import load, with_header
from baliza.rules import check


class Index(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.db = self.root / DATABASE
        self.put("store/__init__.py", "from .billing import run\n")
        self.source = self.put("store/billing.py", "def run(): return 1\n")
        self.put("suite/test_store.py", "from store import run\ndef test_run(): run()\n")
        self.spec = dict(schema=1, modules=[dict(name="store", root="store",
            entry="store/__init__.py", public=["run"], tests=["suite"], responsibility="Estoque.")])
        self.put("architecture.json", json.dumps(self.spec))
        self.man = load(self.root)
        entry = self.man.modules["store"]
        self.put(entry.entry, with_header("from .billing import run\n", self.man.header(entry)))

    def put(self, name, text):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, encoding="utf-8")
        return path

    def edit(self, changed=(), ref=None):
        with local_cache(self.man) as cache:
            data = collect(self.man, cache=cache)
            return check(self.man, set(changed), ref, context=data, cache=cache)

    def test_warm_read_matches_bytes_and_prunes_deleted_files(self):
        stats = {}
        first = collect(self.man, persist=True, stats=stats)
        self.assertEqual(stats, dict(hits=0, misses=3, persistent=True))
        mtime = self.db.stat().st_mtime_ns
        with patch("baliza.index.analyze_source", side_effect=AssertionError("análise repetida")):
            self.assertEqual(collect(self.man, persist=True, stats=stats), first)
        self.assertEqual((stats["hits"], self.db.stat().st_mtime_ns), (3, mtime))
        saved = self.source.stat()
        self.put("store/billing.py", "def new(): return 1\n")
        os.utime(self.source, ns=(saved.st_atime_ns, saved.st_mtime_ns))
        data = collect(self.man, persist=True, stats=stats)
        self.assertEqual((stats["misses"], data["store/billing.py"]["ops"][0]["symbol"]), (1, "new"))
        self.source.unlink()
        collect(self.man, persist=True)
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM files").fetchone(), (2,))
        db.close()

    def test_unavailable_database_and_unrelated_file_are_preserved(self):
        self.db.parent.mkdir()
        self.db.write_bytes(b"arquivo do projeto")
        stats = {}
        self.assertEqual(len(collect(self.man, persist=True, stats=stats)), 3)
        self.assertFalse(stats["persistent"])
        self.assertEqual(self.db.read_bytes(), b"arquivo do projeto")
        self.db.unlink()
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE unrelated(x)")
        db.close()
        raw = self.db.read_bytes()
        self.assertFalse(self.edit())
        self.assertEqual(self.db.read_bytes(), raw)

    def test_link_does_not_receive_the_database(self):
        other = self.root / "elsewhere"
        other.mkdir()
        try:
            self.db.parent.symlink_to(other, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertFalse(self.edit())
        self.assertEqual(list(other.iterdir()), [])

    def test_cycles_and_import_resolution_when_a_destination_appears(self):
        self.put("store/billing.py", "from .later import send\ndef run(): return send()\n")
        self.assertFalse(self.edit())
        with patch("baliza.rules.ast.parse", side_effect=AssertionError("análise repetida")):
            self.assertFalse(self.edit())
        dest = self.put("store/later.py", "from .billing import run\ndef send(): return run()\n")
        expected = check(self.man, set(), None)
        self.assertEqual([f["rule"] for f in expected], ["ciclo"])
        self.assertEqual(self.edit(), expected)
        self.assertEqual(self.edit(), expected)
        dest.unlink()
        self.assertFalse(self.edit())

    def test_change_to_manifest_invalidates_previous_permission(self):
        self.put("store/billing.py", "from xml import etree\ndef run(): pass\n")
        self.assertFalse(self.edit())
        self.put("reader/__init__.py", "def read(): pass\n")
        self.spec["modules"].append(dict(name="reader", root="reader", entry="reader/__init__.py",
                                          public=["read"], tests=["suite"], responsibility="Leitura."))
        self.spec["libraries"] = [dict(name="xml.etree", allowed=["reader"])]
        self.put("architecture.json", json.dumps(self.spec))
        self.man = load(self.root)
        entry = self.man.modules["reader"]
        self.put(entry.entry, with_header("def read(): pass\n", self.man.header(entry)))
        self.assertEqual([r["rule"] for r in self.edit()], ["biblioteca_restrita"])

    def test_stop_and_full_check_ignore_a_damaged_cache(self):
        self.put("store/billing.py", "def run(\n")
        self.assertEqual(self.edit()[0]["rule"], "sintaxe")
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE files SET facts='{}' WHERE path='store/billing.py'")
        db.close()
        with patch("baliza.index.collect", side_effect=AssertionError("consulta indevida")):
            for args in (["--all"], ["--test-status"], ["--editing","--test-status"]):
                with patch("baliza.__main__.scope", return_value=(set(), None)), redirect_stdout(StringIO()) as out:
                    self.assertEqual(main(["--root",str(self.root),"check",*args]), 1)
                    self.assertEqual(json.loads(out.getvalue())["findings"][0]["rule"], "sintaxe")
        self.assertEqual(self.edit()[0]["rule"], "sintaxe")
        self.put("store/billing.py", "def run(): pass\n")
        self.assertFalse(self.edit())

    def test_simple_contract_and_check_do_not_write(self):
        explain(self.man, "store/billing.py")
        with redirect_stdout(StringIO()):
            self.assertEqual(main(["--root",str(self.root),"check","--all"]), 0)
        self.assertFalse(self.db.parent.exists())

    def test_prior_size_debt_and_smaller_files_are_silent_only_when_editing(self):
        changed = {"store/billing.py"}
        self.put("store/billing.py", "def run(): pass\n" + "#\n"*700)
        with patch("baliza.rules.before", return_value=b"#\n"*702):
            self.assertFalse(self.edit(changed, "ref"))
            self.assertEqual(check(self.man, changed, "ref")[0]["rule"], "tamanho")
        with patch("baliza.rules.before", return_value=b"#\n"*699):
            self.assertEqual(self.edit(changed, "new-ref")[0]["rule"], "tamanho")

    def test_similar_operation_and_decision_through_delegate(self):
        self.put("store/billing.py", """\
def run(action, row):
    if action == 'credit':
        if row['state'] != 'open': raise ValueError('Falha no lote')
        return insert('entries', ['lot_id', 'amount'], row)
    if action == 'move': return move(row)

def move(row):
    return insert('entries', ['lot_id', 'amount'], row)
""")
        self.put("suite/test_store.py", """\
from store import run
# baliza: decisão Ver docs/estoque.md
def test_move(): run('move', {})
""")
        for kwargs in (dict(line=5), dict(symbol="move")):
            result = explain(self.man, "store/billing.py", **kwargs)
            self.assertEqual(result["similar"][0]["snippet_line"], 3)
            self.assertIn("docs/estoque.md", render(result))
        self.assertNotIn(b"docs/estoque", self.db.read_bytes())
        self.assertNotIn(b"Falha no lote", self.db.read_bytes())

    def test_matching_error_messages_are_not_related_operations(self):
        self.put("store/billing.py", """\
def run(action):
    if action == 'debit': raise ValueError('please try again later')
    if action == 'add_user': raise ValueError('please try again later')
""")
        self.put("suite/test_store.py", "from store import run\ndef test_debit(): run('debit')\n")
        result = explain(self.man, "store/billing.py", symbol="add_user")
        self.assertFalse(result["references"])
        self.assertFalse(result["similar"])

    def test_protection_is_optional_and_never_blocks(self):
        def operation(name, guard):
            return (f"def {name}(db, row):\n    {guard}\n"
                    "    db.execute('UPDATE entries SET amount=? WHERE lot_id=?', "
                    "(row['amount'], row['lot_id']))\n")
        guard = "if row['state'] != 'open': raise ValueError()"
        before = operation("run", guard) + operation("post", guard)
        self.put("store/billing.py", before + operation("move", ""))
        changed = {"store/billing.py"}
        with patch("baliza.__main__.scope", return_value=(changed, "ref")), \
                patch("baliza.rules.before", return_value=before.encode()):
            for flags in ([], ["--protections"], ["--editing"], ["--editing"]):
                with redirect_stdout(StringIO()) as out:
                    self.assertEqual(main(["--root",str(self.root),"check",*flags]), 0)
                rows = json.loads(out.getvalue())["findings"]
                self.assertEqual([r["rule"] for r in rows], ["protecao_candidata"] if flags else [])
        self.assertEqual(check(self.man, changed, None, context=collect(self.man)), [])
