"""Local decisions that may merit explanation in JavaScript or TypeScript code."""
from bisect import bisect_left
from pathlib import PurePosixPath
import re

from .frameworks import _TRIVIA
from .languages import LANGUAGES, _arrow, _body, _generic_end, _initializer, _pairs, _tokens
from .organization import _GENERATED, _MAX_CHARS, _SKIP, _name


_WHY = re.compile(
    r"\b(?:para|porque|evit\w*|imped\w*|garant\w*|obsolet\w*|antig\w*|últim\w*|"
    r"fora de ordem|falh\w*|otimista\w*|revert\w*|restaur\w*|because|avoid\w*|prevent\w*|"
    r"stale|race|latest|older|newer|out of order|fail\w*|optimistic|rollback|revert\w*|restore\w*)\b",
    re.I)


def _explanations(text):
    """Only the comment position matters, including in a JSDoc header."""
    last, line = 0, 1
    for match in _TRIVIA.finditer(text):
        note = match[0]
        if not note.startswith(("//", "/*")) or re.search(
                r"baliza:doc|eslint-|@ts-|\b(?:TODO|FIXME|pragma)\b", note, re.I):
            continue
        if len(re.findall(r"[^\W\d_]{2,}", note)) >= (3 if _WHY.search(note) else 5):
            line += text.count("\n", last, match.end())
            last = match.end()
            yield line


def _scope(words, pairs, i):
    if words[i-1] in {"const", "let", "var"}:
        start = _initializer(words, pairs, i)
        body = _arrow(words, pairs, start) if start else None
    else:
        left = _generic_end(words, i+1)
        if words[left] != "(" or left not in pairs:
            return
        body = _body(words, pairs, pairs[left]+1, declaration=words[i-1] == "function")
    if body:
        body += int(words[body] == "=>")
        if words[body] == "{" and body in pairs:
            return body


def _direct(words, pairs, block):
    """Do not combine statements from callbacks, other branches, or nested functions."""
    i = block + 1
    while i < pairs[block]:
        if words[i] == "=>" and words[i+1] != "{":
    # Without an unambiguous boundary, do not attribute an arrow expression to the outer function.
            while i < pairs[block] and words[i] != ";":
                i += 1
        else:
            yield i
        i = pairs[i]+1 if words[i] in ("(", "[", "{") else i+1


def _steps(words, pairs, block):
    for i in _direct(words, pairs, block):
        yield i
        if words[i:i+2] == ["try", "{"]:
            yield from _direct(words, pairs, i+1)


def _ref(words, i):
    """Identifier or simple reference such as controller.current."""
    if words[i+1] == "." and _name(words[i+2]) and words[i+2] not in {"abort", "signal"}:
        return words[i]+"."+words[i+2], i+3
    return words[i], i+1


def _signal(words, pairs, call):
    """Require the signal to appear in the fetch call's own options."""
    comma = next((i for i in _direct(words, pairs, call) if words[i] == ","), None)
    if comma and words[comma+1] == "{":
        for i in _direct(words, pairs, comma+1):
            if words[i:i+2] == ["signal", ":"]:
                ref, end = _ref(words, i+2)
                if words[end:end+2] == [".", "signal"] and words[end+2] in {",", "}"}:
                    return ref


def _race(words, pairs, steps):
    """A counter before await or replacement of the controller providing the fetch signal."""
    aborted, active, created = {}, {}, set()
    tickets, waited = {}, False
    for i in steps:
        if not _name(words[i]) or words[i-1] in {".", "?."}:
            continue
        word = words[i]
        if word == "const" and words[i+2:i+5] == ["=", "+", "+"]:
            counter, _ = _ref(words, i+5)
            tickets[words[i+1]] = counter
            waited = False
        if word == "await":
            waited = True
        if word == "if" and waited and tickets and words[i+1] == "(":
            end = pairs[i+1]
            left, j = _ref(words, i+2)
            right, stop = _ref(words, j+3)
            branch = end+1+int(words[end+1] == "{")
            if (words[j:j+3] == ["!", "=", "="] and stop == end and words[branch] == "return"
                    and (tickets.get(left) == right or tickets.get(right) == left)):
                return i
        ref, j = _ref(words, i)
        if words[j] in {".", "?."} and words[j+1:j+4] == ["abort", "(", ")"]:
            aborted[ref] = i
        if words[j] == "=" and words[j+1] != "=":
            active.pop(ref, None)
            created.discard(ref)
            if words[j+1:j+5] == ["new", "AbortController", "(", ")"]:
                created.add(ref)
            controller = ref if ref in created else words[j+1]
            if ref in aborted and controller in created:
                active[controller] = aborted[ref]
        if word == "fetch" and active and words[i+1] == "(":
            signal = _signal(words, pairs, i+1)
            if signal in active:
                return active[signal]


