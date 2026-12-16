"""Redirect human references in the snapshot without reformatting or executing sources."""
import ast
import io
import posixpath as posix
import re
import tokenize
from collections import defaultdict

from .frameworks import _JS
from .note_refs import _EXAMPLE, _EXT, _SECTION, _generated


_NAME = r"\w[\w.-]*(?:/\w[\w.-]*)*"
_PATH = re.compile(_NAME)
_REF = re.compile(
    r"(?<![^\s(`\[])(?:(?:\.\./)+|\./)?" + _NAME
    + r"\.(?:py|[cm]?[jt]s|[jt]sx)(?=(?::\d+(?::\d+)?)?[.,;:`)\]]*(?:\s|$))", re.I)
_URL = re.compile(r"(?:\w+:)?//\S+")
_PREFIX = re.compile(r"""(?i)[ur]?('''|\"\"\"|'|\")""")
_LITERAL = re.compile(r"""'(?:[^'\\\r\n]|\\(?:\r\n|[\s\S]))*'|"(?:[^"\\\r\n]|\\(?:\r\n|[\s\S]))*" """, re.X)
_REGEX = re.compile(r"/(?:[^/\\[\r\n]|\\.|\[(?:[^\]\\\r\n]|\\.)*\])+/[a-z]*")
_REGEX_START = {"", "=", "(", "[", "{", "!", ":", ",", "return", "=>", ";", "throw",
                "case", "else", "yield", "typeof", "await", "?", "&", "|", "+"}
_TOKEN = re.compile(r"""[\w$]+|=>|//[^\r\n\u2028\u2029]*|/\*[\s\S]*?(?:\*/|\Z)|\S""")
_TEMPLATE = re.compile(r"\\[\s\S]|`|\$\{")


def _python(text):
    """AST columns are UTF-8 bytes. Tokens use characters."""
    tree = ast.parse(text, filename="")
    docs = []
    for node in ast.walk(tree):
        if (isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and ast.get_docstring(node, clean=False)):
            doc = node.body[0].value
            docs.append(((doc.lineno, doc.col_offset), (doc.end_lineno, doc.end_col_offset)))
    docs.sort(reverse=True)
    starts = [0] + [m.end() for m in re.finditer("\n", text)]
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if token.type not in (tokenize.COMMENT, tokenize.STRING):
            continue
        line, col = token.start
        at = starts[line-1] + col
        if token.type == tokenize.COMMENT:
            yield at+1, at+len(token.string)
        elif token.type == tokenize.STRING and docs:
            loc = line, len(token.line[:col].encode())
            while docs and docs[-1][1] <= loc:
                docs.pop()
            if docs and docs[-1][0] <= loc and (prefix := _PREFIX.match(token.string)):
                yield at+prefix.end(), at+len(token.string)-len(prefix[1])


def _script(text):
    """Isolate comments outside quotes, regular expressions and nested templates."""
    pos, previous = 0, ""
    template, braces = False, []
    while pos < len(text):
        if template:
            match = _TEMPLATE.search(text, pos)
            if not match:
                raise ValueError("Unclosed template.")
            pos = match.end()
            if match[0] == "`":
                template, previous = False, "literal"
            elif match[0] == "${":
                braces.append(0)
                template, previous = False, "{"
            continue
        match = _TOKEN.search(text, pos)
        if not match:
            break
        value, pos = match[0], match.end()
        if value.startswith("//"):
            yield match.start()+2, pos
            continue
        if value.startswith("/*"):
            if pos-match.start() < 4 or not value.endswith("*/"):
                raise ValueError("Unclosed comment.")
            yield match.start()+2, pos-2
            continue
        if value in ("'", '"'):
            literal = _LITERAL.match(text, match.start())
            if not literal:
                raise ValueError("Unclosed literal.")
            pos = literal.end()
        elif value == "`":
            template = True
        elif value == "/":
            pattern = _REGEX.match(text, match.start())
            if pattern and (previous in _REGEX_START or "\\" in pattern[0] or "[" in pattern[0]):
                pos = pattern.end()
            elif previous in _REGEX_START:
                raise ValueError("Ambiguous regular expression.")
        elif braces and value == "{":
            braces[-1] += 1
        elif braces and value == "}":
            if braces[-1]:
                braces[-1] -= 1
            else:
                braces.pop()
                template = True
        previous = value
    if template or braces:
        raise ValueError("Incomplete template.")


