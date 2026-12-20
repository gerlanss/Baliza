"""Inputs observed in test calls. Does not execute the project or measure coverage."""
import ast
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import re

from .bounds import calculation
from .frameworks import _JS, _TRIVIA
from .import_forms import name_of
from .languages import _NAME
from .portable import _TEST, _resolve, imports


_MAX_CHARS = 256 * 1024
_CATEGORY = re.compile(r"[\w.-]{1,32}")
_NUMBER = re.compile(r"(?:\d+(?:\.\d+)?|\.\d+)")
_LEX = re.compile(_TRIVIA.pattern + "|" + _NUMBER.pattern + "|" + _NAME.pattern
                  + r"|===?|!==?|[<>]=|=>|\.\.\.|&&|\|\||\S")
_REGEX = re.compile(r"/(?:\\.|[^/\\\[\r\n]|\[(?:\\.|[^\]\\\r\n])*\])+/[a-z]*")
_COMPARE = {"<", "<=", ">", ">=", "==", "!=", "===", "!=="}


def _number(value):
    return type(value) in (int, float) and abs(value) < 10**12


def _literal(value):
    if _number(value) or isinstance(value, bool) or isinstance(value, str) and _CATEGORY.fullmatch(value):
        return value


def _operation(a, op, b):
    if not _number(a) or not _number(b):
        return None
    if op == "+":
        return _literal(a+b)
    if op == "-":
        return _literal(a-b)
    if op == "*":
        return _literal(a*b)
    if op == "/" and b:
        return _literal(a/b)


def _guard(guards, name, value, *, other=False):
    if value is None or other and (name == value or [value, "param", name] in guards):
        return
    kind = "param" if other else "number" if _number(value) else "category"
    item = [name, kind, value]
    if len(guards) < 8 and item not in guards:
        guards.append(item)


class _Token(str):
    """Balanced groups are one token for separating arguments and statements."""


def _tokens(text):
    blocks = [[]]
    line, pos, skip = 1, 0, 0
    for index, match in enumerate(_LEX.finditer(text)):
        if index > 32000 or len(blocks) > 32:
            raise ValueError
        if match.start() < skip:
            continue
        word = match[0]
        if word.startswith(("//", "/*", "<!--")):
            continue
        if word == "/" and (not blocks[-1] or blocks[-1][-1] in ("=", ":", "return", "=>", ",", "!")):
            if regex := _REGEX.match(text, match.start()):
                skip, word = regex.end(), "?"
        if word in (")", "]", "}"):
            if len(blocks) < 2 or blocks[-2][-1] != {")": "(", "]": "[", "}": "{"}[word]:
                raise ValueError
            group = blocks[-2][-1]
            group.size = index-group.start+1
            blocks.pop()
            continue
        line += text.count("\n", pos, match.start())
        pos = match.start()
        tok = _Token(word if len(word) <= 96 else "?")
        tok.line = line
        tok.size = 1
        tok.parts = []
        blocks[-1].append(tok)
        if tok in ("(", "[", "{"):
            tok.start = index
            blocks.append(tok.parts)
    if len(blocks) != 1:
        raise ValueError
    return blocks[0]


def _split(tokens, sep=","):
    start = 0
    for i, word in enumerate(tokens):
        if word == sep:
            yield tokens[start:i]
            start = i+1
    if start < len(tokens):
        yield tokens[start:]


def _end(tokens, start):
    for i in range(start, len(tokens)):
        if i-start >= 1024:
            raise ValueError
        if tokens[i] == ";" or i > start and tokens[i].line > tokens[i-1].line and (
                tokens[i] in ("const", "let", "return", "export", "if", "for", "function")
                or tokens[i] in ("test", "it", "expect", "assert")):
            return i
    return len(tokens)


