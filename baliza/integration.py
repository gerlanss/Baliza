"""Explicit local integration. Planning does not write files or run commands."""
from base64 import b64decode, b64encode
import ast
from difflib import unified_diff
import json
from pathlib import PurePosixPath
import re
import subprocess
import sys

from .code_docs import _GENERATED, annotate
from .install import atomic, digest, encoded, parse, safe
from .limits import audit, describe
from .manifest import load
from .portable import MAX_BYTES, MAX_FILES, Project, _TEST, read
from . import preference, review
from .project_map import MAP, checked_map, generate
from .refactor import extract
from .rules import LIMIT, WARNING

RECEIPT = ".baliza/integration/last.json"
IGNORE = ".baliza/integration/.gitignore"
PRIVATE = b"/last.json\n/.gitignore\n"
MAX_RECORD = 16 * 1024 * 1024
MAX_FILE = 2 * 1024 * 1024


class IntegrationError(ValueError):
    def __init__(self, status, message, verification="not_run"):
        super().__init__(message)
        self.status = status
        self.verification = verification


def _choose(project, args, checks):
    """Few interventions per batch. The agent receives pending cases in the report."""
    from .refactor import candidates
    if args.undo or args.extract or args.annotate or not args.auto:
        return
    if any(check["kind"] == "tests" for check in checks) and not project.skipped:
        from .structure import tested_extractions
        focused = tested_extractions(project, review.audit(project))
        for move in candidates(project, audit(project), focused=focused):
            origin, _, target = move
            runtime = sys.executable if origin.endswith(".py") else "node"
            if not any(c["kind"] == "tests" and c["argv"][0] == runtime for c in checks):
                continue
            try:
                _sources(project, [], [*args.extract, move])
                _transform({origin: _read(project.root, origin), target: None}, [], [move])
            except (OSError, ValueError):
                continue
            args.extract.append(move)
    # Document only shared entry points. Avoid adding noise to every file.
    callers = {p: {r["path"] for r in uses if r["path"] != p}
               for p, uses in project.incoming.items()}
    owners = {r["path"] for item in review.audit(project) if item["rule"] == "regra_repetida_na_interface"
              for r in item["related"]}
    tests = {p for p in project.records if _TEST.search(p)}
    shared = [p for p, uses in callers.items() if len(uses) >= 3 and uses - tests]
    shared.sort(key=lambda p: (p not in owners, not bool(callers[p] & tests), -len(callers[p] - tests), p))
    touched = {name for src, _, dst in args.extract for name in (src, dst)}
    for p in shared[:30]:
        if len(args.annotate) == 3:
            break
        if p in touched or _TEST.search(p) or not p.endswith((".ts", ".js", ".mjs", ".py", ".go", ".rs")):
            continue
        # Ignore artefatos transpilados ao lado da fonte original.
        if p.endswith(".js") and p[:-3] + ".ts" in project.files:
            continue
        try:
            _sources(project, [p], [])
            data = _read(project.root, p)
            if _lines(data) >= WARNING - 1 and b"baliza:doc" not in data:
                continue
            annotate(p, data, responsibility=True)
        except (OSError, ValueError):
            continue
        args.annotate.append(p)


def _validate(root, checks):
    from .evidence import validate
    return validate(root, checks)


def _file(root, name):
    if (not isinstance(name, str) or re.search(r"[:\x00-\x1f]|[. ](?:/|$)", name)
            or re.search(r"(?i)(^|/)(con|prn|aux|nul|com\d|lpt\d)([./]|$)", name)):
        raise ValueError(f"invalid edit path: {name!r}")
    path = safe(root, name)
    if path.exists() and (path.stat().st_nlink != 1 or path.stat().st_size >
                          (MAX_RECORD if name == RECEIPT else MAX_FILE)):
        raise ValueError(f"linked file or file too large to edit: {name}")
    return path


def _read(root, name):
    p = _file(root, name)
    return p.read_bytes() if p.exists() else None


