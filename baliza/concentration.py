"""Experimental advisory for functions that handle many literal actions inline."""
import ast
from dataclasses import dataclass

from .import_forms import name_of


@dataclass(frozen=True)
class Decisions:
    line: int
    total: int
    local: int

    def concentrated(self):
        return self.total >= 10 and 2 * self.local >= self.total

    def grew_since(self, other):
        # A new delegated branch can cross the threshold without adding local logic.
        return self.local > other.local


def _literal(node):
    if isinstance(node, ast.Constant):
        yield node.value
    elif (isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd))
          and isinstance(node.operand, ast.Constant) and type(node.operand.value) in (int, float)):
        yield ast.literal_eval(node)


def alternatives(node):
    """Share the selector, literal, own branch and source line with explain."""
    if isinstance(node, ast.If):
        test = node.test
        if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)):
            return
        left, right = test.left, test.comparators[0]
        for expr, literal in ((left, right), (right, left)):
            if selector := name_of(expr):
                for value in _literal(literal):
                    yield selector, value, node.body, node.lineno
    elif isinstance(node, ast.Match) and (selector := name_of(node.subject)):
        for case in node.cases:
            if isinstance(case.pattern, ast.MatchValue):
                for value in _literal(case.pattern.value):
                    yield selector, value, case.body, case.pattern.lineno
            elif isinstance(case.pattern, ast.MatchSingleton):
                yield selector, case.pattern.value, case.body, case.pattern.lineno


def decisions(tree):
    """Count each literal once per selector and lexical function, including methods."""
    groups = {}
    # Traverse statements iteratively so a long elif chain does not consume the call stack.
    pending = [(tree, "", None)]
    while pending:
        node, scope, function = pending.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            scope = f"{scope}.{node.name}" if scope else node.name
            function = None if isinstance(node, ast.ClassDef) else node
        elif function is not None:
            for selector, value, body, _line in alternatives(node):
                choices = groups.setdefault((scope, selector, function.lineno), {})
                choices[value] = choices.get(value, False) or len(body) > 1
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.stmt, ast.excepthandler, ast.match_case)):
                pending.append((child, scope, function))

    result = {}
    for (scope, selector, line), choices in groups.items():
        key = (scope, selector)
        counts = Decisions(line, len(choices), sum(choices.values()))
        # Multiple definitions with the same name must never pool their branches.
        previous = result.get(key)
        if previous is None or (counts.local, counts.total) > (previous.local, previous.total):
            result[key] = counts
    return result


def observations(tree, old: bytes | None, *, has_base: bool):
    current = {key: d for key, d in decisions(tree).items() if d.concentrated()}
    if not current:
        return
    previous = {}
    if old is not None:
        try:
            previous = decisions(ast.parse(old.decode("utf-8-sig")))
        except (SyntaxError, UnicodeError, RecursionError):
            has_base = False
    for (scope, selector), state in current.items():
        prior = previous.get((scope, selector))
        if prior and not state.grew_since(prior):
            continue
        context = "" if has_base else " Sem base comparável."
        yield (f"Linha {state.line}: {scope}() trata {state.total} alternativas de {selector}, "
               f"{state.local} com várias instruções.{context} "
               "Considere extrair a lógica do ramo alterado para uma função própria.")
