"""Limites inteiros sobre uma expressão local. Nunca importe o código analisado."""
import ast


def _integer(node):
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if (isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub)
            and isinstance(node.operand, ast.Constant) and type(node.operand.value) is int):
        return -node.operand.value


def _terms(test, inverted=False):
    """Converta uma condição de recusa em alternativas simples de rejeição."""
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        return _terms(test.operand, not inverted)
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And if inverted else ast.Or):
        if len(test.values) == 2:
            return [(item, inverted) for item in test.values]
    elif isinstance(test, ast.Compare):
        if len(test.ops) == 1:
            return [(test, inverted)]
        if inverted and len(test.ops) == 2:
            return [(ast.Compare(left, [op], [right]), True)
                    for left, op, right in zip([test.left, test.comparators[0]], test.ops, test.comparators)]
    return []


def _edge(term, inverted):
    if not isinstance(term, ast.Compare) or len(term.ops) != 1:
        return
    op = term.ops[0]
    if not isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
        return
    expr, threshold = term.left, term.comparators[0]
    lower = isinstance(op, (ast.Lt, ast.LtE))
    if _integer(expr) is not None:
        expr, threshold = threshold, expr
        lower = not lower
    value = _integer(threshold)
    if value is None:
        return
    # Limite inclusivo na faixa aceita quando a recusa é estrita.
    return expr, "lower" if lower != inverted else "upper", value, isinstance(op, (ast.Lt, ast.Gt)) != inverted


def _operand(node):
    return (isinstance(node, ast.Name)
            or isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            or isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
            and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str))


def calculation(previous, test):
    """Devolva a operação e os limites aceitos se o ramo verdadeiro recusar o valor.

    A expressão pode estar na condição ou ter um nome local atribuído na linha
    lógica anterior. Não atravesse chamadas, atribuições ou caminhos alternativos.
    """
    expression, edges = None, {}
    for term, inverted in _terms(test):
        edge = _edge(term, inverted)
        if edge is None:
            return
        expr, side, value, inclusive = edge
        if not isinstance(expr, (ast.Name, ast.BinOp)) or side in edges:
            return
        if expression is not None and ast.dump(expr) != ast.dump(expression):
            return
        expression = expr
        edges[side] = (value, inclusive)
    if len(edges) == 2 and edges["lower"][0] >= edges["upper"][0]:
        return
    if isinstance(expression, ast.Name):
        if isinstance(previous, ast.Assign) and len(previous.targets) == 1:
            target = previous.targets[0]
        elif isinstance(previous, ast.AnnAssign) and isinstance(previous.annotation, ast.Name):
            target = previous.target
        else:
            return
        if not isinstance(target, ast.Name) or target.id != expression.id:
            return
        expression = previous.value
    if (isinstance(expression, ast.BinOp) and isinstance(expression.op, (ast.Add, ast.Sub))
            and _operand(expression.left) and _operand(expression.right)):
        return expression, edges