def _js_value(expr, env, helpers):
    """Closed grammar for test data. None means an unknown value."""
    if not expr or len(expr) > 96:
        return None
    if "as" in expr:
        expr = expr[:expr.index("as")]
        if not expr:
            return None
    word = expr[0]
    if len(expr) == 1:
        if word == "(":
            return _js_value(word.parts, env, helpers)
        if word == "[":
            result = []
            for part in _split(word.parts):
                spread = part[:1] == ["..."]
                value = _js_value(part[int(spread):], env, helpers)
                if spread and not isinstance(value, list):
                    return None
                result.extend(value if spread else [value])
                if len(result) > 64:
                    raise ValueError
            return result
        if word == "{":
            row = {}
            for field in _split(word.parts):
                if not field or not _NAME.fullmatch(field[0]):
                    return None
                if len(field) == 1:
                    row[field[0]] = env.get(field[0])
                elif field[1] == ":":
                    row[field[0]] = _js_value(field[2:], env, helpers)
                else:
                    return None
            return row
        if word in ("true", "false"):
            return word == "true"
        if _NUMBER.fullmatch(word):
            return _literal(float(word))
        if word[0] in "'\"`" and word[-1] == word[0]:
            return _literal(word[1:-1])
        return env.get(word)
    if len(expr) == 2 and word == "-":
        return _operation(0, "-", _js_value(expr[1:], env, helpers))
    if len(expr) == 2 and expr[1] == "(" and word in helpers and word not in env:
        params, body = helpers[word]
        values = [_js_value(p, env, helpers) for p in _split(expr[1].parts)]
        if len(params) == len(values):
            return _js_value(body, dict(zip(params, values)), {})
    if len(expr) == 3 and expr[1] == "." and isinstance(env.get(word), dict):
        return env[word].get(expr[2])
    for ops in (("+", "-"), ("*", "/")):
        for i in range(len(expr)-2, 0, -1):
            if expr[i] in ops:
                return _operation(_js_value(expr[:i], env, helpers), expr[i],
                                  _js_value(expr[i+1:], env, helpers))


def _function(tokens, i):
    """Module declarations and arrows with simple positional parameters."""
    name = tokens[i+1]
    if not _NAME.fullmatch(name):
        return
    if tokens[i] == "function" and tokens[i+2] == "(":
        args = tokens[i+2].parts
        pos = i+3
        if tokens[pos] == ":":
            while pos < len(tokens) and tokens[pos] not in ("{", ";"):
                pos += 1
        if pos >= len(tokens) or tokens[pos] != "{":
            return
        body = tokens[pos].parts
    elif tokens[i] == "const" and tokens[i+2] == "=" and tokens[i+4] == "=>":
        args = tokens[i+3].parts if tokens[i+3] == "(" else [tokens[i+3]]
        body = tokens[i+5:_end(tokens, i+5)]
        if body and body[0] == "{":
            body = body[0].parts
    else:
        return
    params, defaults = [], {}
    for arg in _split(args):
        if not arg or not _NAME.fullmatch(arg[0]) or len(params) >= 12:
            return
        params.append(arg[0])
        if "=" in arg:
            defaults[arg[0]] = _literal(_js_value(arg[arg.index("=")+1:], {}, {}))
    if params and body and len(body) <= 1024:
        pos = i-int(i > 0 and tokens[i-1] == "async")
        default = pos > 0 and tokens[pos-1] == "default"
        pos -= int(default)
        public = pos > 0 and tokens[pos-1] == "export"
        return dict(name=name, line=name.line, params=params, defaults=defaults, guards=[],
                    public=public, default=public and default), body


def _functions(tokens):
    for i, tok in enumerate(tokens[:-3]):
        if tok == "function" or tok == "const" and i+5 < len(tokens):
            if entry := _function(tokens, i):
                yield entry


def _js_guards(fn, body):
    guards, params = fn["guards"], fn["params"]
    for i, tok in enumerate(body):
        if tok == "switch" and body[i+1:i+3] == ["(", "{"]:
            arg, cases = body[i+1].parts, body[i+2].parts
            if len(arg) == 1 and arg[0] in params:
                for j, case in enumerate(cases[:-2]):
                    if case == "case" and cases[j+2] == ":":
                        _guard(guards, arg[0], _js_value([cases[j+1]], {}, {}))
        if tok == "if" and body[i+1:i+2] == ["("]:
            test = body[i+1].parts
            if test[:1] == ["!"]:
                test = test[1:]
            if len(test) == 1 and test[0] in params:
                _guard(guards, test[0], True)
        if tok in ("(", "{") and (not i or body[i-1] != "=>") and not (
                tok == "(" and "=>" in tok.parts or tok == "{" and i >= 3 and body[i-3] == "function"):
            _js_guards(fn, tok.parts)
        if (tok not in _COMPARE or i == 0 or i+1 >= len(body)
                or i > 1 and body[i-2] in ("+", "-", "*", "/", ".")
                or i+2 < len(body) and body[i+2] in ("+", "-", "*", "/", ".", "(")):
            continue
        left, right = body[i-1], body[i+1]
        if left not in params and right in params:
            left, right = right, left
        if left not in params:
            continue
        if right in params:
            _guard(guards, left, right, other=True)
        else:
            value = _js_value(body[i+1:i+3] if right == "-" else [right], {}, {})
            if _number(value) or tok in ("==", "!=", "===", "!=="):
                _guard(guards, left, value)


