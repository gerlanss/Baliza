"""Stock bounds in Python routes and static examples in HTTP tests."""
import ast
from collections import Counter
from hashlib import sha256

from .bounds import calculation
from .import_forms import name_of
from .portable import _TEST


_STOCK = {"stock", "estoque", "saldo"}
_DELTA = {"delta", "ajuste", "adjustment"}
_QTY = {"qty", "quantity", "qtd", "quantidade"}
_ROUTES = {
    "product": {"products", "produtos"},
    "adjust": {"stock", "estoque", "adjustments", "ajustes"},
    "sale": {"sales", "vendas"},
}
_LABELS = {"adjust": "zerar saldo via ajuste", "sale": "vender a última unidade"}
_LABELS_EN = {"adjust": "adjust stock to zero", "sale": "sell the last unit"}
_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _literal(node):
    return node.value if isinstance(node, ast.Constant) else None


def _field(node):
    if isinstance(node, ast.Subscript):
        return _literal(node.slice)
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id


def _guard(expr):
    if isinstance(expr, ast.BoolOp) and isinstance(expr.op, ast.Or):
        # Any one term is enough to identify a request rejection.
        for term in expr.values:
            if rule := _guard(term):
                return rule
        return
    if not isinstance(expr, ast.Compare) or len(expr.ops) != 1:
        return
    left, right = expr.left, expr.comparators[0]
    if isinstance(expr.ops[0], ast.Gt):
        left, right = right, left
    elif not isinstance(expr.ops[0], ast.Lt):
        return
    if _field(left) in _STOCK and _field(right) in _QTY:
        return "sale", _field(left)
    if isinstance(left, ast.BinOp) and _literal(right) == 0:
        field, change = _field(left.left), _field(left.right)
        if field in _STOCK:
            if isinstance(left.op, ast.Add) and change in _DELTA:
                return "adjust", field
            if isinstance(left.op, ast.Sub) and change in _QTY:
                return "sale", field


def _adjusted_guard(previous, test):
    """Require evidence of the stock operation as well as the interval shape."""
    result = calculation(previous, test)
    if not result:
        return
    value, edges = result
    if edges.get("lower") != (0, True):
        return
    left, right = _field(value.left), _field(value.right)
    if isinstance(value.op, ast.Add):
        if left in _DELTA:
            left, right = right, left
        if left in _STOCK and right in _DELTA:
            return "adjust", left
    elif left in _STOCK and right in _QTY:
        return "sale", left


def _transfer(test):
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        # A "transfer" payment method does not identify the operation route.
        selectors = {"path", "route", "endpoint", "action", "resource", "url"}
        return any(_transfer(term) for term in test.values if isinstance(term, ast.Compare)
                   and _field(term.left) in selectors)
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)):
        return False
    route = _literal(test.comparators[0])
    return isinstance(route, str) and route.strip("/").split("/")[-1].lower().startswith("transfer")


def _siblings(block):
    for i, stmt in enumerate(block):
        yield stmt, block[i-1] if i else None


def _raising_helpers(tree):
    """Accept only module functions with a single raise and an unambiguous name."""
    helpers = {}
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef) or fn.decorator_list:
            continue
        body = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
        args = fn.args
        if (len(body) != 1 or not isinstance(body[0], ast.Raise) or not body[0].exc
                or args.vararg or args.kwarg or args.kwonlyargs or args.posonlyargs
                or any(not isinstance(v, ast.Constant) for v in args.defaults)
                or any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(body[0]))):
            continue
        helpers[fn.name] = fn
    if not helpers:
        return {}
    # Shadowing even in another scope reduces certainty. Prefer silence.
    for item in ast.walk(tree):
        if isinstance(item, ast.Call) and _field(item.func) in {"exec", "eval", "globals", "locals", "vars", "setattr"}:
            return {}
        if isinstance(item, ast.alias):
            if item.name == "*":
                return {}
            name = item.asname or item.name.split(".")[0]
        elif isinstance(item, ast.Name) and not isinstance(item.ctx, ast.Load):
            name = item.id
        elif isinstance(item, ast.arg):
            name = item.arg
        elif isinstance(item, ast.MatchMapping):
            name = item.rest
        elif isinstance(item, ast.Attribute) and not isinstance(item.ctx, ast.Load):
            name = item.value.id if isinstance(item.value, ast.Name) and item.value.id in helpers else item.attr
        else:
            name = getattr(item, "name", None)
        if name in helpers and helpers[name] is not item:
            del helpers[name]
    return helpers