def _sources(project, selections, moves, *, undo=False):
    """Only indexed entries or explicit new sibling modules are eligible."""
    root = project.root
    names = set(selections)
    destinations = set()
    stems = set()
    for origin, symbol, target in moves:
        module = PurePosixPath(target).with_suffix("").as_posix().casefold()
        if origin in destinations or module in stems:
            raise ValueError("chained extractions or duplicate destinations")
        stems.add(module)
        names.update((origin, target))
        destinations.add(target)
    if len(names) > 100:
        raise ValueError("review at most 100 files per application")
    manifest = None
    if any(name.endswith(".py") for name in names) and safe(root, "architecture.json").exists():
        manifest = load(root)
    used = set()
    for name in sorted(names):
        p = _file(root, name)
        parts = PurePosixPath(name).parts
        if (any(part.startswith(".") or part.lower() in {"migrations", "vendor", "generated"}
                for part in parts) or name.casefold() in used
                or (manifest and name in manifest.exclude)):
            raise ValueError(f"excluded or ambiguous file: {name}")
        used.add(name.casefold())
        if name in destinations and not undo:
            if not p.parent.is_dir() or any(f.name.casefold() == p.stem.casefold()
                    or f.name.casefold().startswith(p.stem.casefold() + ".") for f in p.parent.iterdir()):
                raise ValueError(f"destination already exists or module names collide: {name}")
        elif name not in project.records:
            raise ValueError(f"source is not indexed: {name}")
    for origin, symbol, target in moves:
        if (PurePosixPath(origin).parent != PurePosixPath(target).parent
                or origin.endswith((".d.ts", ".min.js"))
                or _GENERATED.search(project.files[origin][:1024])):
            raise ValueError(f"extraction blocked for {origin}. Check the folder and whether the source is generated.")
        if origin.endswith(".py"):
            folder = PurePosixPath(origin).parent
            if folder.parts and f"{folder}/__init__.py" not in project.records:
                raise ValueError(f"Python extraction in a subfolder requires a package with __init__.py: {folder}")
            if manifest and not manifest.match(origin):
                raise ValueError(f"declare the Python module before extraction: {origin}")
    return sorted(names)


def _lines(data):
    return len(data.decode("utf-8-sig").splitlines()) if data else 0


def _transform(before, selections, moves, *, responsibility=True, language="pt"):
    # Also used to reproduce the operation before accepting an undo receipt.
    after = before.copy()
    for origin, symbol, target in moves:
        if after[target] is not None or not after[origin]:
            raise ValueError("expected an existing source and a new destination")
        after[origin], after[target] = extract(origin, after[origin], symbol, target)
    managed = [p for p, _, _ in moves if b"baliza:doc" in before[p]]
    for path in dict.fromkeys([*selections, *managed]):
        if not after[path]:
            raise ValueError(f"empty source: {path}")
        after[path] = annotate(path, after[path], responsibility=responsibility, language=language)
    for name, data in after.items():
        if not data or len(data) > MAX_FILE:
            raise ValueError(f"result cannot be analyzed: {name}")
        if _lines(data) > max(LIMIT, _lines(before[name])):
            raise ValueError(f"the operation would worsen the excess line count in {name}")
    return after


def _encode(data):
    return None if data is None else b64encode(data).decode("ascii")


def _decode(data):
    return None if data is None else b64decode(data, validate=True)


def _stamp(data):
    return None if data is None else digest(data)


def _receipt(raw):
    record = parse(raw)
    if (record.get("format") != "baliza/integrate/1" or not isinstance(record.get("before"), dict)
            or not isinstance(record.get("after"), dict) or not isinstance(record.get("annotate"), list)
            or not isinstance(record.get("extract"), list)
            or any(not isinstance(p, str) for p in record["annotate"])
            or any(not isinstance(m, list) or len(m) != 3 or not all(isinstance(x, str) for x in m)
                   for m in record["extract"])):
        raise ValueError("incompatible integration record")
    return record


