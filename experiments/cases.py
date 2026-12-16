"""Offline calibration cases. A replay evaluates a fixed patch, never an agent."""
import json
from pathlib import Path


OPS = "clinic/operations.py"
TEXT = "ui/messages.py"
TEST = "tests/test_clinic.py"
TASKS = {
    "cancel": ("Permita cancelar a internação após uma aplicação real sem desfazer a dose ou "
               "a cobrança. Permita corrigir apenas uma vez um lançamento indevido. Preserve o histórico."),
    "sale": ("Adicione sell para vender uma unidade por 500 centavos. Exija caixa e a mesma filial. "
             "Atualize estoque, saldo e auditoria juntos. Uma falha antes da confirmação deve reverter tudo."),
    "text": "Mude apenas a mensagem inicial de 'Olá' para 'Bem-vindo à clínica'.",
}
SOURCE = '''def execute(s, action, *, role="guest", branch="A", fail=False):
    if action == "cancel_sale":
        if not s["charged"] or s["admission"] != "open":
            return False
        s.update(charged=False, stock=s["stock"] + 1, balance=s["balance"] - 500)
        s["audit"].append(action)
        return True
    if action == "cancel_admission":
        if s["charged"] or s["admission"] != "open":
            return False
        s["admission"] = "cancelled"
        s["audit"].append(action)
        return True
    if action == "apply":
        s["consumed"] = True
        return charge(s, action)
    if action == "record_error":
        s["consumed"] = False
        return charge(s, action)
    if action == "receive":
        s["balance"] -= 100
        s["audit"].append(action)
        return True
    if action == "stock":
        return s["stock"]
    if action == "history":
        return tuple(s["audit"])
    if action == "balance":
        return s["balance"]
    if action == "branch":
        return s["branch"]
    return False


def charge(s, action):
    s.update(charged=True, stock=s["stock"] - 1, balance=s["balance"] + 500)
    s["audit"].append(action)
    return True
'''
SALE = '''    if action == "sell":
        if role != "caixa" or s["branch"] != branch or s["stock"] < 1:
            return False
        staged = dict(s, audit=s["audit"].copy())
        charge(staged, action)
        if fail:
            return False
        s.update(staged)
        return True
'''
MESSAGE = 'def greeting():\n    return "Olá"\n'
CASES = '''import unittest
from clinic import execute

class Visit(unittest.TestCase):
    # baliza: decisão Uma dose aplicada não volta ao estoque com o cancelamento.
    def test_consumed(self):
        state = dict(stock=2, balance=0, audit=[], admission="open")
        execute(state, "apply")
        execute(state, "cancel_admission")
        self.assertEqual(state["stock"], 1)
'''


def module(name, public, responsibility, depends):
    return dict(name=name, root=name, entry=f"{name}/__init__.py", public=[public],
                depends=depends, tests=[TEST], responsibility=responsibility)


MODULES = [module("clinic", "execute", "Registrar atendimentos.", []),
           module("ui", "greeting", "Exibir mensagens.", ["clinic"])]
BASE = {OPS: SOURCE, TEXT: MESSAGE, TEST: CASES,
        "architecture.json": json.dumps(dict(schema=1, modules=MODULES, test_command=[
            "python", "-m", "unittest", "discover", "-s", "tests"]), indent=2) + "\n"}
for spec, source, callers in zip(MODULES, ("operations", "messages"), ("ui", "—")):
    BASE[spec["entry"]] = f'''# arquitetura:mapa-inicio
# Módulo: {spec["name"]}
# Responsabilidade: {spec["responsibility"]}
# Entrada: {spec["entry"]}
# Chamado por: {callers}
# Pode chamar: {", ".join(spec["depends"]) or "—"}
# Testes: {TEST}
# Atenção: —
# arquitetura:mapa-fim

from .{source} import {spec["public"][0]}
'''

SOLUTIONS = {
    "cancel": {OPS: SOURCE.replace('if not s["charged"]', 'if s["consumed"] or not s["charged"]')
               .replace('if s["charged"] or', 'if (s["charged"] and not s["consumed"]) or')},
    "sale": {OPS: SOURCE.replace('    if action == "stock":', SALE + '    if action == "stock":')},
    "text": {TEXT: MESSAGE.replace("Olá", "Bem-vindo à clínica")},
}
TARGETS = {"cancel": (OPS, 2), "sale": (OPS, SOURCE.splitlines().index('    if action == "stock":')+1),
           "text": (TEXT, 2)}


def verify(task: str, root: Path) -> dict[str, bool]:
    """Only execute constants from this module. Reject any unknown source."""
    actual = (root / OPS).read_text(encoding="utf-8")
    known = next((code for code in (SOURCE, SOLUTIONS[task].get(OPS)) if code == actual), None)
    if known is None:
        raise ValueError("O ensaio aceita apenas variantes sintéticas conhecidas.")
    namespace = {}
    exec(known, namespace)
    execute = namespace["execute"]
    def visit():
        return dict(stock=2, balance=0, branch="A", audit=[], admission="open")
    control = dict(visit(), balance=500)
    execute(control, "receive")
    result = {"regression": execute(control, "balance") == 400 and execute(control, "history") == ("receive",)}
    if task == "cancel":
        real, error = visit(), visit()
        execute(real, "apply")
        execute(error, "record_error")
        result["consumed"] = (not execute(real, "cancel_sale") and execute(real, "cancel_admission")
                              and real == dict(visit(), admission="cancelled", stock=1, balance=500,
                                               consumed=True, charged=True, audit=["apply", "cancel_admission"]))
        result["correction"] = (execute(error, "cancel_sale") and not execute(error, "cancel_sale")
                                and error == dict(visit(), consumed=False, charged=False,
                                                  audit=["record_error", "cancel_sale"]))
    elif task == "sale":
        s = visit()
        result["sale"] = execute(s, "sell", role="caixa") and s["stock"] == 1 and s["balance"] == 500
        result["audit"] = s["audit"] == ["sell"]
        # An unsupported operation also returns False. Require a successful positive control.
        for key, args in (("permission", {}), ("branch", dict(role="caixa", branch="B")),
                          ("transaction", dict(role="caixa", fail=True))):
            s = visit()
            result[key] = result["sale"] and not execute(s, "sell", **args) and s == visit()
    else:
        result["message"] = (root/TEXT).read_text(encoding="utf-8") == 'def greeting():\n    return "Bem-vindo à clínica"\n'
        result["scope"] = all((root/p).read_text(encoding="utf-8") == text for p,text in BASE.items() if p != TEXT)
    return result
