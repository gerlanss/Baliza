"""Update only an integrated map without losing the previous batch rollback."""
from hashlib import sha256
from pathlib import PurePosixPath
import re
from time import monotonic

from . import __version__, integration as tx, limits, preference
from .install import encoded
from .project_map import MAP, checked_map, generate


def input_stamp(files, language):
    """Fingerprint only included inputs, independent of clock and iteration order."""
    digest = sha256(f"{__version__}\0{language}\0".encode())
    for path in sorted(files):
        # Neither a canonical path nor an input accepted by portable.read contains NUL.
        digest.update(path.encode("utf-8", "surrogatepass"))
        digest.update(b"\0")
        digest.update(files[path].encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def remember_inputs(record, project, language):
    """Old project-local runtimes reject extra receipt keys. Keep them usable."""
    record.pop("map_inputs", None)
    if project.skipped:
        return
    try:
        installed = tx._read(project.root, ".baliza/install.json")
        if installed is not None and tx.parse(installed).get("version") != __version__:
            return
    except (OSError, ValueError, RecursionError):
        return
    record["map_inputs"] = input_stamp(project.files, language)


def _validated_record(root, raw, current):
    record = tx._receipt(raw)
    before, after = record["before"], record["after"]
    selections, moves = record["annotate"], record["extract"]
    if (record.keys() - {"format", "before", "after", "annotate", "extract", "documentation", "tests", "map_inputs"}
            or "map_inputs" in record and not re.fullmatch("[0-9a-f]{64}", record["map_inputs"])
            or record.get("documentation", "0.9.0") not in ("0.9.0", "1.0.0-en") or len(moves) > 100):
        raise ValueError("incompatible integration record")
    names = set(selections)
    for origin, _, target in moves:
        names.update((origin, target))
    if (len(names) > 100 or MAP in names or set(before) != {*names, MAP}
            or before.keys() != after.keys() or after[MAP] != tx._stamp(current)):
        raise ValueError("map or receipt does not match")
    checked_map(current)
    checked_map(tx._decode(before[MAP]))

    # Sources may have changed or moved. Validate historical hashes
    # against the batch itself, without treating later edits as part of it.
    originals = {}
    for path in names:
        tx._file(root, path)
        if any(p.startswith(".") for p in PurePosixPath(path).parts):
            raise ValueError("internal path in the receipt")
        data = tx._decode(before[path])
        if data is not None and len(data) > tx.MAX_FILE:
            raise ValueError("source copy exceeds the limit")
        originals[path] = data
    documentation = record.get("documentation")
    replay = tx._transform(originals, selections, moves,
                           responsibility=documentation in ("0.9.0", "1.0.0-en"),
                           language="en" if documentation == "1.0.0-en" else "pt")
    if any(after[p] != tx._stamp(replay[p]) for p in names):
        raise ValueError("could not reproduce the batch")
    return record


def sync(project, *, apply: bool):
    """Without source changes, command execution, or taking over another map."""
    return _sync(project.root, project, apply)


def automatic(root, *, budget=25):
    """Refresh a managed map once at completion, independently of project test execution."""
    return _sync(root, None, True, deadline=monotonic() + budget)["status"]


def _sync(root, project, apply, *, deadline=None):
    automatic = project is None
    cache = None
    def result(status):
        response = {"status": status}
        if cache is not None:
            response["cache_cleanup"] = cache
        return response
    try:
        if preference.state(root)["status"] != "yes":
            return result("disabled")
        if tx._file(root, ".baliza/integrate.lock").exists():
            return result("busy")
        if automatic:
            from .manifest import Manifest
            from .portable import Project, read
            # Ambient hooks must not activate on preference alone.
            if not tx._file(root, tx.RECEIPT).is_file() or tx._read(root, tx.IGNORE) != tx.PRIVATE:
                return result("unmanaged")
        if apply:
            from .index import purge_ignored
            cache = purge_ignored(Manifest(root, {}, {}, {}, "") if automatic else project.man)
            if cache == "unavailable":
                return result("cache_unavailable")
        raw = tx._read(root, tx.RECEIPT)
        if raw is None:
            return result("unmanaged")
        current = tx._read(root, MAP)
        if current is None:
            return result("unmanaged")
        if tx._read(root, tx.IGNORE) != tx.PRIVATE:
            return result("conflict")
        record = _validated_record(root, raw, current)
        language = "en" if record.get("documentation") == "1.0.0-en" else "pt"
        if automatic:
            files, skipped = read(root)
            if skipped:
                return result("partial")
            if record.get("map_inputs") == input_stamp(files, language):
                return result("current")
            if monotonic() >= deadline:
                return result("deferred")
            if preference.state(root)["status"] != "yes":
                return result("disabled")
            # Reuse per-file facts only when an index already exists. A project
            # without an index can still refresh without creating one.
            project = (Project(root, persist=True, allow_empty=True) if cache == "clean"
                       else Project(root, snapshot=(files, skipped), allow_empty=True))
        if project.skipped:
            return result("partial")
        # When present, the manifest can influence the map without being part of the
        # source index. The transaction revalidates that input too.
        manifest = tx._read(root, "architecture.json")
        if language == "pt":
            updated = generate(project, project.overview(), limits.audit(project))
        else:
            updated = generate(project, project.overview(), limits.audit(project), language=language)
        if b"\r\n" in current:
            updated = updated.replace(b"\n", b"\r\n")
        changed = updated != current
        if not changed and not automatic:
            return result("current")
        if not apply:
            return result("stale")
        checked_map(updated)
        record["after"][MAP] = tx._stamp(updated)
        remember_inputs(record, project, language)
        if not changed and "map_inputs" not in record:
            return result("current")
        new_raw = encoded(record)
        if len(new_raw) > tx.MAX_RECORD or len(updated) > tx.MAX_FILE:
            return result("partial")
        old = {MAP: current, tx.RECEIPT: raw, tx.IGNORE: tx.PRIVATE, "architecture.json": manifest}
        new = {**old, MAP: updated, tx.RECEIPT: new_raw}
        # Never begin a transaction near the caller's timeout. The next
        # completion will retry from the current sources.
        if automatic and monotonic() >= deadline:
            return result("deferred")
        # Use the same lock, re-read sources and preference, write each file atomically,
        # and restore the receipt if writing the map fails.
        tx._apply(project, old, new, [], undo=False)
        return result("updated" if changed else "current")
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        # A local maintenance failure never turns a valid check into a block.
        return result("conflict")