def _plan(project, args, raw):
    root = project.root
    names = _sources(project, args.annotate, args.extract)
    before = {p: _read(root, p) for p in names}
    for p, data in before.items():
        if data is not None and data.decode("utf-8-sig") != project.files.get(p):
            raise ValueError(f"file changed during reading: {p}")
    language = getattr(args, "language", "pt")
    after = _transform(before, args.annotate, args.extract, language=language)
    if after:
        files = {**project.files, **{p: b.decode("utf-8-sig") for p, b in after.items()}}
        if (len(files) > MAX_FILES or
                sum(len(after[p]) if p in after else (root/p).stat().st_size for p in files) > MAX_BYTES):
            raise ValueError("partial index. Review scan --json and project size before editing sources.")
        final = Project(root, snapshot=(files, project.skipped), reuse=project)
        for origin, _, target in args.extract:
            if not origin.endswith(".py") and not any(i["path"] == target for i in final.by_file[origin]):
                raise ValueError(f"could not resolve the import of {target}")
    else:
        final = project
    overview = final.overview()
    pressure = audit(final)
    before[MAP] = _read(root, MAP)
    checked_map(before[MAP])
    after[MAP] = generate(final, overview, pressure, language=language)
    if before[MAP] is not None and b"\r\n" in before[MAP]:
        after[MAP] = after[MAP].replace(b"\n", b"\r\n")
    if before != after:
        if raw is not None:
            _receipt(raw)
        from .map_sync import remember_inputs
        entry = dict(format="baliza/integrate/1", documentation="1.0.0-en" if language == "en" else "0.9.0",
                     annotate=args.annotate, extract=args.extract,
                     before={k: _encode(v) for k, v in before.items()},
                     after={k: _stamp(v) for k, v in after.items()})
        remember_inputs(entry, final, language)
        after[RECEIPT] = encoded(entry)
        if len(after[RECEIPT]) > MAX_RECORD:
            raise ValueError("batch is too large for local rollback. Split the integration.")
    return before, after, overview, pressure


def _has_import(project, path, target):
    if not target.endswith(".py"):
        return any(r["path"] == target for r in project.by_file.get(path, ()))
    if not path.endswith(".py"):
        return False
    # Consider direct and relative Python imports without importing the project.
    try:
        tree = ast.parse(project.files[path])
    except (SyntaxError, RecursionError):
        return False
    module = PurePosixPath(target).stem
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.Import):
                names = [item.name for item in node.names]
            else:
                names = [node.module or ""] + [".".join(filter(None, (node.module, item.name)))
                                                for item in node.names]
            if any(name == module or name == target[:-3].replace("/", ".") for name in names):
                return True
    return False


def _undo(project, raw):
    if not raw:
        raise ValueError("no application is available to undo")
    row = _receipt(raw)
    names = _sources(project, row["annotate"], row["extract"], undo=True)
    if set(row["before"]) != {*names, MAP} or set(row["after"]) != {*names, MAP}:
        raise ValueError("unexpected paths in the record")
    current = {p: _read(project.root, p) for p in [*names, MAP]}
    comparable = dict(current)
    for path, data in current.items():
        if path in names and data and _stamp(data)!=row["after"][path] and b"baliza:links[" in data:
            # A navigation line may have appeared after the batch. The rest
            # must still match the receipt and reproduction byte for byte.
            from .link_note import update
            comparable[path] = data = update(path,data,{},remove=True)
        if data is None or _stamp(data) != row["after"][path]:
            raise ValueError(f"{path} changed after integration. Edit preserved.")
    for origin, _, target in row["extract"]:
        for path in project.records:
            if path != origin and _has_import(project, path, target):
                raise ValueError(f"{path} may depend on {target}. Review the import before undoing.")
    original = {p: _decode(row["before"][p]) for p in names}
    documentation = row.get("documentation")
    if documentation not in (None, "0.9.0", "1.0.0-en"):
        raise ValueError("unsupported documentation version")
    replay = _transform(original, row["annotate"], row["extract"],
                        responsibility=documentation in ("0.9.0", "1.0.0-en"),
                        language="en" if documentation == "1.0.0-en" else "pt")
    if any(replay[p] != comparable[p] for p in names):
        raise ValueError("could not reproduce the recorded edits")
    checked_map(current[MAP])
    original[MAP] = _decode(row["before"][MAP])
    checked_map(original[MAP])
    files = project.files.copy()
    for name in names:
        if original[name] is None:
            del files[name]
        else:
            files[name] = original[name].decode("utf-8-sig")
    final = Project(project.root, snapshot=(files, project.skipped), reuse=project, allow_empty=not names)
    original[RECEIPT] = None
    return current, original, final.overview(), audit(final)


