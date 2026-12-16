"""Small, explicit architecture records. Never extract or store a conversation."""
from hashlib import sha256
import json
import re

from . import preference
from .ignore import ignore_paths
from .integration import RECEIPT, _file, _read, _receipt
from .manifest import confined
from .portable import Project

DIRECTORY = "docs/decisions"
_NAME = re.compile(r"baliza-([0-9a-f]{16})\.md")
_MAX_RECORDS = 256
_MAX_BYTES = 16384
_MARKER = "<!-- baliza:decision "


def _field(value, limit):
    if (not isinstance(value, str) or not 1 <= len(value.strip()) <= limit
            or any(not char.isprintable() for char in value) or "<" in value or ">" in value):
        raise ValueError(f"use a single plain-text line of up to {limit} characters")
    return value.strip()


def _document(title, why, sources, supersedes):
    metadata = json.dumps(dict(sources=sources, supersedes=supersedes), sort_keys=True,
                          ensure_ascii=True, separators=(",", ":"))
    bullets = "".join(f"- `{path}`\n" for path in sorted(sources))
    previous = f"\n↳ `{supersedes}`\n" if supersedes else ""
    return f"# {title}\n\n{why}\n\n{bullets}{previous}\n{_MARKER}{metadata} -->\n"


def _hash(text):
    return sha256(text.encode("utf-8")).hexdigest()


def _parse(project, path, ident, retired):
    target = _file(project.root, path)
    if target.stat().st_size > _MAX_BYTES:
        raise ValueError("oversized record")
    text = target.read_text(encoding="utf-8")
    lines = text.splitlines()
    if len(lines) < 7 or _hash(text)[:16] != ident:
        raise ValueError("edited record")
    meta = json.loads(lines[-1].removeprefix(_MARKER).removesuffix(" -->"))
    title, why = _field(lines[0][2:], 140), _field(lines[2], 480)
    sources, previous = meta["sources"], meta["supersedes"]
    if (not isinstance(sources, dict) or not 1 <= len(sources) <= 12
            or (previous is not None and not re.fullmatch(r"[a-f0-9]{16}", previous))
            or text != _document(title, why, sources, previous)):
        raise ValueError("invalid record")
    # A successor whose source disappeared still retired the earlier choice.
    retired.add(previous)
    # Never resurface a rationale for a now-excluded source, even by title.
    if not sources.keys() <= project.records.keys():
        return None
    changed = [p for p, digest in sources.items() if _hash(project.files[p]) != digest]
    return dict(id=ident, path=path, line=1, title=title, why=why, files=sorted(sources),
                changed=changed, status="review" if changed else "recorded", supersedes=previous)


def records(project):
    """Read only recognized records. Preserve malformed or manually edited files."""
    try:
        folder = confined(project.root, DIRECTORY)
    except (OSError, ValueError):
        return [], True
    if not folder.is_dir():
        return [], False
    names = sorted(p.name for p in folder.iterdir() if _NAME.fullmatch(p.name))
    paths = [DIRECTORY + "/" + name for name in names[:_MAX_RECORDS]]
    ignored = ignore_paths(project.root, paths)
    result, retired, partial = [], set(), len(names) > _MAX_RECORDS
    for path in paths:
        if path in ignored:
            continue
        try:
            record = _parse(project, path, _NAME.fullmatch(path.split("/")[-1])[1], retired)
            if record:
                result.append(record)
            else:
                partial = True
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            partial = True
    excluded = ignore_paths(project.root, (name for row in result for name in row["files"]))
    if excluded:
        result = [row for row in result if excluded.isdisjoint(row["files"])]
        partial = True
    for row in result:
        if row["id"] in retired:
            row["status"] = "superseded"
    return result, partial


def relevant(project, paths):
    items, _ = records(project)
    return [r for r in items if r["status"] != "superseded" and paths.intersection(r["files"])]


def record(project, title, why, files, *, supersedes=None, apply=False):
    title, why = _field(title, 140), _field(why, 480)
    if not 1 <= len(files) <= 12 or project.skipped:
        raise ValueError("link one to twelve sources in a complete index")
    sources = {}
    for path in sorted(set(files)):
        if (path not in project.records or not path.isprintable() or any(c in path for c in '`<>')
                or len(path) > 240):
            raise ValueError("link an indexed, Markdown-safe source path")
        sources[path] = _hash(project.files[path])
    existing, _ = records(project)
    if supersedes and not any(row["id"] == supersedes for row in existing):
        raise ValueError("unknown previous decision")
    text = _document(title, why, sources, supersedes)
    ident = _hash(text)[:16]
    path = f"{DIRECTORY}/baliza-{ident}.md"
    if len(text.encode()) > _MAX_BYTES or ignore_paths(project.root, [path, *sources]):
        raise ValueError("decision or source is excluded or too large")
    result = dict(status="planned", id=ident, path=path, title=title, why=why,
                  files=list(sources), supersedes=supersedes)
    if any(row["id"] == ident for row in existing):
        return dict(result, status="current")
    if supersedes and any(row["id"] == supersedes and row["status"] == "superseded" for row in existing):
        raise ValueError("decision has already been superseded")
    target = _file(project.root, path)
    if target.exists() or (target.parent.is_dir() and
                           sum(bool(_NAME.fullmatch(p.name)) for p in target.parent.iterdir()) >= _MAX_RECORDS):
        raise ValueError("review incomplete, edited or conflicting decision records before adding another")
    if not apply:
        return result
    receipt = _read(project.root, RECEIPT)
    if preference.state(project.root)["status"] != "yes" or not receipt:
        raise ValueError("recording requires an accepted, applied integration")
    _receipt(receipt)
    for name, digest in sources.items():
        if _hash(_file(project.root, name).read_bytes().decode("utf-8-sig")) != digest:
            raise ValueError("source changed during planning")
    target.parent.mkdir(parents=True, exist_ok=True)
    with _file(project.root, path).open("xb") as stream:
        stream.write(text.encode())
    return dict(result, status="recorded")


def report(args):
    project = Project(args.root, persist=False)
    if args.title or args.why or args.apply or args.supersedes:
        data = record(project, args.title, args.why, args.file,
                      supersedes=args.supersedes, apply=args.apply)
        rows = [data]
    else:
        if not 1 <= args.limit <= 20 or not set(args.file) <= project.records.keys():
            raise ValueError("use indexed source paths and a limit between 1 and 20")
        items, partial = records(project)
        selected = [r for r in items if (args.history or r["status"] != "superseded")
                    and (not args.file or set(args.file).intersection(r["files"]))]
        rows = selected[:args.limit]
        data = dict(decisions=rows, total=len(selected), partial=partial)
    if args.format == "text":
        for row in rows:
            print(f"{row['path']} · {row['status']} · {row['title']}\n  {row['why']}")
        if data.get("partial"):
            print("Some records were unavailable or edited.")
    else:
        print(json.dumps(data, ensure_ascii=True, separators=(",", ":")))
    return 0
