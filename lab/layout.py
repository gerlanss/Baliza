"""Offline file layout and static responsibility signals from paired phase ZIPs."""

import ast
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from html import escape
import io
from pathlib import Path
import re
import stat
import tokenize
from zipfile import BadZipFile, ZipFile

if __package__:
    from .metrics import inspect_tree
else:
    from metrics import inspect_tree


TOPICS = {
    "Appointments": {"appointment", "appointments", "booking", "bookings"},
    "Sales": {"sale", "sales", "refund", "refunds", "commission", "discount"},
    "Stock": {"stock", "inventory", "transfer", "transfers"},
    "Reorder": {"reorder", "threshold", "thresholds"},
}
ARMS = {"A": "Without Baliza", "B": "With Baliza"}
HANDLERS = {"do_GET", "do_POST", "do_PUT", "do_PATCH", "do_DELETE", "do_HEAD", "do_OPTIONS"}
MARK = re.compile(r"(#|//) baliza:(links|doc)\[([a-f0-9]{12})\] (.+)")


def topics(name):
    words = re.sub(r"([a-z])([A-Z])", r"\1_\2", name).lower()
    parts = set(re.findall("[a-z]+", words))
    result = {label for label, terms in TOPICS.items() if terms & parts}
    if "low_stock" in words or "low-stock" in words:
        result.add("Reorder")
    return result


def literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""


def field(node):
    if isinstance(node, ast.Subscript):
        return literal(node.slice)
    if isinstance(node, ast.Name):
        return node.id
    return node.attr if isinstance(node, ast.Attribute) else ""


class Signals(ast.NodeVisitor):
    """Match observable syntax, with no inference from path names or prose."""

    def __init__(self):
        self.labels = set()
        self.context = set()

    def visit_FunctionDef(self, node):
        old = self.context
        self.context = topics(node.name)
        if node.name in HANDLERS:
            self.labels.add("HTTP")
        for dec in node.decorator_list:
            if (isinstance(dec, ast.Call) and dec.args and literal(dec.args[0]).startswith("/")
                    and field(dec.func) in {"route", "get", "post", "put", "delete", "patch"}):
                self.labels.add("HTTP")
                self.context.update(topics(literal(dec.args[0])))
        for statement in node.body:
            self.visit(statement)
        self.context = old

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_If(self, node):
        # Restrict a dispatcher's route cue to its true branch, including nested guards.
        old = self.context
        terms = node.test.values if isinstance(node.test, ast.BoolOp) and isinstance(node.test.op, ast.And) else [node.test]
        for term in terms:
            if (isinstance(term, ast.Compare) and len(term.ops) == 1 and isinstance(term.ops[0], ast.Eq)
                    and field(term.left) in {"path", "route", "endpoint", "url", "resource"}):
                self.context = self.context | topics(literal(term.comparators[0]))
        self.visit(node.test)
        for statement in node.body:
            self.visit(statement)
        self.context = old
        for statement in node.orelse:
            self.visit(statement)

    def visit_Call(self, node):
        method = field(node.func)
        if method in {"execute", "executemany", "executescript"}:
            self.labels.add("SQL")
        if method in {"send_response", "send_header", "HTTPServer", "ThreadingHTTPServer"}:
            self.labels.add("HTTP")
        self.generic_visit(node)

    def decision(self, node):
        self.labels.update(self.context)
        for part in ast.walk(node):
            if name := field(part):
                self.labels.update(topics(name))

    def visit_Compare(self, node):
        if any(isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) for op in node.ops):
            self.decision(node)
        self.generic_visit(node)

    def visit_BinOp(self, node):
        left, right = ((node.left, node.right) if isinstance(node, ast.BinOp) else (node.target, node.value))
        text = any(isinstance(x, ast.JoinedStr) or isinstance(x, ast.Constant)
                   and isinstance(x.value, (str, bytes)) for x in (left, right))
        if not text and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod)):
            self.decision(node)
        self.generic_visit(node)

    visit_AugAssign = visit_BinOp


def signals(text):
    visitor = Signals()
    try:
        visitor.visit(ast.parse(text, filename=""))
    except (SyntaxError, ValueError, RecursionError):
        return ("Parse unavailable",)
    return tuple(label for label in ("HTTP", "SQL", *TOPICS) if label in visitor.labels)