def _guard(root, expected):
    for path, data in expected.items():
        if _read(root, path) != data:
            raise ValueError(f"{path} changed during the operation. Edit preserved.")


def _put(root, name, data):
    path = _file(root, name)
    if data is None:
        path.unlink()
    else:
        atomic(path, data)


def _commit(root, before, after, verify, *, validate=None):
    # Write the copy before editing. Discard it only after validating the rollback.
    changed = [k for k in after if before[k] != after[k]]
    files = [p for p in changed if p not in {IGNORE, RECEIPT}]
    creating = [p for p in (IGNORE, RECEIPT) if p in changed and after[p] is not None]
    deleting = [p for p in (RECEIPT, IGNORE) if p in changed and after[p] is None]
    written = []
    validation = "not_run"
    proof = None
    try:
        for name in creating + files:
            _guard(root, {name: before[name]})
            _put(root, name, after[name])
            written.append(name)
        if verify or validate:
            validation = "failed"
            proof = validate() if validate else _validate(root, verify)
            validation = "invalidated"
        _guard(root, {k: before[k] if k in deleting else v for k,v in after.items()})
        if proof and (RECEIPT in creating or validate and after.get(RECEIPT)):
            payload = encoded({**parse(after[RECEIPT]), "tests": proof})
            if len(payload) <= MAX_RECORD:
                _guard(root, {RECEIPT: after[RECEIPT]})
                _put(root, RECEIPT, payload)
                after[RECEIPT] = payload
        for name in deleting:
            _put(root, name, None)
            written.append(name)
    except (Exception, KeyboardInterrupt) as exc:
        # Even an unexpected validator exception requires rolling back the batch.
        conflicts = []
        for name in reversed(written):
            if conflicts and name in creating:
                continue
            try:
                _guard(root, {name: after[name]})
                _put(root, name, before[name])
            except (OSError, ValueError):
                conflicts.append(name)
        if conflicts:
            raise IntegrationError("conflict", "partial rollback. Check the preserved edits in " +
                                   ", ".join(conflicts), validation) from exc
        raise IntegrationError("rolled_back", f"operation interrupted. Batch rolled back. {exc}", validation) from exc
    return proof


def _apply(project, before, after, verify, *, undo, prepare=None, validate=None):
    """Revert only the batch written by Baliza. External commands may have other effects."""
    root = project.root
    lock = safe(root, ".baliza/integrate.lock")
    lock.parent.mkdir(exist_ok=True)
    try:
        lock.touch(exist_ok=False)
    except FileExistsError as exc:
        raise ValueError("integration is in progress or was interrupted. Check .baliza/integrate.lock") from exc
    try:
        if read(root) != (project.files, project.skipped):
            raise ValueError("the project changed during planning. Review the preview again.")
        _guard(root, before)
        if not undo and preference.state(root)["status"] != "yes":
            raise IntegrationError("preference_changed", "the integration choice changed during planning")
        if prepare:
            prepare()
        if validate:
            return _commit(root, before, after, verify, validate=validate)
        return _commit(root, before, after, verify)
    finally:
        lock.unlink(missing_ok=True)