def _flat(tokens):
    for word in tokens:
        yield word
        if word in ("(", "[", "{"):
            yield from _flat(word.parts)
            yield {"(": ")", "[": "]", "{": "}"}[word]


_ID = r"[\w$]+"
_SUM = re.compile(
    rf'({_ID})\.filter\(\(?({_ID})\)?=>\2\.({_ID})(===|!==)["\']([\w.-]{{1,32}})["\']\)'
    rf'\.reduce\(\(({_ID}),({_ID})\)=>\6\+(?:({_ID})\()?\7\.({_ID})\)?,0\)')


def _positive_filter(expr, origin, field, value):
    """The filter must read the summed field itself before transforming the parts."""
    tag, amount = re.escape(field), re.escape(value)
    return bool(re.fullmatch(
        rf"{re.escape(origin)}\.filter\(\(?({_ID})\)?=>(?:\1\.{tag}&&)?\1\.{amount}>0\)"
        rf"\.map\(\(?({_ID})\)?=>\(\{{{tag}:\2\.{tag},{amount}:(?:{_ID}\()?\2\.{amount}\)?,?\}}\)\)",
        expr))


def _cent_rule(fn, body):
    """Sums of two complementary partitions linked to a total at the same scale."""
    params = fn["params"]
    if len(params) < 2 or "reduce" not in body or "round" not in _flat(body):
        return
    local = {body[i+1]: "".join(_flat(body[i+3:_end(body, i+3)]))
             for i, token in enumerate(body[:-3]) if token == "const" and body[i+2] == "="}
    scale = {k for k, v in local.items() if re.fullmatch(
        rf"\(({_ID})(?::number)?\)=>Math\.round\((?:{_ID}\()?\1\)?\*100\)", v)}
    sums = {}
    for name, expr in local.items():
        if match := _SUM.fullmatch(expr):
            seq, _, field, op, category, _, _, convert, value = match.groups()
            sums[op] = (seq, field, category, convert, value), name
    if len(sums) != 2 or sums["==="][0] != sums["!=="][0]:
        return
    (seq, field, category, convert, value), include = sums["==="]
    exclude = sums["!=="][1]
    normalized = local.get(seq, "")
    origin = normalized.partition(".")[0] if normalized else seq
    if origin not in params or normalized and (".map(" not in normalized or
            f".{field}" not in normalized or f".{value}" not in normalized):
        return
    for key, expr in local.items():
        match = re.fullmatch(rf"({_ID})\(({_ID})\)", expr)
        if not match or match[1] not in scale or match[2] not in params:
            continue
        if convert != match[1] and (convert or f"{value}:{match[1]}(" not in normalized):
            continue
        if not any(v in (f"{exclude}>{key}", f"{key}<{exclude}") for v in local.values()):
            continue
        if any(f"{key}-{exclude}" in v for v in local.values()) and any(
                f"-{include}" in v for v in local.values()):
            return dict(seq=origin, total=match[2], field=field, category=category, value=value,
                        positive=_positive_filter(normalized, origin, field, value))


def _js_production(tokens):
    functions = list(_functions(tokens))
    rules = {}
    for fn, body in functions:
        _js_guards(fn, body)
        if rule := _cent_rule(fn, body):
            fn["sum"] = rule
            rules[fn["name"]] = (rule, fn["params"])
    # A simple local wrapper can prepare the same fields before calling the rule.
    for fn, body in functions:
        if rules and "sum" not in fn:
            for i, word in enumerate(body[:-1]):
                if word not in rules or body[i+1] != "(" or i and body[i-1] == ".":
                    continue
                rule, params = rules[word]
                inputs = dict(zip(params, _split(body[i+1].parts)))
                seq, total = inputs.get(rule["seq"], []), inputs.get(rule["total"], [])
                if len(seq) != 1 or len(total) != 1 or total[0] not in fn["params"]:
                    continue
                origin = seq[0]
                positive = rule["positive"]
                if origin not in fn["params"]:
                    for j in range(i-4):
                        if body[j:j+3] == ["const", origin, "="] and body[j+3] in fn["params"]:
                            expr = "".join(_flat(body[j+3:_end(body, j+3)]))
                            if ".map(" in expr and all("."+rule[k] in expr for k in ("field", "value")):
                                origin = body[j+3]
                                positive = _positive_filter(expr, origin, rule["field"], rule["value"])
                if origin in fn["params"]:
                    fn["sum"] = dict(rule, seq=origin, total=total[0], positive=positive)
        if fn["guards"] or "sum" in fn:
            yield fn


