import unittest
import test_pilot

class Regras(test_pilot.Pilot):
    """Library rules and unmapped-file coverage. Paths are always POSIX-style in the manifest."""

    def add_storage(self):
        self.file("storage/__init__.py","def save(row):\n    return row\n")
        def edit(m):
            m["modules"].append({"name":"storage","root":"storage","entry":"storage/__init__.py","public":["save"],
                "depends":[],"tests":["tests/test_checkout.py"],"responsibility":"Persistir pedidos.","caveat":""})
            m["libraries"]=[{"name":"sqlite3","allowed":["storage"],"reason":"acesso a dados só no storage"}]
        self.change(edit)
        self.cli("headers","--write")
        self.commit()

    def findings(self,expect):
        return self.cli("check",expect=expect)["findings"]

    def test_library_allowed_inside_module(self):
        self.add_storage()
        self.file("storage/db.py","import sqlite3\nfrom sqlite3 import connect\n")
        self.assertNotIn("biblioteca_restrita",{f["rule"] for f in self.findings(0)})

    def test_library_outside_allowed_module_is_violation(self):
        self.add_storage()
        self.file("payments/direct.py","import sqlite3.dbapi2\n")
        self.file("orders/other.py","from sqlite3 import connect\n")
        rows=[f for f in self.findings(1) if f["rule"]=="biblioteca_restrita"]
        self.assertEqual({r["path"] for r in rows},{"payments/direct.py","orders/other.py"})
        self.assertIn("storage",rows[0]["note"])
        self.assertEqual(self.cli("check",expect=1)["status"],"violacao")

    def test_library_rule_ignores_similar_names_and_relative_imports(self):
        self.add_storage()
        self.file("orders/safe.py","import sqlite3_helpers_fake\nfrom . import sqlite3\n")
        self.assertNotIn("biblioteca_restrita",{f["rule"] for f in self.cli("check")["findings"]})

    def test_library_rule_checks_resolved_dynamic_imports(self):
        self.add_storage()
        self.file("payments/direct.py", "import importlib\nimportlib.import_module('sqlite3')\n")
        self.assertIn("biblioteca_restrita",{f["rule"] for f in self.findings(1)})

    def test_warn_mode_does_not_hide_invalid_python(self):
        self.change(lambda m:m.update(unmapped_files="warn"))
        self.commit()
        self.file("tools/script.py", "if missing_colon\n")
        self.assertIn("sintaxe",{f["rule"] for f in self.findings(1)})

    def test_library_rule_validates_allowed_modules(self):
        self.change(lambda m:m.update(libraries=[{"name":"sqlite3","allowed":["nao_existe"]}]))
        self.assertFalse(self.cli("check",expect=2)["ok"])

    def test_unmapped_file_is_never_plain_approved(self):
        self.file("tools/script.py","x = 1\n")
        out=self.cli("check",expect=1)
        self.assertEqual(out["status"],"violacao")
        self.assertEqual(out["coverage"]["unmapped_files"],["tools/script.py"])

    def test_unmapped_file_warn_mode_does_not_break_but_is_partial(self):
        self.change(lambda m:m.update(unmapped_files="warn"))
        self.commit()
        self.file("tools/script.py","x = 1\n")
        out=self.cli("check",expect=0)
        self.assertTrue(out["ok"])
        self.assertEqual(out["status"],"aprovado_parcial")
        self.assertEqual(out["coverage"]["unmapped_files"],["tools/script.py"])
        self.assertEqual([f["severity"] for f in out["findings"] if f["rule"]=="fora_do_manifesto"],["aviso"])

    def test_clean_project_is_approved_with_empty_unmapped(self):
        out=self.cli("check")
        self.assertEqual(out["status"],"aprovado")
        self.assertEqual(out["coverage"]["unmapped_files"],[])

for _n in dir(test_pilot.Pilot):  # reuse fixtures only; don't rerun inherited tests
    if _n.startswith("test_") and _n not in Regras.__dict__:
        setattr(Regras,_n,None)

if __name__=="__main__": unittest.main()