def _rejects(body, helpers):
    if any(isinstance(s, ast.Raise) for s in body):
        return True
    if len(body) != 1 or not isinstance(body[0], (ast.Expr, ast.Return)):
        return False
    call = body[0].value
    if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
        return False
    fn = helpers.get(call.func.id)
    if not fn or any(isinstance(a, ast.Starred) for a in call.args):
        return False
    parameters = [p.arg for p in fn.args.args]
    fixed = len(call.args)
    keywords = {k.arg for k in call.keywords}
    required = len(parameters) - len(fn.args.defaults)
    return (fixed <= len(parameters) and len(keywords) == len(call.keywords)
            and set(parameters[fixed:required]) <= keywords <= set(parameters[fixed:]))


def _rules(node, helpers):
    if "transfer" in node.name.lower():
        return
    pending = list(_siblings(node.body))
    while pending:
        stmt, previous = pending.pop()
        if isinstance(stmt, (*_DEFS, ast.ClassDef, ast.Lambda)):
            continue
        if isinstance(stmt, ast.If) and _transfer(stmt.test):
            pending.extend(_siblings(stmt.orelse))
            continue
        if (isinstance(stmt, ast.If) and _rejects(stmt.body, helpers)
                and (rule := _guard(stmt.test) or _adjusted_guard(previous, stmt.test))):
            yield dict(name=node.name, line=stmt.lineno, kind=rule[0], field=rule[1])
        for field in ("body", "orelse", "finalbody", "handlers", "cases"):
            pending.extend(_siblings(getattr(stmt, field, ())))


def _number(node):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        value = _literal(node.operand)
        return -value if type(value) is int else None
    value = _literal(node)
    return value if type(value) is int else None


def _service_only(data, previous, stmt):
    """A clear service sale does not exercise a product boundary."""
    if isinstance(data, ast.Name):
        if not (isinstance(previous, ast.Assign) and len(previous.targets) == 1
                and isinstance(previous.targets[0], ast.Name) and previous.targets[0].id == data.id
                and previous.col_offset == stmt.col_offset
                and sum(isinstance(n, ast.Name) and n.id == data.id for n in ast.walk(stmt)) == 1):
            return False
        data = previous.value
    if not isinstance(data, ast.Dict):
        return False
    keys = [_literal(k) for k in data.keys]
    allowed = {"client_id", "branch_id", "service", "price", "method"} | _QTY
    if len(set(keys)) != len(keys) or not set(keys) <= allowed or "service" not in keys:
        return False
    service = _literal(data.values[keys.index("service")])
    return isinstance(service, str) and bool(service.strip())


def _request(call, previous, stmt):
    """Recognize the resource and verb. A dictionary is an implicit POST in req."""
    name = name_of(call.func)
    if not name or not call.args:
        return
    client, _, method = name.rpartition(".")
    if method not in ("req", "request", "get", "post", "put", "delete", "patch"):
        return
    args = call.args
    kw = {k.arg: k.value for k in call.keywords}
    verb = method.upper() if method not in ("req", "request") else None
    if len(args) >= 2 and _literal(args[0]) in ("POST", "GET", "PUT", "DELETE", "PATCH"):
        verb, args = _literal(args[0]), args[1:]
    resource = _literal(args[0])
    if not isinstance(resource, str):
        return
    resource = resource.split("?")[0].strip("/").split("/")[-1]
    data = args[1] if len(args) > 1 else kw.get("json", kw.get("data", kw.get("body")))
    if "method" in kw or len(args) > 2:
        verb = _literal(kw.get("method", args[2] if len(args) > 2 else None)) or "?"
    if verb is None:
        verb = "POST" if isinstance(data, ast.Dict) else "GET" if data is None else "?"
    kind = next((k for k, values in _ROUTES.items() if resource in values), None)
    if not kind and not client:
        return
    if (kind == "sale" and len(args) <= 2 and set(kw) <= {"json", "data", "body", "method", "headers"}
            and (len(args) > 1) + len(kw.keys() & {"json", "data", "body"}) == 1
            and _service_only(data, previous, stmt)):
        kind = None
    if method == "get" and client.split(".")[-1] not in ("client", "requests", "http"):
        return
    payload = {_literal(k): v for k, v in zip(data.keys, data.values)} if isinstance(data, ast.Dict) else {}
    scope = {k: ast.dump(v) for k, v in {**payload, **kw}.items()
             if k in ("branch_id", "account_id", "tenant_id", "user_id", "token", "headers")}
    return dict(kind=kind, client=client, scope=scope, verb=verb, payload=payload,
                line=call.lineno, success=False, refused=False)