class _Samples:
    """Also bound expansion of nested loops and reused values."""
    def __init__(self):
        self.budget = 40000
        self.calls = []

    def spend(self, size):
        self.budget -= size
        if self.budget < 0:
            raise ValueError

    def store(self, value):
        # Compare categories only. Do not cache text supplied by tests.
        self.spend(1)
        if isinstance(value, dict):
            return {key: self.store(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.store(item) for item in value]
        return _digest(value)

    def add(self, name, line, args, kwargs=None):
        if len(self.calls) >= 512:
            raise ValueError
        self.calls.append(dict(name=name, line=line, args=self.store(args), kwargs=self.store(kwargs or {})))


def _digest(value):
    return sha256(value.encode("utf-8")).hexdigest()[:24] if isinstance(value, str) else value


def _js_tests(tokens, names):
    helpers, samples = {}, _Samples()
    for fn, body in _functions(tokens):
        data = body[int(body[0] == "return"):]
        if len(data) == 1 or len(data) == 2 and data[1] == ";":
            if data[0] in ("(", "{", "["):
                helpers[fn["name"]] = fn["params"], data[:1]

    def value(expr, env):
        samples.spend(sum(tok.size for tok in expr))
        if expr and expr[0] in helpers:
            samples.spend(helpers[expr[0]][1][0].size)
        return _js_value(expr, env, helpers)

    def bind(pattern, data):
        if pattern == "[":
            return {part[0]: data[i] if isinstance(data, list) and i < len(data) else None
                    for i, part in enumerate(_split(pattern.parts)) if part}
        if pattern == "{":
            return {part[0]: data.get(part[0]) if isinstance(data, dict) else None
                    for part in _split(pattern.parts) if part}
        return {pattern: data}

    def callback(block, env, rows, active):
        args = list(_split(block.parts))
        if not args or not (cb := args[-1]):
            return
        if "=>" in cb and 0 < (pos := cb.index("=>")) < len(cb)-1:
            params = cb[pos-1]
            body = cb[pos+1].parts if cb[pos+1] == "{" else cb[pos+1:]
        elif "function" in cb and cb[-2:] == ["(", "{"]:
            params, body = cb[-2], cb[-1].parts
        else:
            return
        params = list(_split(params.parts)) if params == "(" else [[params]]
        for row in rows if isinstance(rows, list) else [None]:
            args = row if isinstance(row, list) else [row]
            local = env.copy()
            for j, param in enumerate(params):
                if param:
                    local.update(bind(param[0], args[j] if j < len(args) else None))
            scan(body, local, active)

    def scan(words, env, active):
        samples.spend(1+len(words))
        for i, tok in enumerate(words[:-1]):
            if tok == "function" and words[i+1] in names:
                env[words[i+1]] = None
        i = 0
        while i < len(words):
            tok = words[i]
            prev = words[i-1] if i else ""
            if tok in ("it", "test", "describe") and prev != ".":
                pos = i+1
                rows = None
                if words[pos:pos+3] == [".", "each", "("]:
                    rows = value(words[pos+2].parts, env)
                    pos += 3
                if words[pos:pos+1] == ["("]:
                    callback(words[pos], env, rows, tok != "describe")
                    i = pos+1
                    continue
            if tok == "for" and words[i+1:i+3] == ["(", "{"]:
                header = words[i+1].parts
                if header[:1] == ["const"] and header[2:3] == ["of"]:
                    rows = value(header[3:], env)
                    for item in rows if isinstance(rows, list) else [None]:
                        scan(words[i+2].parts, {**env, **bind(header[1], item)}, active)
                i += 3
                continue
            if tok == "function":
                while i < len(words) and words[i] != "{":
                    i += 1
            elif tok in ("const", "let", "var") and i+2 < len(words):
                pattern = words[i+1]
                end = _end(words, i+2)
                if "=" in words[i+2:end]:
                    start = words.index("=", i+2, end)+1
                    expr = words[start:end]
                    if "=>" not in expr:
                        if active:
                            scan(expr, env.copy(), active)
                        env.update(bind(pattern, value(expr, env) if tok == "const" else None))
                    elif pattern not in helpers:
                        env[pattern] = None
                i = end
                continue
            elif (active and tok in names and tok not in env and prev != "."
                  and words[i+1:i+2] == ["("]):
                args = [value(arg, env) for arg in _split(words[i+1].parts)]
                samples.add(tok, tok.line, args)
            elif tok == "(":
                assertion = prev in ("assert", "expect") or i >= 3 and words[i-3:i-1] == ["assert", "."]
                if assertion or active and "=>" not in tok.parts:
                    scan(tok.parts, env.copy(), True)
            elif tok == "{" and active and prev != "=>":
                scan(tok.parts, env.copy(), True)
            i += 1
    scan(tokens, {}, False)
    return samples.calls


_DEFS = (ast.AsyncFunctionDef, ast.FunctionDef)


def _py_value(node, env):
    if isinstance(node, ast.Constant):
        return _literal(node.value)
    if isinstance(node, ast.Name):
        return env.get(node.id)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return _operation(0, "-", _py_value(node.operand, env))
    if isinstance(node, ast.BinOp):
        ops = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}
        return _operation(_py_value(node.left, env), ops.get(type(node.op)), _py_value(node.right, env))
    if isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) <= 64:
        return [_py_value(arg, env) for arg in node.elts]


