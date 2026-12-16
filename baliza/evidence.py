"""Portable evidence of processes run locally by Baliza.

Does not import logs, command history or agent assertions. The checksum
detects corruption of the local receipt. It does not authenticate the project environment."""
from contextlib import nullcontext
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import TemporaryFile
from time import monotonic, sleep, time_ns

from . import __version__, validation
from .ignore import ignore_paths
from .manifest import confined
from .portable import read
from .test_gate import read_small, write_local_json


EVIDENCE = ".baliza/portable-command.json"
_SUMMARY_BYTES = 512 * 1024
_MAX_COVERAGE = 4 * 1024 * 1024
_FIELDS = ("status", "reason", "exit_code", "command_sha256", "at_utc", "duration_ms")
_SHA = re.compile(r"[a-f0-9]{64}")
_SELECTION = ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTEST_DISABLE_PLUGIN_AUTOLOAD",
              "NODE_OPTIONS", "TSX_TSCONFIG_PATH", "GOFLAGS", "MAVEN_ARGS", "GRADLE_OPTS")


def command_sha256(command):
    return sha256(json.dumps(command).encode()).hexdigest()


def _fingerprint(root, files):
    digest = sha256(json.dumps([__version__, str(root), sys.version, sys.platform]).encode())
    digest.update(json.dumps({key: os.environ.get(key) for key in _SELECTION}).encode())
    for path in sorted(files):
        digest.update(path.encode("utf-8") + b"\0" + sha256(files[path].encode("utf-8")).digest())
    return digest.hexdigest()


