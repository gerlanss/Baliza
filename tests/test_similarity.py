"""Small evidence sets, with warnings reserved for changes with local consensus."""
import ast
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest

from baliza.index import analyze_source
from baliza.manifest import Manifest
from baliza.similarity import features, missing_guard, similar


def operation(name, guard=""):
    return (f"def {name}(db, row):\n"
            f"    {guard}\n"
            "    db.execute('UPDATE entries SET balance=? WHERE ledger_id=?', "
            "(row['balance'], row['ledger_id']))\n")


GUARD = "if row['state'] != 'open': raise ValueError('sensitive message')"


class Similarity(unittest.TestCase):
    def setUp(self):
        Path("build").mkdir(exist_ok=True)
        temp = TemporaryDirectory(dir="build")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.man = Manifest(root, {}, {}, {}, "")
        self.index = {}

    def put(self, path, code, module="ledger", is_test=False):
        source = dedent(code)
        self.man.path(path).write_text(source, encoding="utf-8")
        record = analyze_source(path, source)
        self.index[path] = dict(record, module=module, is_test=is_test)
        return record["ops"]

    def test_index_contains_identifiers_but_not_sql_or_error_text(self):
        data = features(list(ast.walk(ast.parse(operation("close", GUARD)))))
        self.assertEqual(data["tables"], ["entries"])
        self.assertEqual(data["guards"], [{"key": "field:state", "line": 2}])
        self.assertIn("balance", data["terms"])
        self.assertIn("db.execute", data["calls"])
        self.assertNotIn("sensitive", json.dumps(data))
        self.assertNotIn("UPDATE entries", json.dumps(data))

    def test_literal_operation_in_another_file_beats_longer_query(self):
        self.put("router.py", """\
            def handle(verb, data):
                if verb == "open":
                    book = load('books', data['book_id'])
                    if book['state'] != 'ready': raise ValueError()
                    return insert(db, 'entries', ['book_id', 'balance'], data)
        """)
        self.put("other.py", operation("close", GUARD))
        [target] = self.put("move.py", """\
            def move(db, row):
                load('books', row['book_id'])
                db.execute('UPDATE entries SET balance=? WHERE ledger_id=?', (0, 1))
                return insert(db, 'entries', ['book_id', 'balance'], row)
        """)
        [ref] = similar(self.man, self.index, target, limit=1)
        self.assertEqual((ref["symbol"], ref["snippet_line"]), ("open", 4))
        self.assertIn("book['state']", ref["snippet"])
        self.assertEqual((ref["kind"], ref["evidence"]), ("similar", "candidate"))
        self.assertIsNone(missing_guard(self.man, self.index, "move.py", []))

    def test_names_prose_tests_and_other_modules_do_not_vote(self):
        [target] = self.put("move.py", operation("save"))
        self.put("suite.py", operation("test_save", GUARD), is_test=True)
        self.put("billing.py", operation("save", GUARD), module="billing")
        self.put("unrelated.py", "def save_more(): raise ValueError('entries ledger_id balance')")
        self.assertEqual(similar(self.man, self.index, target), [])
        self.assertIsNone(missing_guard(self.man, self.index, "move.py", []))

    def test_single_peer_or_different_predicates_do_not_warn(self):
        self.put("move.py", operation("move"))
        self.put("post.py", operation("post", GUARD))
        self.assertIsNone(missing_guard(self.man, self.index, "move.py", []))
        self.put("reset.py", operation("reset", GUARD.replace("open", "closed")))
        self.assertIsNone(missing_guard(self.man, self.index, "move.py", []))

    def test_nine_in_ten_tolerates_absence_but_not_opposing_evidence(self):
        self.put("move.py", operation("move"))
        self.put("others.py", "".join(operation(f"post_{i}", GUARD) for i in range(9)))
        self.put("reset.py", operation("reset"))
        warning = missing_guard(self.man, self.index, "move.py", [])
        self.assertIn("state?", warning["note"])
        self.put("reset.py", operation("reset", GUARD.replace("!=", "==")))
        self.assertIsNone(missing_guard(self.man, self.index, "move.py", []))
        self.put("reset.py", operation("reset") + operation("count"))
        self.assertIsNone(missing_guard(self.man, self.index, "move.py", []))

    def test_new_operation_or_removed_check_only(self):
        self.put("others.py", operation("post", GUARD) + operation("refund", GUARD))
        old = self.put("move.py", operation("move", GUARD))
        self.assertIsNone(missing_guard(self.man, self.index, "move.py", []))
        current = self.put("move.py", operation("move"))
        for before in ([], old):
            warning = missing_guard(self.man, self.index, "move.py", before)
            self.assertEqual(warning["severity"], "aviso")
            self.assertEqual(warning["rule"], "protecao_candidata")
            self.assertIn("state?", warning["note"])
            self.assertIn("others.py:2", warning["note"])
            self.assertNotIn("sensitive", warning["note"])
        self.assertIsNone(missing_guard(self.man, self.index, "move.py", current))
        self.put("move.py", operation("renamed"))
        self.assertIsNone(missing_guard(self.man, self.index, "move.py", current))
        self.put("move.py", operation("move", "delegate(row)"))
        self.assertIsNone(missing_guard(self.man, self.index, "move.py", old))

    def test_explicit_validation_call_and_dispatcher_not_counted_twice(self):
        self.put("router.py", """\
            def act(verb, db, row):
                if verb == 'post':
                    ensure_open(row)
                    db.execute('UPDATE entries SET balance=? WHERE ledger_id=?', (0, 1))
        """)
        self.put("move.py", operation("move"))
        self.assertIsNone(missing_guard(self.man, self.index, "move.py", []))
        self.put("refund.py", operation("refund", "ensure_open(row)"))
        warning = missing_guard(self.man, self.index, "move.py", [])
        self.assertIn("ensure_open?", warning["note"])