def _rollback(words, pairs, steps):
    """State copy, change before await, and restoration by the same setter."""
    snapshots, changed = {}, {}
    waited = -1
    for i in steps:
        word = words[i]
        if (word == "const" and words[i+2] == "=" and _name(words[i+3])
                and words[i+4] not in {".", "?.", "(", "["}):
            state = words[i+3]
            snapshots[words[i+1]] = ("set"+state[0].upper()+state[1:], i)
        elif word.startswith("set") and words[i+1] == "(" and words[i-1] not in {".", "?."}:
            changed[word] = i
        elif word == "await":
            waited = i
        elif word == "catch" and words[i-1] == "}":
            start = pairs[i-1]
            if words[start-1] != "try" or waited <= start:
                continue
            block = pairs[i+1]+1 if words[i+1] == "(" else i+1
            if words[block] != "{":
                continue
            shadowed = set(words[i+1:block])
            for j in _direct(words, pairs, block):
                if words[j] in {"let", "const", "var"}:
                    shadowed.add(words[j+1])
                setter, saved = snapshots.get(words[j+2], (None, -1))
                first = changed.get(setter, -1)
                if (words[j] == setter and words[j-1] not in {".", "?."} and words[j+1] == "("
                        and words[j+3] == ")" and words[j+2] not in shadowed
                        and saved < first < waited and words[first+2] not in {")", words[j+2]}):
                    return j


def facts(path, text, record):
    """Return only the category, decision line, and function name."""
    path = str(path).replace("\\", "/").lower()
    lang = LANGUAGES.get(PurePosixPath(path).suffix)
    if (lang not in {"JavaScript", "TypeScript"} or len(text) > _MAX_CHARS
            or _SKIP.search(path) or path.endswith((".d.ts", ".d.cts", ".d.mts"))
            or re.search(r"(?:^|[/_.-])(?:gen|min|specs|dist|build)(?:[/_.-]|$)", path)
            or _GENERATED.search(text[:1024]) or "sourceMappingURL=" in text
            or re.search(r"auto[- ]?generated|generated (?:file|by)", text[:1024], re.I)
            or not ("AbortController" in text or "await" in text and ("catch" in text or "++" in text))):
        return []
    functions = {(s["line"], s["name"]): s["end"] for s in record.get("symbols", ())
                 if s["kind"] in {"function", "method"} and _name(s["name"])}
    if not functions:
        return []
    tokens = list(_tokens(text, lang, 1))
    if len(tokens) > 40000:
        return []
    words = [w for w, _ in tokens] + [""]*10
    pairs = _pairs(words)
    if any(w in {"(", "[", "{", ")", "]", "}"} and i not in pairs for i, w in enumerate(words)):
        return []
    notes = list(_explanations(text))
    results, budget = [], 100000
    for i, (name, line) in enumerate(tokens):
        end = functions.get((line, name))
        if not end or not (body := _scope(words, pairs, i)) or tokens[pairs[body]][1] != end:
            continue
        pos = bisect_left(notes, line-1)
        if pos < len(notes) and notes[pos] <= end:
            continue
        budget -= pairs[body]-body
        if budget < 0 or len(results) >= 96:
            break
        steps = list(_steps(words, pairs, body))
        for kind, detect in (("race", _race), ("rollback", _rollback)):
            if (where := detect(words, pairs, steps)) is not None:
                results.append(dict(kind=kind, line=tokens[where][1], name=name))
    return results