def _checksum(row):
    return sha256(json.dumps(row, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _seal(row):
    return {**row, "checksum": _checksum(row)}


def _empty(reason):
    return dict(status="nao_verificado", configured=False, reason=reason)


def _timestamp(ns):
    return datetime.fromtimestamp(ns // 10**9, timezone.utc).isoformat(timespec="seconds")


def _state(code, reason):
    return "nao_verificado" if reason else "falhou" if code else "aprovado"


def _metadata(fingerprint, command, code, reason, start):
    ns = time_ns()
    return dict(schema=1, fingerprint=fingerprint, command_sha256=command_sha256(command),
                status=_state(code, reason), reason=reason, exit_code=code,
                at_utc=_timestamp(ns), at_ns=ns, duration_ms=round((monotonic()-start)*1000))


def _execute(root, command, timeout, quiet, *, prevent_bytecode=False):
    """Child process output only. Read at most the end of the report."""
    code, reason = None, None
    folder = confined(root, ".baliza")
    # unittest writes its summary to stderr. The project's stdout can be
    # flushed later, including text resembling the summary.
    unit = validation.runner(command) == "unittest"
    with (TemporaryFile(dir=folder) as log,
          (TemporaryFile(dir=folder) if unit else nullcontext(log)) as out):
        try:
            options = {"env": {**os.environ, "PYTHONDONTWRITEBYTECODE":"1"}} if prevent_bytecode else {}
            code = subprocess.run(command, cwd=root, shell=False, stdin=subprocess.DEVNULL, **options,
                                  stdout=out, stderr=log if unit else subprocess.STDOUT, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            reason = "timeout"
        except OSError:
            reason = "execucao"
        size = log.tell()
        if not quiet:
            for stream in ((out, log) if unit else (log,)):
                stream.seek(0)
                while chunk := stream.read(65536):
                    if hasattr(sys.stderr, "buffer"):
                        sys.stderr.buffer.write(chunk)
                    else:
                        sys.stderr.write(chunk.decode("utf-8", "replace"))
        log.seek(max(0, size - _SUMMARY_BYTES))
        output = log.read(_SUMMARY_BYTES).decode("utf-8", "replace")
        return code, reason, output, size > _SUMMARY_BYTES


def _detail(output, code, reason):
    """Last part of the failure, without control sequences or extra arguments."""
    clean = re.sub(r"\x1b\[[\d;]*[A-Za-z]|[\x00-\x1f\x7f-\x9f]", " ", output[-1800:])
    line = " ".join(clean.split())
    if not line:
        line = {"timeout": "Execution time limit reached.",
                "execucao": "Could not start the command.",
                "codigo_mudou": "The inputs changed during execution."}.get(reason, f"Exit code {code}.")
    return line.encode("utf-8")[-898:].decode("utf-8", "ignore")


def _suite(command, files, output, truncated, result):
    name = validation.runner(command)
    if not name:
        return None
    passed, failed = 0, 0
    if not result["reason"] and not truncated and validation.has_inputs(name, command, files):
        passed, failed = validation.counts(name, output)
    if (passed < 0 or failed < 0 or not 0 < passed + failed <= 10**9
            or bool(failed) != bool(result["exit_code"])):
        return None
    return dict(runner=name, count=passed+failed, failed=failed, command_sha256=result["command_sha256"])


def _proof(result, suites):
    reason = result["reason"] or (None if suites else "nenhum_teste")
    return _seal({**result, "status": _state(result["exit_code"], reason),
                  "reason": reason, "suites": suites})


def _public(row):
    result = {k: row[k] for k in _FIELDS}
    suites = row["suites"]
    result.update(configured=bool(suites), suites=suites,
                  count=sum(s["count"] for s in suites), failed=sum(s["failed"] for s in suites))
    if suites:
        result["runner"] = suites[0]["runner"] if len(suites) == 1 else "multiple"
    return result


def _checked(row, *, proof=False):
    if not isinstance(row, dict):
        raise ValueError("invalid execution record")
    body = row.copy()
    code, reason = body.get("exit_code"), body.get("reason")
    if (body.pop("checksum", None) != _checksum(body) or body.get("schema") != 1
            or not _SHA.fullmatch(body["fingerprint"]) or not _SHA.fullmatch(body["command_sha256"])
            or type(body["duration_ms"]) is not int or body["duration_ms"] < 0
            or type(body["at_ns"]) is not int or not 0 < body["at_ns"] <= time_ns()
            or _timestamp(body["at_ns"]) != body["at_utc"]
            or reason not in {None, "execucao", "timeout", "codigo_mudou", "nenhum_teste"}
            or type(code) is not int and not (code is None and reason)
            or body["status"] != _state(code, reason)):
        raise ValueError("inconsistent execution record")
    if proof:
        suites = body["suites"]
        if (not isinstance(suites, list) or len(suites) > 4 or bool(suites) == bool(reason)
                or len(suites) == 1 and suites[0]["command_sha256"] != body["command_sha256"]):
            raise ValueError("inconsistent test batch")
        for test in suites:
            if (test.keys() != {"runner", "count", "failed", "command_sha256"}
                    or test["runner"] not in validation.RUNNERS or not _SHA.fullmatch(test["command_sha256"])
                    or type(test["count"]) is not int or not 0 < test["count"] <= 10**9
                    or type(test["failed"]) is not int or not 0 <= test["failed"] <= test["count"]
                    or bool(test["failed"]) != bool(code)):
                raise ValueError("inconsistent test count")
    return row


def _explicit(root):
    row = read_small(confined(root, EVIDENCE), limit=8192)
    if (isinstance(row, dict) and "schema" not in row and "tests" not in row
            and set(row) == {*_FIELDS, "fingerprint"}):
        # A command from the previous version did not contain test evidence.
        raise FileNotFoundError(EVIDENCE)
    return _checked(row)


def _latest(root):
    from .integration import MAX_RECORD, RECEIPT
    candidates = []
    try:
        row = _explicit(root)
        if row.get("tests") is not None:
            candidates.append(_checked(row["tests"], proof=True))
    except FileNotFoundError:
        pass
    try:
        receipt = read_small(confined(root, RECEIPT), limit=MAX_RECORD)
        if receipt.get("format") == "baliza/integrate/1" and "tests" in receipt:
            candidates.append(_checked(receipt["tests"], proof=True))
    except FileNotFoundError:
        pass
    return max(candidates, key=lambda row: row["at_ns"], default=None)


_INVALID = (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError)


def _coverage_bytes(root):
    """Optional coverage.py output. Do not follow links or import ignored reports."""
    try:
        item = confined(root, "coverage.json")
        try:
            before = item.lstat()
        except FileNotFoundError:
            return b""
        if (not stat.S_ISREG(before.st_mode) or getattr(before, "st_reparse_tag", 0)
                or before.st_nlink != 1 or before.st_size > _MAX_COVERAGE
                or ignore_paths(root, ["coverage.json"])):
            return None
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(item, flags | getattr(os, "O_NONBLOCK", 0)), "rb") as report:
            if not os.path.samestat(before, os.fstat(report.fileno())):
                return None
            data = report.read(_MAX_COVERAGE + 1)
        after = item.lstat()
        if (os.path.samestat(before, after) and before.st_mtime_ns == after.st_mtime_ns
                and len(data) == before.st_size and after.st_nlink == 1):
            return data
    except _INVALID:
        pass
    return None


def line_coverage(project):
    """Reported line hits for the current tested sources, never behavioral coverage."""
    if project.skipped:
        return {}
    try:
        proof = _latest(project.root)
        if (not proof or proof["status"] != "aprovado" or not proof.get("line_coverage_sha256")
                or proof["fingerprint"] != _fingerprint(project.root, project.files)):
            return {}
        data = _coverage_bytes(project.root)
        if not data or sha256(data).hexdigest() != proof["line_coverage_sha256"]:
            return {}
        result = {}
        for raw, row in json.loads(data)["files"].items():
            # Never open a path supplied in a report. Only join on indexed names.
            name = raw.replace("\\", "/").removeprefix("./")
            if name not in project.records or not name.endswith(".py"):
                continue
            hits, misses = row["executed_lines"], row["missing_lines"]
            end = len(project.files[name].splitlines())
            if (name in result or not isinstance(hits, list) or not isinstance(misses, list)
                    or any(type(n) is not int or not 1 <= n <= end for n in hits + misses)
                    or len(set(hits + misses)) != len(hits) + len(misses)):
                return {}
            result[name] = (sorted(hits), sorted(misses))
        return result
    except _INVALID:
        return {}


def last_command(project):
    """The process result is independent of identifying a test suite."""
    try:
        row = _explicit(project.root)
        if project.skipped or row["fingerprint"] != _fingerprint(project.root, project.files):
            return dict(status="nao_verificado", reason="resultado_desatualizado")
        return {k: row[k] for k in _FIELDS}
    except FileNotFoundError:
        return dict(status="nao_verificado", reason="sem_comando")
    except _INVALID:
        return dict(status="nao_verificado", reason="evidencia_invalida")


def status(project):
    """Read-only query. Absence, invalidation and partial selection do not block."""
    try:
        row = _latest(project.root)
        if row is None:
            return _empty("sem_comando")
        if project.skipped or row["fingerprint"] != _fingerprint(project.root, project.files):
            return _empty("resultado_desatualizado")
        return _public(row)
    except _INVALID:
        return _empty("evidencia_invalida")


def _store(root, result, proof):
    # Use the same exclusive-creation protocol as integration. Only reading and
    # replacing the receipt are serialized, never project processes.
    lock = confined(root, ".baliza/portable-command.lock")
    for attempt in range(101):
        try:
            lock.touch(exist_ok=False)
            break
        except FileExistsError as exc:
            if attempt == 100:
                raise ValueError("check the write at .baliza/portable-command.lock") from exc
            sleep(0.01)
    try:
        try:
            previous = _explicit(root)
        except _INVALID:
            previous = None
        if previous:
            prior = previous.get("tests")
            if prior and (not proof or prior["at_ns"] > proof["at_ns"]):
                proof = prior
            if previous["at_ns"] > result["at_ns"]:
                result = {k: v for k, v in previous.items() if k not in {"checksum", "tests"}}
        write_local_json(confined(root, EVIDENCE), _seal({**result, "tests": proof}))
    finally:
        lock.unlink(missing_ok=True)


def run(root, command, timeout=120, *, quiet=False):
    """Run exactly the authorized argv, including when it is only a typecheck."""
    root = Path(root).resolve()
    if (not isinstance(command, (list, tuple)) or not command or not command[0]
            or any(not isinstance(a, str) or "\0" in a for a in command) or not 0 < timeout <= 300):
        raise ValueError("invalid command or time limit")
    files, skipped = read(root)
    if not files or skipped:
        raise ValueError("the input selection is empty or incomplete")
    dest = confined(root, EVIDENCE)
    dest.parent.mkdir(exist_ok=True)
    before = _fingerprint(root, files)
    runner = validation.runner(command)
    old_report = _coverage_bytes(root) if runner in {"unittest", "pytest"} else None
    start = monotonic()
    code, reason, output, truncated = _execute(root, command, timeout, quiet)
    report = _coverage_bytes(root) if not code and old_report is not None else None
    if read(root) != (files, []):
        reason = "codigo_mudou"
    if quiet and (code or reason):
        print(_detail(output, code, reason), file=sys.stderr)
    result = _metadata(before, command, code, reason, start)
    proof = None
    if runner:
        test = _suite(command, files, output, truncated, result)
        # Bind only a new or changed report from this run to the existing proof.
        # Missing, stale or malformed coverage never changes whether tests passed.
        measured = {}
        if test and not reason and report and report != old_report:
            measured["line_coverage_sha256"] = sha256(report).hexdigest()
        proof = _proof({**result, **measured}, [test] if test else [])
    _store(root, result, proof)
    return {**result, "tests": _public(proof) if proof else _empty("sem_comando")}


def validate(root, checks, *, prevent_bytecode=False, timeout=120):
    """Validate the integration batch. Only the commit adds the result to the receipt."""
    if not checks:
        return None
    files, skipped = read(root)
    before = _fingerprint(root, files)
    start = monotonic()
    suites, commands = [], []
    for check in checks:
        command = check["argv"]
        code, reason, output, truncated = _execute(root, command, timeout, True, prevent_bytecode=prevent_bytecode)
        if reason or code:
            raise ValueError(f"{check['kind']} ended with code {reason or code}. {_detail(output, code, reason)}")
        if read(root) != (files, skipped):
            raise ValueError("the analyzed inputs changed during validation")
        if not skipped and check["kind"] != "types":
            test = _suite(command, files, output, truncated, _metadata(before, command, code, None, start))
            if test:
                suites.append(test)
                commands.append(command)
            elif check["kind"] == "tests":
                raise ValueError("could not verify execution of the selected tests")
    if suites:
        command = commands[0] if len(commands) == 1 else commands
        return _proof(_metadata(before, command, 0, None, start), suites)
    return None
