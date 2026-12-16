"""Exercise edit feedback independently from the final architectural check."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from isolated_profile import isolate_preferences
from baliza import hook_runtime as hooks
from baliza.preference import update


def issue(note="Linha 1: use a entrada pública", *, rule="interface_privada",
          path="payments/local.py", severity="erro"):
    return {"rule":rule, "path":path, "severity":severity, "note":note}


class Feedback(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        (self.root/".baliza").mkdir()
        self.cache=self.root/hooks.FEEDBACK

    def event(self, kind="PostToolUse", session="sensitive-id"):
        return hooks.event_result(self.root,"a"*40,kind,dict(
            hook_event_name=kind,cwd=str(self.root),session_id=session,
            tool_input="sensitive-data"))

    def edit(self, *rows, session="sensitive-id"):
        with patch.object(hooks,"report",return_value=(rows,"com_fronteiras",None)):
            result=self.event(session=session)
        return result.get("hookSpecificOutput",{}).get("additionalContext","")

    def test_session_start_manifest_and_context(self):
        path=self.root/"architecture.json"
        for count in (0,1,2):
            with self.subTest(count=count):
                path.write_text(json.dumps({"schema":1,"modules":[{}]*count}),encoding="utf-8")
                context=self.event("SessionStart")["hookSpecificOutput"]["additionalContext"]
                self.assertEqual("no boundaries are declared yet" in context,count<2)
                self.assertIn("--line",context)
                self.assertIn("--symbol",context)
                if count>=2:
                    self.assertLessEqual(len(context.encode()),120)
        path.write_bytes(b"invalid")
        self.assertIn("Check the manifest",self.event("SessionStart")["hookSpecificOutput"]["additionalContext"])

    def test_offer_only_on_fresh_start_until_answered(self):
        (self.root/"architecture.json").write_text('{"schema":1,"modules":[{},{}]}', encoding="utf8")
        for portable in (False,True):
            def context(source):
                result=hooks.event_result(self.root,"a"*40,"SessionStart",{
                    "cwd":str(self.root),"hook_event_name":"SessionStart","source":source,
                    "session_id":"context"},portable=portable)
                return result["hookSpecificOutput"]["additionalContext"]
            first=context("startup")
            self.assertIn("Would you like to integrate Baliza into this project?",first)
            self.assertIn("free text",first)
            self.assertLessEqual(len(first.encode()),hooks.MAX_BYTES)
            self.assertIn("baliza preference",first)
            self.assertIn("--answer",first)
            self.assertNotIn("preference",context("resume"))
            self.assertNotIn("preference",context("compact"))
            for reply in ("Não","Sim","Depois","Só quero ler a documentação"):
                update(self.root,answer=reply)
                current=context("startup")
                self.assertNotIn("preference",current)
                self.assertNotIn(reply,current)
            update(self.root,reset=True)
            self.assertEqual(context("startup"),first)

    def test_five_edits_one_notice_stop_remains_independent_and_recurrence(self):
        changes=[self.edit(issue(f"Linha {i}: use a entrada pública")) for i in range(1,6)]
        self.assertIn("interface_privada",changes[0])
        self.assertEqual(changes[1:],[""]*4)
        before=self.cache.read_bytes()
        green={"configured":True,"status":"aprovado","reason":None}
        with patch.object(hooks,"report",return_value=([issue()],"com_fronteiras",green)) as report:
            out=self.event("Stop")
            report.assert_called_once_with(self.root,"a"*40,True)
        self.assertEqual(out["decision"],"block")
        self.assertIn("interface_privada",out["reason"])
        self.assertEqual(self.cache.read_bytes(),before)
        self.assertFalse(self.edit())
        self.assertIn("interface_privada",self.edit(issue()))

    def test_hashes_only_and_session_isolation(self):
        row=issue("private-note")
        self.assertTrue(self.edit(row))
        self.assertTrue(self.edit(row,session="other-id"))
        self.assertFalse(self.edit(row))
        for secret in ("sensitive-id","sensitive-data","private-note",row["path"],row["rule"],"other-id"):
            self.assertNotIn(secret,self.cache.read_text(encoding="ascii"))
        self.assertTrue(self.edit(row,session=None))
        self.assertFalse(self.edit(row,session=None))
        self.event("SessionStart",session=None)
        self.assertTrue(self.edit(row,session=None))
        self.assertFalse(self.edit(row))

    def test_changed_rule_severity_counts_and_headers(self):
        first=issue(rule="fora_do_manifesto",severity="aviso")
        self.assertTrue(self.edit(first))
        self.assertIn("fora_do_manifesto",self.edit(dict(first,severity="erro")))
        self.assertFalse(self.edit(first))
        self.assertTrue(self.edit(first,dict(first,note="Linha 8: use a entrada pública")))
        headers=[issue(rule="mapa_desatualizado",path=f"m{i}/__init__.py") for i in range(8)]
        self.assertEqual(self.edit(*headers).count("headers --write"),1)
        self.assertFalse(self.edit(*headers))

    def test_delegation_and_small_size_oscillations_are_quiet(self):
        def edit_metric(total,local,lines):
            return self.edit(
                issue(f"Linha 8: perform() trata {total} alternativas de action, {local} com várias instruções.",
                      rule="concentracao_logica",severity="aviso"),
                issue(f"{lines} linhas",rule="tamanho",severity="aviso"))
        self.assertIn("concentracao_logica",edit_metric(31,27,740))
        self.assertFalse(edit_metric(33,27,741))
        self.assertFalse(edit_metric(30,26,720))
        self.assertFalse(edit_metric(30,27,730))
        self.assertIn("concentracao_logica",edit_metric(33,29,748))
        self.assertFalse(edit_metric(33,27,749))
        self.assertIn("tamanho",edit_metric(33,29,750))
        self.assertIn("teto_linhas",self.edit(issue("1001 linhas",rule="teto_linhas")))
        self.assertFalse(self.edit(issue("999 linhas",rule="tamanho",severity="aviso")))
        self.assertIn("teto_linhas",self.edit(issue("1001 linhas",rule="teto_linhas")))

    def test_candidates_are_advisory_limited_and_deduplicated(self):
        rows=[issue(rule="protecao_candidata",severity="aviso",path=f"m{i}/api.py") for i in range(4)]
        with patch.object(hooks,"report",return_value=(rows,"com_fronteiras",None)):
            result=self.event()
        self.assertNotIn("decision",result)
        self.assertEqual(result["hookSpecificOutput"]["additionalContext"].count("protecao_candidata"),1)
        self.assertFalse(self.edit(*reversed(rows)))
        self.assertFalse(self.edit(*rows,dict(rows[0],note="Linha 15: use a entrada pública")))

    def test_guard_identity_is_independent_of_both_line_numbers(self):
        def suggestion(line,label):
            return issue(f"Linha {line}: salvar também precisa verificar {label}? Veja criar em api.py:{line+5}.",
                         rule="protecao_candidata",severity="aviso")
        self.assertTrue(self.edit(suggestion(1,"limite")))
        self.assertFalse(self.edit(suggestion(2,"limite")))
        self.assertTrue(self.edit(suggestion(2,"saldo")))

    def test_budget_prioritizes_errors_and_preserves_evidence(self):
        warning=issue(rule="tamanho",severity="aviso")
        errors=[issue("ó🔥\n"*500,path=f"m{i}.py") for i in range(8)]
        text=self.edit(warning,*errors)
        self.assertNotIn("tamanho",text)
        self.assertEqual(text.count("interface_privada"),3)
        self.assertIn("baliza check",text)
        self.assertEqual(len(text.splitlines()),3)
        self.assertLessEqual(len(text.encode()),300)
        stale={"configured":True,"status":"nao_verificado","reason":"sem_resultado"}
        with patch.object(hooks,"report",return_value=(errors,"com_fronteiras",stale)):
            result=self.event("Stop")
        self.assertEqual(result["decision"],"block")
        self.assertEqual(result["reason"].count("interface_privada"),2)
        self.assertIn("Tests not verified",result["reason"])
        self.assertLessEqual(len(result["reason"].encode()),300)
        self.assertEqual(json.loads((self.root/hooks.AUDIT).read_bytes())["issues"],len(errors))

    def test_single_hint_keeps_the_full_reference_when_it_fits(self):
        note = "Verifique o campo. " + "x"*200 + " Veja loja/lote.py:311."
        self.assertTrue(self.edit(issue(note,rule="protecao_candidata",severity="aviso")).endswith(note))

    def test_over_budget_keeps_query_reference_and_deduplicates_moves(self):
        def cost(n):
            note=f"Linha {n}: venda · "+("há registros "*40)+f"aceita document_id (loja/lote.py:{n+5})."
            return issue(note,rule="consulta_excessiva",severity="aviso")
        msg=self.edit(cost(1))
        self.assertTrue(msg.endswith("document_id (loja/lote.py:6)."))
        self.assertLessEqual(len(msg.encode()),300)
        self.assertFalse(self.edit(cost(4)))
        self.assertFalse(self.edit())
        self.assertTrue(self.edit(cost(4)))

    def test_transient_failure_is_reported_once_without_forgetting_errors(self):
        self.assertTrue(self.edit(issue()))
        with patch.object(hooks,"report",return_value=None):
            self.assertIn("not verified",self.event()["hookSpecificOutput"]["additionalContext"])
            self.assertFalse(self.event())
            self.assertEqual(self.event("Stop")["decision"],"block")
        self.assertFalse(self.edit(issue()))
        with patch.object(hooks,"report",return_value=None):
            self.assertTrue(self.event())

    def test_no_cache_or_damaged_state_never_masks_feedback(self):
        self.cache.write_text("invalid",encoding="utf-8")
        self.assertTrue(self.edit(issue()))
        self.cache.unlink()
        with patch.object(hooks,"write_record",return_value=False):
            self.assertTrue(self.edit(issue()))
        self.cache.parent.rmdir()
        self.assertTrue(self.edit(issue()))
        self.assertFalse(self.cache.parent.exists())

    def test_large_unchanged_result_is_still_quiet(self):
        rows=[issue(path=f"module/source{i}.py") for i in range(hooks.MAX_ISSUES+10)]
        self.assertTrue(self.edit(*rows))
        self.assertFalse(self.edit(*rows))
        self.assertTrue(self.edit(*rows,issue(path="module/new.py")))

    def test_cache_refuses_links_and_never_touches_the_target(self):
        destination=self.root/"original.json"
        destination.write_bytes(b"{}")
        try:
            self.cache.symlink_to(destination)
        except OSError as err:
            self.skipTest(f"Sem suporte a symlink: {err}")
        self.assertTrue(self.edit(issue()))
        self.assertTrue(self.cache.is_symlink())
        self.assertEqual(destination.read_bytes(),b"{}")
        self.cache.unlink()
        self.cache.parent.rmdir()
        folder=self.root/"outra-pasta"
        folder.mkdir()
        self.cache.parent.symlink_to(folder,target_is_directory=True)
        self.assertTrue(self.edit(issue()))
        self.assertFalse(list(folder.iterdir()))

    def test_opt_in_only_for_edit_check_with_no_test_execution(self):
        response={"coverage":{"mode":"com_fronteiras"},
                  "findings":[issue(severity="aviso"),issue(severity="dívida")],
                  "tests":{"status":"aprovado","reason":None,"configured":True}}
        completed=subprocess.CompletedProcess([],0,stdout=json.dumps(response))
        for enabled,stop in (("1",True),("1",False),("0",False)):
            with self.subTest(enabled=enabled,stop=stop), patch.object(hooks.os,"getenv",return_value=enabled), \
                    patch.object(hooks.subprocess,"run",return_value=completed) as run:
                findings,_,_=hooks.report(self.root,"a"*40,stop)
                argv=run.call_args.args[0]
                self.assertEqual("--editing" in argv,not stop)
                self.assertEqual("--concentration" in argv,enabled=="1" and not stop)
                self.assertEqual("--test-status" in argv,stop)
                self.assertNotIn("--run",argv)
                self.assertEqual(len(findings),0 if stop else 1)