def initialize(root, *, language="pt"):
    """The first acceptance creates only the reversible map without running project code."""
    from types import SimpleNamespace
    if preference.state(root)["status"] != "yes":
        raise ValueError("integration requires consent")
    project = Project(root, persist=False, allow_empty=True)
    raw, private = _read(root, RECEIPT), _read(root, IGNORE)
    existing = _read(root, MAP)
    checked_map(existing)
    summary = dict(files=len(project.records), skipped=len(project.skipped))
    if raw is not None and private == PRIVATE and existing is not None:
        from .map_sync import _validated_record
        _validated_record(root, raw, existing)
        return dict(summary, applied=False, integrated=True)
    if any(item is not None for item in (raw, private, existing)):
        raise ValueError("preference saved. Check the existing map and integration record")
    before, after, _, _ = _plan(project, SimpleNamespace(annotate=[], extract=[], language=language), None)
    if before[MAP] is not None:
        raise ValueError("the map was created during integration")
    before.update({RECEIPT: None, IGNORE: None})
    _apply(project, before, {IGNORE: PRIVATE, **after}, [], undo=False)
    return dict(summary, applied=True, integrated=True)


def _report(before, after, args, overview, pressure):
    edits = []
    for name, data in after.items():
        if data == before[name] or name in {IGNORE, RECEIPT}:
            continue
        old = before[name]
        action = "create" if old is None else "delete" if data is None else "update"
        edit = dict(path=name, action=action, lines_before=_lines(old), lines_after=_lines(data))
        if args.diff:
            edit["diff"] = "\n".join(unified_diff(
                (old or b"").decode("utf-8-sig").splitlines(),
                (data or b"").decode("utf-8-sig").splitlines(),
                f"a/{name}" if old is not None else "/dev/null",
                f"b/{name}" if data is not None else "/dev/null", lineterm=""))
        edits.append(edit)
    return dict(action="undo" if args.undo else "integrate", applied=False,
                files=overview["files"], skipped=overview["skipped"], limits=pressure,
                warning=WARNING, limit=LIMIT, changes=edits,
                local_files=[p for p in (IGNORE, RECEIPT) if before.get(p) != after.get(p)],
                verification="not_run")


def _render(report):
    verb = "Undo" if report["action"] == "undo" else "Integration"
    label = "applied" if report["applied"] else "preview"
    lines = [f"{verb} · {label} · {report['files']} sources · warning {WARNING} · limit {LIMIT}"]
    if report["skipped"]:
        lines.append(f"Partial analysis. {len(report['skipped'])} files skipped. Details in --json.")
    for item in report["limits"][:8]:
        lines.append(f"{item['path']} · {describe(item)}")
    if len(report["limits"]) > 8:
        lines.append(f"{len(report['limits'])-8} more files to review in --json.")
    for edit in report["changes"]:
        label = {"create":"Create", "delete":"Remove", "update":"Edit"}[edit["action"]]
        lines.append(f"{label} {edit['path']} · {edit['lines_before']} → {edit['lines_after']} lines")
        if edit.get("diff"):
            lines.append(edit["diff"])
    if report["local_files"]:
        lines.append("Local record · " + ", ".join(report["local_files"]))
    if not report["changes"]:
        lines.append("No changes.")
    elif not report["applied"]:
        lines.append("Review with --diff and use --apply to write.")
    if report.get("layout"):
        lines.append(report["layout"])
    if report["verification"] == "passed":
        lines.append("Validation command completed successfully.")
    return "\n".join(lines)