def effective(path, lines):
    """Ignore standalone navigation and summary notes only with matching body hashes."""
    if not path.endswith((".py", ".js", ".mjs", ".cjs")):
        return lines
    marked = {}
    for i, line in enumerate(lines):
        match = MARK.fullmatch(line)
        if (match and match[1] == ("#" if path.endswith(".py") else "//")
                and sha256(match[4].encode()).hexdigest()[:12] == match[3]):
            marked[i] = match[2]
    if not marked:
        return lines
    if path.endswith(".py"):
        try:
            tokens = tokenize.generate_tokens(io.StringIO("\n".join(lines)).readline)
            comments = {tok.start[0]-1 for tok in tokens if tok.type == tokenize.COMMENT}
        except (tokenize.TokenError, IndentationError, SyntaxError):
            return lines
        omit = marked.keys() & comments
    else:
        # Do not discard a matching line in a template literal.
        omit = {i for i, kind in marked.items() if (kind == "doc" and i == len(lines)-1)
                or (kind == "links" and all(s.strip() in {"", "'use strict';", '"use strict";'}
                                            for s in lines[:i]))}
    return [line for i, line in enumerate(lines) if i not in omit]


@dataclass
class Snapshot:
    production: dict[str, list[str]]
    tests: dict[str, list[str]]
    labels: dict[str, tuple[str, ...]]


def safe(name):
    return (not re.search(r"[:\\\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", name)
            and all(part and not part.startswith(".") for part in name.split("/")))


def snapshot(path):
    if not path.is_file() or path.is_symlink() or path.resolve() != path:
        return None
    try:
        with ZipFile(path) as archive:
            text = {item.filename: archive.read(item).decode("utf-8-sig", errors="replace")
                    for item in archive.infolist() if safe(item.filename)
                    and not item.is_dir() and not stat.S_ISLNK(item.external_attr >> 16)}
        detail = inspect_tree(text)["details"]
    except (BadZipFile, OSError, ValueError, RuntimeError):
        return None
    prod = {k: text[k].splitlines() for k in detail["module_lines"]}
    tests = {k: text[k].splitlines() for k in detail["test_files"]}
    labels = {k: signals(text[k]) for k in prod if k.endswith(".py")}
    return Snapshot(prod, tests, labels)


def changes(before, after):
    """Compare normalized physical lines for files present at consecutive checkpoints."""
    groups = defaultdict(list)
    for name in sorted(before.keys() | after.keys()):
        if name not in before:
            groups["Added"].append(name)
        elif name not in after:
            groups["Removed"].append(name)
        elif before[name] != after[name]:
            same = effective(name, before[name]) == effective(name, after[name])
            groups["Note only" if same else "Edited"].append(name)
    return groups


def folders(title, files, labels):
    by_folder = defaultdict(list)
    for path in sorted(files):
        by_folder[path.rpartition("/")[0]].append(path)
    out = [f'<h4>{title} <span>· {len(files)}</span></h4>']
    for folder, names in sorted(by_folder.items()):
        directory = escape(folder) + "/" if folder else "Project root"
        out.append(f'<div class="directory">{directory}</div><ul>')
        for path in names:
            count = sum(bool(s.strip()) for s in files[path])
            out.append(f'<li><div class="fileline"><code>{escape(path)}</code><span>{count:,}</span></div>')
            if path in labels:
                badges = "".join(f"<span>{label}</span>" for label in labels[path])
                out.append('<div class="signals">' + (badges or "No matching signals") + '</div>')
            out.append('</li>')
        out.append('</ul>')
    return "".join(out)


def file_map(snapshot, arm):
    head = f'<article class="{arm}"><h3><em>{arm}</em>{ARMS[arm]}</h3>'
    if snapshot is None:
        return head + '<p>Archive unavailable.</p></article>'
    cues = [v for v in snapshot.labels.values() if "Parse unavailable" not in v]
    both = sum("HTTP" in v and "SQL" in v for v in cues)
    mixed = sum(len(TOPICS.keys() & set(v)) >= 2 for v in cues)
    summary = (f'Python files with both HTTP and SQL signals <b>{both} / {len(cues)}</b><br>'
               f'Python files with multiple rule topics <b>{mixed} / {len(cues)}</b>'
               if cues else 'No parsed Python production files.')
    return (head + f'<p>{summary}</p>'
            + folders("Production", snapshot.production, snapshot.labels)
            + folders("Tests", snapshot.tests, {}) + '</article>')