def _computed_guards(node, params):
    """Relate the first pure calculation to original arguments without evaluating the function."""
    if node.decorator_list:
        return []
    body = node.body[1:] if ast.get_docstring(node) is not None else node.body
    if not body:
        return []
    previous = None
    if isinstance(body[0], (ast.Assign, ast.AnnAssign)):
        previous, body = body[0], body[1:]
    if not body or not isinstance(body[0], (ast.If, ast.Return)):
        return []
    predicate = body[0].test if isinstance(body[0], ast.If) else body[0].value
    # Here boundary values matter in either direction. The stock rule,
    # by contrast, requires a proven rejection branch.
    result = calculation(previous, predicate) or calculation(previous, ast.UnaryOp(ast.Not(), predicate))
    if not result:
        return []
    expr, edges = result
    if not all(isinstance(term, ast.Name) and term.id in params for term in (expr.left, expr.right)):
        return []
    left, right = expr.left.id, expr.right.id
    if left == right or previous is not None and expr is not previous.value:
        return []
    operation = "+" if isinstance(expr.op, ast.Add) else "-"
    return [[left, operation, [right, edges[side][0]]] for side in ("lower", "upper")
            if side in edges and _number(edges[side][0])]


def _py_function(node):
    args = [x.arg for x in node.args.posonlyargs + node.args.args]
    defaults = dict(zip(reversed(args), (_py_value(v, {}) for v in reversed(node.args.defaults))))
    args.extend(x.arg for x in node.args.kwonlyargs)
    defaults.update({x.arg: _py_value(v, {}) for x, v in zip(node.args.kwonlyargs, node.args.kw_defaults)})
    guards = _computed_guards(node, args)
    # A parameter reused for the result no longer represents the input.
    # Only the derived relation above retains the original arguments in that case.
    direct = set(args) - {n.id for n in ast.walk(node)
                          if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del))}
    stack = node.body.copy()
    while stack:
        expr = stack.pop()
        if isinstance(expr, (*_DEFS, ast.ClassDef, ast.Lambda)):
            continue
        stack.extend(ast.iter_child_nodes(expr))
        if isinstance(expr, (ast.If, ast.IfExp)) and isinstance(expr.test, ast.Name) and expr.test.id in direct:
            _guard(guards, expr.test.id, True)
        if isinstance(expr, ast.Compare) and len(expr.ops) == 1 and not isinstance(expr.ops[0], (ast.In, ast.NotIn)):
            left, right = expr.left, expr.comparators[0]
            if not isinstance(left, ast.Name):
                left, right = right, left
            if isinstance(left, ast.Name) and left.id in direct:
                if isinstance(right, ast.Name) and right.id in direct:
                    _guard(guards, left.id, right.id, other=True)
                else:
                    _guard(guards, left.id, _py_value(right, {}))
    if guards:
        return dict(name=node.name, line=node.lineno, params=args, defaults=defaults, guards=guards)