def _mentions(text, spans):
    fenced = example = False
    last = 0
    for start, stop in spans:
        if text.count("\n", last, start) > 1:
            fenced = example = False
        last = stop
        pos = start
        for line in text[start:stop].splitlines(keepends=True):
            at, pos = pos, pos + len(line)
            if "baliza:links" in line or "baliza:doc" in line:
                continue
            if "~~~" in line or "```" in line:
                fenced = not fenced
                continue
            if not line.strip(" \t\r\n*"):
                example = False
            elif _SECTION.search(line):
                example = True
            part = _URL.sub(lambda m: " " * len(m[0]), line)
            if not fenced and not example and not _EXAMPLE.search(part):
                for match in _REF.finditer(part):
                    yield at + match.start(), match[0]


def _index(names):
    by_name = defaultdict(set)
    for path in names:
        by_name[path.casefold()].add(path)
    return by_name


def _targets(index, owner, ref):
    sibling = posix.normpath(posix.join(posix.dirname(owner), ref))
    names = {sibling} if ref.startswith(("./", "../")) else {sibling, ref}
    return names, {p for name in names for p in index.get(name.casefold(), ())}


def _redirect(owner, ref, moves, before, after):
    names, hits = _targets(before, owner, ref)
    if not hits or owner not in moves and moves.keys().isdisjoint(hits):
        return ref
    if len(hits) != 1 or not hits <= names:
        raise ValueError(f"Ambiguous local reference in {owner}.")
    old = hits.pop()
    target, current = moves.get(old, old), moves.get(owner, owner)
    if ref == old:
        result = target
    else:
        result = posix.relpath("/" + target, "/" + posix.dirname(current))
        if ref.startswith(("./", "../")) and not result.startswith("../"):
            result = "./" + result
    if _targets(after, current, result)[1] != {target}:
        raise ValueError(f"Ambiguous reference after the move in {owner}.")
    return result


def rewrite(project, moves: dict[str, str], edits: dict[str, str]) -> dict[str, str]:
    """Keep the old keys and received import changes."""
    output = dict(edits)
    if not moves:
        return output
    if project.skipped:
        raise ValueError("Incomplete index for updating local references.")
    if len({target.casefold() for target in moves.values()}) != len(moves):
        raise ValueError("Conflicting move destinations.")
    before = _index(project.files)
    after = _index(moves.get(p, p) for p in project.files)
    names = {posix.basename(path).casefold() for path in moves}
    for old, new in moves.items():
        if (old not in project.files or not _PATH.fullmatch(old) or not _PATH.fullmatch(new)
                or len(after[new.casefold()]) != 1 or new in project.files and new != old):
            raise ValueError("Invalid or ambiguous move path.")
    for owner in sorted(project.records):
        ext = posix.splitext(owner)[1].lower()
        if ext not in _JS | {".py"}:
            continue
        source = output.get(owner, project.files[owner])
        raw = source.removeprefix("\ufeff")
        # Normalize only in the position map, without changing fragment lengths.
        text = re.sub(r"\r(?!\n)", "\n", raw)
        if not _EXT.search(text) or ext in _JS and "//" not in text and "/*" not in text:
            continue
        if owner not in moves and len(names) <= 16:
            folded = text.casefold()
            if not any(name in folded for name in names):
                continue
        jsx = re.search(r"<(?:[A-Za-z][\w.-]*\b[^>]*|)>", text) if ext in {".tsx", ".jsx"} else None
        spans = _python(text) if ext == ".py" else _script(text)
        parts, last = [], 0
        try:
            for at, ref in _mentions(text, spans):
                replacement = _redirect(owner, ref, moves, before, after)
                if replacement != ref:
                    if jsx and at > jsx.start():
                        raise ValueError(f"Reference in an uncertain JSX region in {owner}.")
                    if _generated(source):
                        raise ValueError(f"Reference in generated source in {owner}.")
                    parts.extend((raw[last:at], replacement))
                    last = at + len(ref)
        except (SyntaxError, tokenize.TokenError, RecursionError, OverflowError) as exc:
            raise ValueError(f"Uncertain comment or docstring in {owner}.") from exc
        if parts:
            output[owner] = source[:len(source)-len(raw)] + "".join(parts) + raw[last:]
    return output