def _linear(block):
    for stmt in block:
        if (isinstance(stmt, ast.With) and len(stmt.items) == 1 and stmt.items[0].optional_vars is None
                and isinstance(call := stmt.items[0].context_expr, ast.Call)
                and name_of(call.func) == "self.subTest"):
            yield from _linear(stmt.body)
        else:
            yield stmt


def _test_cases(node):
    """Associate only local values from the same linear execution of a test method."""
    bindings, requests, operations = {}, {}, []

    def reference(expr):
        if isinstance(expr, ast.Name):
            return bindings.get(expr.id, (None, None))
        if isinstance(expr, ast.Call):
            return requests.get(expr), "response"
        if isinstance(expr, (ast.Subscript, ast.Attribute)):
            response, part = reference(expr.value)
            key = _field(expr)
            if part == "response" and key in (0, 1, "status_code", "status"):
                return response, "body" if key == 1 else "status"
            if (response and part == "body" and type(key) is int and response["kind"] == "product"
                    and response["verb"] == "GET"):
                return dict(response, payload={}), "body"
            if part == "body" and key in _STOCK | {"id"}:
                return response, key
        return None, None

    def match(req):
        payload = req["payload"]
        fields = _DELTA if req["kind"] == "adjust" else _QTY
        change = next((payload[k] for k in fields if k in payload), None)
        amount = _number(change)
        sign = -1 if req["kind"] == "adjust" else 1
        increase = req["kind"] == "adjust" and amount is not None and amount > 0
        if (amount == 0 or sign == 1 and amount is not None and amount < 0
                or amount is None and isinstance(change, ast.Constant)):
            return False
        product, part = reference(payload.get("product_id", payload.get("produto_id")))
        if not product or product["kind"] != "product" or part != "id":
            return False if increase else None
        if (product["client"] != req["client"] or product["refused"]
                or any(product["scope"][k] != req["scope"][k]
                       for k in product["scope"].keys() & req["scope"].keys())):
            return False
        if product["verb"] != "POST" and product["payload"]:
            return None
        # Even an increase invalidates the opening balance. A later refusal does not restore it.
        previous = product.get("last")
        if not previous or previous["refused"]:
            product["last"] = req
        if increase:
            return False
        if product["last"] is not req:
            return None
        size = next((product["payload"][k] for k in _STOCK if k in product["payload"]), None)
        initial = _number(size)
        if initial is not None and initial <= 0:
            return False
        if amount is None:
            negative = isinstance(change, ast.UnaryOp) and isinstance(change.op, ast.USub)
            source, key = reference(change.operand if negative else change)
            if source and key in _STOCK:
                return source is product and negative == (sign == -1)
            return None
        return None if initial is None else initial == amount*sign

    def check(left, right):
        response, part = reference(left)
        code = _number(right)
        if not response or code is None:
            return
        if part == "status":
            response["success"] |= 200 <= code < 300
            response["refused"] |= code >= 400
        elif part in _STOCK and response["kind"] in _LABELS:
            response["success"] |= code == 0
            if code != 0:
                response["nonzero"] = True

    for stmt, previous in _siblings(list(_linear(node.body))):
        if not isinstance(stmt, (ast.Assign, ast.Expr, ast.Assert)):
            continue
        found = []
        pending = [stmt]
        while pending:
            call = pending.pop()
            if isinstance(call, ast.Lambda):
                continue
            pending.extend(ast.iter_child_nodes(call))
            if isinstance(call, ast.Call) and (req := _request(call, previous, stmt)):
                requests[call] = req
                found.append(req)
        for req in found:
            if req["kind"] in _LABELS and req["verb"] in ("POST", "?"):
                req["match"] = match(req) if req["verb"] == "POST" else None
                operations.append(req)
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target = stmt.targets[0]
            response, part = reference(stmt.value)
            if isinstance(target, ast.Name):
                bindings[target.id] = response, part
            elif isinstance(target, ast.Tuple) and len(target.elts) == 2 and part == "response":
                for var, key in zip(target.elts, ("status", "body")):
                    if isinstance(var, ast.Name):
                        bindings[var.id] = response, key
        if (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)
                and _field(stmt.value.func) == "assertEqual" and len(stmt.value.args) >= 2):
            a, b = stmt.value.args[:2]
        elif (isinstance(stmt, ast.Assert) and isinstance(stmt.test, ast.Compare)
              and len(stmt.test.ops) == 1 and isinstance(stmt.test.ops[0], ast.Eq)):
            a, b = stmt.test.left, stmt.test.comparators[0]
        else:
            continue
        check(a, b)
        check(b, a)
    cases = []
    for req in operations:
        if req["refused"] or req.get("nonzero") or req["match"] is False:
            continue
        observed = req["match"] and req["success"]
        cases.append(dict(kind=req["kind"], line=req["line"], status="observed" if observed else "unknown"))
    return bool(requests), cases


