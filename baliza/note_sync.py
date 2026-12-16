"""Maintain managed references without replacing agent-written rationales."""
from pathlib import PurePosixPath

from . import integration as tx, link_note, map_sync, preference
from .code_docs import _GENERATED, annotate
from .git_scope import scope
from .maintenance import _usable
from .portable import Project, _TEST
from .project_map import MAP
from .rules import WARNING
from .source_links import graph

_LINK = "baliza:links["
_DOC = "baliza:doc["
_EXT = (".py",".js",".jsx",".ts",".tsx",".mjs",".cjs",".mts",".cts")


def _eligible(path, text):
    return (_usable(path) and path.lower().endswith(_EXT) and not _TEST.search(path)
            and not path.lower().endswith((".d.ts",".d.cts",".d.mts",".min.js"))
            and not _GENERATED.search(text[:1024]) and len(text) < 256 * 1024
            and not any(p.startswith(".") or p.lower() in {"migrations","vendor","generated"}
                        for p in PurePosixPath(path).parts))


def _stamp(root, *, remove):
    """Require an intact preference and receipt before editing any source."""
    if not remove and preference.state(root)["status"] != "yes":
        return "disabled", {}
    if tx._file(root, ".baliza/integrate.lock").exists():
        return "busy", {}
    raw = tx._read(root, tx.RECEIPT)
    if not raw:
        return "unmanaged", {}
    current = tx._read(root, MAP)
    private = tx._read(root, tx.IGNORE)
    if current is None or private != tx.PRIVATE:
        return "conflict", {}
    map_sync._validated_record(root, raw, current)
    return "ready", {tx.RECEIPT:raw, MAP:current, tx.IGNORE:private,
                     "architecture.json":tx._read(root,"architecture.json")}


def _transform(path, data, links, *, remove, language="pt"):
    # Legacy footers have their own checksum. Never adopt a manually edited summary.
    if not remove and b"baliza:doc[" in data:
        data = annotate(path, data, responsibility=True, language=language)
    return link_note.update(path, data, links, remove=remove)


def sync(project, selected, *, apply=False, remove=False, single=None):
    """Include all existing comments, including the other side of a changed import."""
    root = project.root
    if project.skipped:
        return dict(status="partial")
    state, before = _stamp(root, remove=remove)
    if state!="ready":
        return dict(status=state)
    record = tx._receipt(before[tx.RECEIPT])
    language = "en" if record.get("documentation") == "1.0.0-en" else "pt"
    links = graph(project)
    changed, conflicts = [], []
    after = dict(before)
    for path in sorted(project.records):
        text = project.files[path]
        managed = bool(link_note._MARK.search(text)) or not remove and _DOC in text
        if single is not None and single!=path:
            continue
        if not managed:
            if remove or path not in selected or not _eligible(path,text):
                continue
            if not any(links[path].values()) or path.endswith(".js") and path[:-3]+".ts" in project.files:
                continue
            if len(text.splitlines()) >= WARNING-1:
                continue
        try:
            if not _eligible(path,text):
                raise ValueError("incompatible source")
            data = tx._read(root,path)
            if data is None or data.decode("utf-8-sig")!=text:
                raise ValueError("the source changed")
            new = _transform(path,data,links[path],remove=remove,language=language)
            if data==new:
                continue
            if len(new) > tx.MAX_FILE:
                raise ValueError("file too large")
            changed.append(path)
            before[path], after[path] = data, new
        except (ValueError, SyntaxError, RecursionError, OSError):
            if managed or single:
                conflicts.append(path)
    for i in range(0,len(changed),100):
        tx._sources(project,changed[i:i+100],[])
    status = "current"
    if changed:
        if apply:
            tx._apply(project,before,after,[],undo=remove)
            status="updated"
        else:
            status="stale"
    result = dict(status=status, count=len(changed), files=changed[:8])
    if conflicts:
        result.update(status="conflict", conflicts=conflicts[:5])
    return result


def automatic(root, base=None):
    """Called before the test or check. An edit invalidates prior evidence."""
    root = root.resolve()
    if not (root/tx.RECEIPT).is_file():
        return {}
    try:
        if preference.state(root)["status"]!="yes":
            return {}
        selected = set()
        if (root/".git").exists():
            selected,_ = scope(root,base or "HEAD",False)
        project = Project(root,persist=True)
        return sync(project,selected,apply=True)
    except (ValueError,OSError,KeyError,TypeError,RecursionError):
        return dict(status="conflict")
