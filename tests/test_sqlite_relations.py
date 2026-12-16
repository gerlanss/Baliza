from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from experiments.sqlite_relations import LIMIT, analyze_sql, main


BASE = """
-- Two owners may use the same local identifier.
CREATE TABLE tutors(company_id INTEGER NOT NULL, id INTEGER NOT NULL,
                    PRIMARY KEY(company_id, id));
CREATE TABLE pets(id INTEGER PRIMARY KEY, company_id INT NOT NULL, tutor_id INTEGER NOT NULL
                  {link});
"""
COMPOSITE = BASE.format(link=", FOREIGN KEY(company_id, tutor_id) REFERENCES tutors(company_id, id)")


class SQLiteExperiment(unittest.TestCase):
    def test_missing_and_scoped_relationships(self):
        missing, = analyze_sql(BASE.format(link=""))["findings"]
        self.assertEqual((missing["kind"], missing["table"], missing["column"], missing["target"]),
                         ("relacao_sem_fk", "pets", "tutor_id", "tutors"))
        self.assertEqual(missing["evidence"], "indicio")
        self.assertIn("inexistente", missing["suggestion"])
        self.assertIn("outra empresa", missing["suggestion"])
        self.assertEqual(analyze_sql(COMPOSITE)["findings"], [])
        implicit = COMPOSITE.replace("REFERENCES tutors(company_id, id)", "REFERENCES tutors")
        self.assertEqual(analyze_sql(implicit)["findings"], [])

    def test_independent_keys_cannot_prove_tenant_isolation(self):
        ddl = """
        CREATE TABLE companies (id INTEGER PRIMARY KEY);
        CREATE TABLE tutors (id INTEGER PRIMARY KEY, company_id INT REFERENCES companies);
        CREATE TABLE pets (company_id INT REFERENCES companies, owner_id INT REFERENCES tutors(id));
        """
        row, = analyze_sql(ddl)["findings"]
        self.assertEqual((row["kind"], row["column"]), ("fk_sem_empresa", "owner_id"))
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript(ddl)
            db.execute("INSERT INTO companies VALUES (1), (2)")
            db.execute("INSERT INTO tutors VALUES (81, 2)")
            db.execute("INSERT INTO pets VALUES (1, 81)")
            self.assertEqual(db.execute("SELECT count(*) FROM pets").fetchone()[0], 1)

    def test_independent_negative_cases_with_foreign_keys_enabled(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript(COMPOSITE)
            db.execute("INSERT INTO tutors VALUES (1, 51), (2, 81)")
            db.execute("INSERT INTO pets VALUES (1, 1, 51)")
            for label, owner in [("missing", 99), ("other company", 81)]:
                with self.subTest(label=label), self.assertRaises(sqlite3.IntegrityError):
                    db.execute("INSERT INTO pets VALUES (2, 1, ?)", (owner,))
            self.assertEqual(db.execute("SELECT count(*) FROM pets").fetchone()[0], 1)

    def test_suffix_alone_and_ambiguous_targets_are_not_evidence(self):
        ddl = """/* local schema */
        CREATE TABLE tutor(id INTEGER PRIMARY KEY);
        CREATE TABLE tutors(id INTEGER PRIMARY KEY);
        CREATE TABLE events(id TEXT PRIMARY KEY);
        CREATE TABLE logs(external_id INT, tutor_id INT, event_id INT, note TEXT DEFAULT 'a;b')
        """
        self.assertEqual(analyze_sql(ddl)["findings"], [])

    def test_refuses_scripts_and_does_not_open_other_databases(self):
        with patch("experiments.sqlite_relations.sqlite3.connect", wraps=sqlite3.connect) as connect:
            for sql in ("", "CREATE TABLE a(id); ATTACH ':memory:' AS other;",
                        "CREATE TABLE a(id); INSERT INTO a VALUES (1);",
                        "CREATE TABLE a AS SELECT 1;", "CREATE VIRTUAL TABLE a USING fts5(x);",
                        "PRAGMA foreign_keys=OFF", " " * (LIMIT + 1)):
                with self.subTest(sql=sql[:40]), self.assertRaises(ValueError):
                    analyze_sql(sql)
            self.assertTrue(all(call.args == (":memory:",) for call in connect.call_args_list))

    def test_cli_json_is_advisory_and_refuses_non_sql_files(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            path = Path(tmp) / "demo.sql"
            path.write_text(BASE.format(link=""), encoding="utf-8")
            output = StringIO()
            with redirect_stdout(output):
                self.assertEqual(main([str(path.relative_to(Path.cwd()))]), 0)
            self.assertEqual(len(json.loads(output.getvalue())["findings"]), 1)
            for rejected in ("../schema.sql", "clinic.sqlite", str(path)):
                with self.subTest(path=rejected), redirect_stderr(StringIO()):
                    self.assertEqual(main([rejected]), 2)