def facts(path, text):
    if not path.endswith(".py"):
        return {}
    test = _TEST.search(path) or path.endswith("_test.py")
    try:
        if len(text) > 256*1024:
            raise ValueError
        if not test and not any(s in text for s in _STOCK):
            return {}
        tree = ast.parse(text)
        helpers = {} if test else _raising_helpers(tree)
        rules, cases, http = [], [], False
        for item in tree.body:
            for node in item.body if isinstance(item, ast.ClassDef) else [item]:
                if not isinstance(node, _DEFS):
                    continue
                if test and node.name.startswith("test"):
                    seen, samples = _test_cases(node)
                    http |= seen
                    cases.extend(samples)
                elif not test:
                    rules.extend(_rules(node, helpers))
        if len(cases) > 256 or len(rules) > 32:
            raise ValueError
        return dict(http=http, cases=cases, rules=rules) if http or rules else {}
    except (ValueError, SyntaxError, RecursionError):
        return dict(incomplete=True) if test else {}


def audit(project, paths=None):
    selected = None if paths is None else set(paths)
    tests, cases, rules = set(), [], []
    incomplete = any(path.endswith(".py") and (_TEST.search(path) or path.endswith("_test.py"))
                     for path in project.skipped)
    for path, record in project.records.items():
        data = record.get("stock")
        if data is None:
            data = facts(path, project.files[path])
        incomplete |= data.get("incomplete", False)
        if data.get("http"):
            tests.add(path)
        cases.extend(dict(row, path=path) for row in data.get("cases", ()))
        rules.extend(dict(row, path=path) for row in data.get("rules", ()))
    if not tests:
        return []
    counts = Counter(r["kind"] for r in rules)
    result = []
    for rule in sorted(rules, key=lambda row: (row["path"], row["line"])):
        path, kind = rule["path"], rule["kind"]
        if counts[kind] != 1 or selected is not None and path not in selected and not tests.intersection(selected):
            continue
        hits = [row for row in cases if row["kind"] == kind]
        observed = [row for row in hits if row["status"] == "observed"]
        status = "observed" if observed else "unknown" if hits or incomplete else "missing"
        refs = [dict(path=row["path"], line=row["line"]) for row in (observed or hits)[:3]]
        case = dict(name=_LABELS[kind], status=status, tests=refs)
        key = sha256("\0".join((path, rule["name"], rule["field"], kind)).encode()).hexdigest()
        note = {"observed": "Static example found", "unknown": "Inconclusive example",
                "missing": "Check for a test covering"}[status]
        result.append(dict(path=path, line=rule["line"], name=rule["name"], key=key,
                           scenarios=[case], gaps=int(status == "missing"),
                           confidence="medium" if status == "unknown" else "high",
                           note=f"{note} · {_LABELS_EN[kind]}. Static analysis of requests."))
    return result