def _py_tests(tree):
    samples, bindings = _Samples(), {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                bindings[alias.asname or alias.name] = [node.module, alias.name]
        if isinstance(node, ast.Import):
            for alias in node.names:
                bindings[alias.asname or alias.name] = [alias.name, None]

    def walk(node, env):
        samples.spend(1)
        if isinstance(node, (*_DEFS, ast.ClassDef, ast.Lambda)):
            return
        if isinstance(node, (ast.ImportFrom, ast.Import)):
            for alias in node.names:
                env[alias.asname or alias.name.split(".")[0]] = None
            return
        if isinstance(node, ast.For):
            rows = _py_value(node.iter, env)
            for row in rows if isinstance(rows, list) else [None]:
                local = env.copy()
                if isinstance(node.target, ast.Name):
                    local[node.target.id] = row
                elif isinstance(node.target, ast.Tuple):
                    for i, name in enumerate(node.target.elts):
                        if isinstance(name, ast.Name):
                            local[name.id] = row[i] if isinstance(row, list) and i < len(row) else None
                for stmt in node.body:
                    walk(stmt, local)
            return
        if isinstance(node, ast.Call):
            name = name_of(node.func) or ""
            binding = name if name in bindings else name.rpartition(".")[0]
            if binding in bindings and binding not in env:
                args = [_py_value(a, env) for a in node.args]
                kwargs = {v.arg: _py_value(v.value, env) for v in node.keywords if v.arg}
                samples.add(name, node.lineno, args, kwargs)
        for child in ast.iter_child_nodes(node):
            walk(child, env)
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            env[node.targets[0].id] = _py_value(node.value, env)
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign, ast.NamedExpr)) and isinstance(node.target, ast.Name):
            expr = (ast.BinOp(node.target, node.op, node.value) if isinstance(node, ast.AugAssign)
                    else node.value)
            env[node.target.id] = _py_value(expr, env)

    for item in tree.body:
        for node in item.body if isinstance(item, ast.ClassDef) else [item]:
            if not isinstance(node, _DEFS) or not node.name.startswith("test"):
                continue
            args = {x.arg: None for x in node.args.args}
            args.update({n.name: None for n in node.body if isinstance(n, _DEFS)})
            contexts = [args]
            for decorator in node.decorator_list:
                if (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
                        and decorator.func.attr == "parametrize" and len(decorator.args) >= 2):
                    names, values = decorator.args[:2]
                    rows = _py_value(values, {})
                    if isinstance(names, ast.Constant) and isinstance(names.value, str) and isinstance(rows, list):
                        fields = [s.strip() for s in names.value.split(",")]
                        contexts = [dict(args, **dict(zip(fields, v if isinstance(v, list) else [v]))) for v in rows]
            for env in contexts:
                for stmt in node.body:
                    walk(stmt, env)
    return dict(bindings=bindings, calls=samples.calls)


def _test(path):
    return bool(_TEST.search(path) or path.endswith("_test.py"))


def facts(path, text):
    """Local index facts. An import destination can change later."""
    if not path.endswith((*_JS, ".py")) or path.endswith((".d.ts", ".d.mts", ".d.cts")):
        return {}
    test = _test(path)
    try:
        if len(text) > _MAX_CHARS:
            raise ValueError
        if path.endswith(".py"):
            tree = ast.parse(text)
            if test:
                return _py_tests(tree)
            functions = [row for node in tree.body if isinstance(node, _DEFS) and (row := _py_function(node))]
        elif test:
            names = {k for row in imports(text) for k in row["names"]}
            return dict(calls=_js_tests(_tokens(text), names)) if names else {}
        else:
            if "function" not in text and "=>" not in text:
                return {}
            functions = list(_js_production(_tokens(text)))
        return dict(functions=functions[:96]) if functions else {}
    except (ValueError, SyntaxError, RecursionError, OverflowError):
        return dict(incomplete=True) if test else {}