def _output(report, args):
    if args.format == "text":
        print(_render(report))
        return
    if args.format != "json":
        # Keep the default response to a few context lines, including in monorepos.
        report.pop("local_files")
        report["skipped"] = len(report["skipped"])
        if len(report["limits"]) > 3:
            report["total_limits"] = len(report["limits"])
            report["limits"] = report["limits"][:3]
        if (not report["changes"] and not report["skipped"]
                and not any(item["level"] == "error" for item in report["limits"])):
            warnings = report.get("total_limits", len(report["limits"]))
            report = {"status": "unchanged", "verification": report["verification"]}
            if warnings:
                report["warnings"] = warnings
    print(json.dumps(report, ensure_ascii=True, separators=(",", ":")))


def _run(args):
    from .validation import discover
    if args.undo and (args.extract or args.annotate):
        raise ValueError("use --undo separately from edit options")
    if args.verify is not None and (not args.verify or args.verify[0].startswith("-")):
        raise ValueError("provide an executable and arguments after --verify at the end of the command")
    root = args.root.resolve()
    if not args.undo:
        choice = preference.state(root)
        if choice["status"] != "yes":
            # The agent forwards the question to the user. Never read stdin in a hook.
            return preference.emit({**choice, "applied": False}, text=args.format == "text", blocked=args.apply)
    project = Project(root, persist=False, allow_empty=args.undo or not (
        args.auto or args.annotate or args.extract or args.verify))
    raw, private = _read(root, RECEIPT), _read(root, IGNORE)
    if private != (None if raw is None else PRIVATE):
        raise ValueError(f"local record is unprotected or modified. Check {IGNORE}")
    if getattr(args, "language", None) is None:
        if raw is not None:
            args.language = "en" if _receipt(raw).get("documentation") == "1.0.0-en" else "pt"
        else:
            answer = preference.state(root, include_answer=True).get("answer", "")
            args.language = preference.documentation_language(answer)
    checks = discover(project) if args.auto else []
    if args.verify:
        checks.append(dict(kind="custom", argv=args.verify, evidence="--verify"))
    implicit = not (args.extract or args.annotate or args.verify)
    _choose(project, args, checks)
    before, after, overview, pressure = _undo(project, raw) if args.undo else _plan(project, args, raw)
    if RECEIPT in after:
        before.update({RECEIPT: raw, IGNORE: private})
        after = {IGNORE: None if args.undo else PRIVATE, **after}
    report = _report(before, after, args, overview, pressure)
    report["checks"] = [dict(kind=c["kind"], evidence=c["evidence"]) for c in checks]
    if args.extract:
        report["extractions"] = args.extract
    report["status"] = "planned" if report["changes"] else "unchanged"
    # Bind the plan to code, output files, and selected checks.
    from .portable_cli import _fingerprint
    stamp = digest(encoded([_fingerprint(project.files), checks,
                            [[p, _stamp(before[p]), _stamp(data)] for p, data in after.items()]]))
    if args.expect is not None and stamp != args.expect:
        raise IntegrationError("stale_plan", "plan is stale. Recalculate integration before applying.")
    if args.apply and (report["changes"] or args.verify):
        _apply(project, before, after, checks, undo=args.undo)
        report.update(applied=True, status="applied", verification="passed" if checks else "not_run")
        if not args.undo and raw is None:
            from .placement import guidance
            report["layout"] = guidance(root)
    elif report["changes"]:
        report["plan_id"] = stamp
        if implicit:
            flags = ["--undo"] if args.undo else []
            if args.auto:
                flags.append("--auto")
            if not args.undo and getattr(args, "language", "pt") != "pt":
                flags.extend(["--language", args.language])
            report["next"] = ["integrate", *flags, "--apply", "--expect", stamp]
    if pressure and pressure[0]["level"] == "error" and "next" not in report and not args.undo:
        report["next"] = ["--portable", "impact", pressure[0]["path"], "--json"]
    _output(report, args)
    return 0


def run(args):
    try:
        return _run(args)
    except IntegrationError as error:
        print(json.dumps(dict(ok=False, status=error.status, error=str(error),
                              verification=error.verification)), file=sys.stderr)
        return 2