def change_map(before, after, arm):
    out = f'<article class="{arm}"><h3><em>{arm}</em>'
    if before is None or after is None:
        return out + 'Comparison unavailable</h3></article>'
    groups = changes(before.production, after.production)
    count = sum(len(paths) for key, paths in groups.items() if key != "Note only")
    out += f'{count} production file{"s" if count != 1 else ""} changed</h3>'
    for key in ("Added", "Edited", "Removed", "Note only"):
        if key in groups:
            paths = "".join(f'<code>{escape(path)}</code>' for path in groups[key])
            out += f'<div class="edits"><b>{key}</b><div>{paths}</div></div>'
    return out + '</article>'


def build(home: Path) -> str:
    """Render only paired trial archives. Never inspect working trees or execute project code."""
    home = home.absolute()
    states = {n: {arm: snapshot(home / f"phase-{n}-{arm}.zip") for arm in "AB"} for n in range(1, 5)}
    available = [n for n in states if any(states[n].values())]
    out = [f'<section id="layout"><style>{CSS}</style><div class="eyebrow">File organization</div>',
           '<h2>Where responsibilities appear</h2>']
    if not available:
        return "".join(out) + '<p>No readable phase archives yet.</p></section>'
    out.append("""<p>Paths are grouped by their immediate folder. Numbers count nonblank lines.
      The map uses the report’s Python, JavaScript, HTML and CSS scope. Test files appear separately.</p>
      <p><b>How to read the labels.</b> HTTP marks Python request handlers, route decorators,
      response methods or HTTP servers. SQL marks calls to execute, executemany or executescript.
      A topic marks arithmetic
      or an ordered comparison involving a related name or field, or occurring inside a related
      function or route branch. Dynamic dispatch and indirect database access can be missed.
      Matching names can be incidental. These signals suggest where to inspect the design.</p>""")
    for n in reversed(available):
        cards = "".join(file_map(states[n][a], a) for a in "AB")
        opened = " open" if n == available[-1] else ""
        out.append(f'<details{opened}><summary>Phase {n} · Folders and files</summary>'
                   f'<div class="pair">{cards}</div></details>')
    out.append("""<h3 class="sub">Production files that changed together</h3>
      <p>Each transition compares the two archived releases by relative path. A file move appears
      as a removal and an addition. Counts exclude line-ending differences and changes confined
      to Baliza notes with a matching checksum. A shared phase cannot establish that two
      edits belonged to the same task or that the files depend on each other.</p>""")
    for n in range(2, 5):
        cards = "".join(change_map(states[n-1][a], states[n][a], a) for a in "AB")
        out.append(f'<h4>Phase {n-1} → {n}</h4><div class="pair">{cards}</div>')
    return "".join(out) + '</section>'


CSS = """
#layout .pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
#layout article{padding:20px;background:white;border:1px solid var(--edge);border-radius:15px;min-width:0}
#layout h3{display:flex;align-items:center;gap:12px;font-size:19px}
#layout h4{font-size:16px;margin:22px 0 9px}
#layout h4 span,#layout .fileline span{color:var(--body);font-weight:400}
#layout p{margin:12px 0 18px}
#layout article p{font-size:14px}
#layout article b{color:var(--color)}
#layout details{margin:12px 0}
#layout summary{font-weight:650;cursor:pointer;padding:12px 16px;background:#e6edf6;border-radius:10px}
#layout details[open] summary{margin-bottom:12px}
#layout ul{list-style:none;margin:0 0 14px;padding:0}
#layout li{padding:8px 10px;border-bottom:1px solid var(--edge);break-inside:avoid}
#layout .directory,#layout code{font:14px/1.5 var(--mono);overflow-wrap:anywhere}
#layout .directory{padding:5px 10px;color:var(--color);background:var(--tint);font-weight:600}
#layout .fileline{display:flex;gap:10px;justify-content:space-between;font:14px/1.5 var(--mono)}
#layout .signals,#layout .edits div{display:flex;flex-wrap:wrap;gap:5px}
#layout .signals{margin-top:4px;font-size:13px;color:var(--body)}
#layout .signals span,#layout .edits code{padding:2px 7px;background:var(--tint);color:var(--color);border-radius:5px}
#layout .edits{display:grid;grid-template-columns:75px minmax(0,1fr);gap:4px;font-size:14px;margin-top:12px}
@media(max-width:740px){#layout .pair{grid-template-columns:minmax(0,1fr);gap:10px}
#layout article{padding:14px}#layout .edits{grid-template-columns:minmax(0,1fr)}}
"""