def _relations(rule, args):
    """Classify data in cents. Do not infer the operation's return value."""
    items, total = args.get(rule["seq"]), args.get(rule["total"])
    group, target = rule["category"], rule["total"]
    labels = [
        "misto com falta de 1 centavo",
        f"sem {group}, soma = {target} + 1 centavo",
        f"demais parcelas = {target} + 1 centavo mesmo com {group}",
        f"só {group} com falta de 1 centavo",
        f"sem {group} com falta de 1 centavo",
        f"misto com soma igual a {target}",
        f"misto com sobra de 1 centavo em {group}",
        f"várias parcelas de {group}",
        "arredondamento de fração de centavo",
    ]
    positive = rule.get("positive")
    if positive:
        labels.append(f"uma parcela com {rule['value']} zero e outra positiva")
    if not (_number(total) and isinstance(items, list)):
        return dict.fromkeys(labels)

    def cents(number):
        return int((Decimal(str(number))*100).to_integral_value(rounding=ROUND_HALF_UP))

    included, excluded, rounded, zero = [], [], False, False
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get(rule["field"]), str):
            return dict.fromkeys(labels)
        raw = item.get(rule["value"])
        if not _number(raw) or raw < 0 or raw == 0 and not positive:
            return dict.fromkeys(labels)
        if raw == 0:
            zero = True
            continue
        number = cents(raw)
        rounded |= abs(raw*100-number) > 1e-7
        (included if item[rule["field"]] == _digest(group) else excluded).append(number)
    mixed = bool(included and excluded)
    rest = sum(excluded)-cents(total)
    delta = rest+sum(included)
    results = [
        mixed and delta == -1,
        not included and rest == 1,
        mixed and rest == 1,
        bool(included) and not excluded and delta == -1,
        not included and bool(excluded) and delta == -1,
        mixed and delta == 0,
        mixed and rest <= 0 and delta == 1,
        len(included) > 1,
        rounded,
    ]
    if positive:
        results.append(zero and bool(included or excluded))
    return dict(zip(labels, results))


def _checks(fn, call):
    args = {name: _digest(value) for name, value in fn["defaults"].items()}
    args.update(zip(fn["params"], call["args"]))
    args.update(call["kwargs"])
    if "sum" in fn:
        yield from _relations(fn["sum"], args).items()
    for param, kind, rule in fn["guards"]:
        value = args.get(param)
        if kind in ("+", "-"):
            right, rule = rule
            operand = args.get(right)
            # Do not extrapolate floating-point, symbolic or Boolean values.
            value = (_operation(value, kind, operand)
                     if type(value) is int and type(operand) is int else None)
            param, kind = f"{param} {kind} {right}", "number"
        if kind == "category":
            valid = isinstance(value, type(rule))
            yield f"{param} = {rule}", (value == _digest(rule) if valid else None)
            if sum(g[0] == param for g in fn["guards"]) == 1:
                yield f"{param} != {rule}", (value != _digest(rule) if valid else None)
        else:
            threshold = args.get(rule) if kind == "param" else rule
            valid = _number(value) and _number(threshold)
            label = str(rule).removesuffix(".0") if kind == "number" else rule
            for op, relation in zip(("<", "=", ">"), (-1, 0, 1)):
                yield f"{param} {op} {label}", ((value > threshold)-(value < threshold) == relation
                                                if valid else None)


def _bindings(project, path, facts):
    if path.endswith(".py"):
        for alias, (module, name) in facts.get("bindings", {}).items():
            stem = module.replace(".", "/")
            candidates = [base + stem + ext for base in ("", "src/") for ext in (".py", "/__init__.py")
                          if base + stem + ext in project.records]
            if len(candidates) == 1:
                yield alias, (candidates[0], name)
    else:
        for row in project.records[path]["imports"]:
            target, _ = _resolve(project.files, project.aliases, path, row["source"])
            if target not in project.records:
                continue
            for alias, original in row["names"].items():
                name = original
                if original == "default":
                    data = project.records[target].get("scenarios", {})
                    defaults = [fn["name"] for fn in data.get("functions", ()) if fn.get("default")]
                    if len(defaults) != 1:
                        continue
                    name = defaults[0]
                yield alias, project.forwards.get((target, name), (target, name))


def scenario_label(name):
    """Display an English label without changing scenario or dismissal identities."""
    exact = {
        "zerar saldo via ajuste": "adjust stock to zero",
        "vender a última unidade": "sell the last unit",
        "misto com falta de 1 centavo": "mixed line items short by one cent",
        "arredondamento de fração de centavo": "fractional-cent rounding",
    }
    if name in exact:
        return exact[name]
    for pattern, translated in (
        (r"sem (.+), soma = (.+) \+ 1 centavo", "without {0}, the sum exceeds {1} by one cent"),
        (r"demais parcelas = (.+) \+ 1 centavo mesmo com (.+)", "other line items exceed {0} by one cent, even with {1}"),
        (r"só (.+) com falta de 1 centavo", "{0} only, short by one cent"),
        (r"sem (.+) com falta de 1 centavo", "without {0}, short by one cent"),
        (r"misto com soma igual a (.+)", "mixed line items totaling {0}"),
        (r"misto com sobra de 1 centavo em (.+)", "mixed line items with a one-cent surplus in {0}"),
        (r"várias parcelas de (.+)", "multiple {0} line items"),
        (r"uma parcela com (.+) zero e outra positiva", "one line item with zero {0} and another with a positive value"),
    ):
        if match := re.fullmatch(pattern, name):
            return translated.format(*match.groups())
    return name

def _report(path, fn, calls, incomplete):
    samples = {}
    for test, call in calls:
        ref = dict(path=test, line=call["line"])
        for name, result in _checks(fn, call):
            row = samples.setdefault(name, dict(name=name, status="unknown" if incomplete else "missing", tests=[]))
            if result:
                row["status"] = "observed"
                if ref not in row["tests"] and len(row["tests"]) < 3:
                    row["tests"].append(ref)
            elif result is None and row["status"] != "observed":
                row["status"] = "unknown"
    gaps = [name for name, case in samples.items() if case["status"] == "missing"]
    unknown = any(case["status"] == "unknown" for case in samples.values())
    note = "Static analysis of direct calls in tests; coverage was not measured."
    if gaps:
        note = "Check " + " and ".join(map(scenario_label, gaps[:2])) + ". " + note
    key = sha256((path+"\0"+fn["name"]).encode("utf-8")).hexdigest()
    return dict(path=path, line=fn["line"], name=fn["name"], key=key, note=note,
                scenarios=list(samples.values()), gaps=len(gaps),
                confidence="medium" if unknown or "sum" in fn else "high")


def _index(project):
    """Cross resolved imports with direct calls. Exclude unrelated namesakes."""
    if hasattr(project, "_scenario_index"):
        return project._scenario_index
    functions, calls, incomplete = {}, defaultdict(list), set()
    for path in project.skipped:
        if _test(path):
            incomplete.add(path.endswith(".py"))
    for path, record in project.records.items():
        data = record.get("scenarios")
        if data is None:
            data = facts(path, project.files[path])
        if data.get("incomplete"):
            incomplete.add(path.endswith(".py"))
        for fn in data.get("functions", ()):
            key = path, fn["name"]
            if key in functions or sum(s["name"] == fn["name"] for s in record["symbols"]) != 1:
                functions[key] = None
            else:
                functions[key] = fn
        if not data.get("calls"):
            continue
        aliases = dict(_bindings(project, path, data))
        for call in data["calls"]:
            name = call["name"]
            alias, _, attr = name.rpartition(".")
            dest, target = aliases.get(alias or name, (None, None))
            if dest and bool(alias) != bool(target):
                calls[dest, target or attr].append((path, call))
    project._scenario_index = functions, calls, incomplete
    return project._scenario_index


def audit(project, paths=None):
    """Direct conditions and stock effects identified in HTTP calls."""
    from . import stock
    selected = None if paths is None else set(paths)
    functions, calls, incomplete = _index(project)
    rows = []
    for key, examples in sorted(calls.items()):
        if not (fn := functions.get(key)):
            continue
        path = key[0]
        if selected is not None and path not in selected and not any(t in selected for t, _ in examples):
            continue
        rows.append(_report(path, fn, sorted(examples, key=lambda e: (e[0], e[1]["line"])),
                            path.endswith(".py") in incomplete))
    rows.extend(dict(item, kind="stock") for item in stock.audit(project,selected))
    return rows


def untested(project, paths=None):
    """Public functions with an explicit rule and no known path from a test."""
    selected = None if paths is None else set(paths)
    functions, calls, incomplete = _index(project)
    reached = set(calls)
    links = defaultdict(set)
    for path, edges in project.outgoing.items():
        for edge in edges:
            target = (edge["path"], edge["name"])
            if _test(path):
                reached.add(target)
            else:
                links[path, edge["caller"]].add(target)
    pending = list(reached)
    while pending:
        for target in links.get(pending.pop(), ()):
            if target not in reached:
                reached.add(target)
                pending.append(target)
    rows = []
    for key, fn in functions.items():
        path, name = key
        if (not fn or key in reached or path.endswith(".py") in incomplete
                or selected is not None and path not in selected
                or not fn.get("public", not name.startswith("_"))
                or not any(type(guard[2]) is not bool for guard in fn["guards"])):
            continue
        rows.append(dict(path=path, name=name, line=fn["line"]))
    return sorted(rows, key=lambda row: (row["path"], row["line"]))
