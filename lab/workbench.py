"""Line protocol for an isolated synthetic application. No shell or model-supplied command."""
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile


HELP = """Actions begin in column one. Use one action per line. Paths use /.
@@FILES
@@READ path [start end]
@@FIND literal text
@@WRITE path
content
@@END
@@APPEND path
content
@@END
@@REPLACE path
unique literal text
@@WITH
replacement text
@@END
The first WRITE to a path in a reply replaces that file. Further WRITEs to it in that reply append.
@@IMAGE path.png description
Optional. Generates a local PNG from a one-line description during development, with no runtime dependency.
@@RUN
@@FINISH"""

_EXT = {".py", ".js", ".css", ".html", ".svg"}
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,119}")
_PRIVATE = re.compile(r"(?:^|[._-])(?:secrets?|credentials?|passwords?|api[_-]?key|private[_-]?key|tokens?|env)(?:[._-]|$)", re.I)
_DEVICE = re.compile(r"(?:aux|con|nul|prn|com[0-9]|lpt[0-9])(?:\.|$)", re.I)
_FLAGS = stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM
_QUERIES = {"scan", "review", "review --changed", "health", "debt", "scenarios", "scenarios --changed", "mutate",
            "organize", "maintain", "maintain --preview", "maintain --changed", "maintain --language en",
            "maintain --changed --language en"}


def _check(ok, message="Unsafe or unavailable path."):
    if not ok:
        raise ValueError(message)


def _entry(path, directory=False):
    info = path.lstat()
    _check(not (getattr(info, "st_file_attributes", 0) & _FLAGS))
    _check(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    return info


def _trial(root):
    _entry(root, True)
    _check(root.resolve(strict=True) == root.absolute())
    trial = root / ".trial"
    _entry(trial, True)
    _entry(trial / "run.py")
    _entry(trial / "phase")
    if os.path.lexists(trial / "events.jsonl"):
        _entry(trial / "events.jsonl")
    return trial


def _allowed(raw, write, *, image=False):
    parts = raw.split("/")
    if not (len(parts) <= 16 and len(raw) <= 240 and all(
        _NAME.fullmatch(s) and not s.endswith(".") and not _PRIVATE.search(s)
        and not _DEVICE.match(s) and s.lower() not in {"node_modules", "__pycache__"}
        for s in parts)):
        return False
    if image:
        return Path(raw).suffix.lower() == ".png"
    return Path(raw).suffix.lower() in _EXT or raw == "README.md" or not write and raw == "docs/BALIZA.md"


def _source(root, raw, *, write=False, image=False):
    _check(_allowed(raw, write, image=image))
    parts = raw.split("/")
    path = root
    for name in parts[:-1]:
        path /= name
        if write and not os.path.lexists(path):
            path.mkdir()
        _entry(path, True)
    path /= parts[-1]
    if not write or os.path.lexists(path):
        _entry(path)
    _check(path.resolve().is_relative_to(root.resolve()))
    return path


def _change(path, search, replacement):
    info = _entry(path)
    with path.open("rb") as f:
        _check(os.path.samestat(info, os.fstat(f.fileno())) and info.st_size <= 2_000_000)
        data = f.read()
    source = data.decode("utf-8-sig")
    newline = "\r\n" if "\r\n" in source else "\n"
    if search is None:
        return data + replacement.replace("\n", newline).encode()
    source = source.replace("\r\n", "\n")
    index = source.find(search)
    _check(search and index >= 0 and source.find(search, index+1) == -1,
           "REPLACE needs exactly one literal match. Read the file and retry.")
    output = source.replace(search, replacement, 1).replace("\n", newline)
    return output.encode("utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8")


def _save(root, raw, search, body, *, append):
    _trial(root)
    _check(_allowed(raw, True))
    overwrite = search is None and not append
    path = _source(root, raw, write=overwrite)
    data = body.encode() if overwrite else _change(path, search, body)
    _check(len(data) <= 2_000_000 and b"\x00" not in data, "Invalid text or file too large.")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temporary = Path(tmp.name)
        tmp.write(data)
    try:
        _trial(root)
        _entry(temporary)
        _check(path == _source(root, raw, write=True))
        os.replace(temporary, path)
        _entry(path)
    finally:
        temporary.unlink(missing_ok=True)


def invoke(root: Path, argv: list[str]) -> tuple[int, str]:
    """Replace this runner at the isolation boundary when hosting untrusted code."""
    trial = _trial(root)
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    dirs = [str(Path(sys.executable).parent)]
    if "SystemRoot" in env:
        dirs.extend([str(Path(env["SystemRoot"]) / "System32"), r"C:\Program Files\Git\cmd"])
    else:
        dirs.extend(["/usr/bin", "/bin"])
    env.update(PATH=os.pathsep.join(dirs), TEMP=str(trial), TMP=str(trial),
               PYTHONNOUSERSITE="1", PYTHONSAFEPATH="1", PYTHONUTF8="1")
    result = subprocess.run([sys.executable, "-B", ".trial/run.py", *argv], cwd=root,
                            env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
    return result.returncode, (result.stdout + result.stderr).decode("utf-8", errors="replace")


def _query(root, command, arg):
    parts = arg.split()
    if command=="RUN" and not arg:
        return ["test"]
    if command in {"TEST", "FINISH", "FILES"} and not arg:
        return [command.lower()]
    if command == "FIND" and 0 < len(arg) <= 200 and arg.isprintable():
        return ["find", arg]
    if command == "READ" and len(parts) in (1, 2, 3):
        _source(root, parts[0])
        _check(all(re.fullmatch("[1-9][0-9]{0,7}", n) for n in parts[1:]), "Invalid line number.")
        if len(parts) == 3:
            _check(0 <= int(parts[2])-int(parts[1]) < 350, "Read at most 350 lines.")
        return ["read", *parts]
    if command == "BALIZA":
        # Only route known aliases. Neither agent can supply a runner or executable args.
        if parts in (["help"], ["--help"], ["-h"]):
            return ["help"]
        if parts in (["test"], ["test", "--run"]):
            return ["test", "baliza"]
        if parts in (["test", "--run", "--reuse"], ["test", "--reuse", "--run"]):
            return ["test", "reuse"]
        if arg in _QUERIES:
            return parts
        if (parts[:2] == ["maintain", "--file"] and len(parts) in (3, 5)
                and parts[3:] in ([], ["--language", "en"])):
            _source(root, parts[2])
            return parts
        if len(parts) in (2, 4) and parts[0] in {"impact", "explain"}:
            _source(root, parts[1])
            if len(parts) == 2 or (parts[2] == "--symbol" and parts[3].isidentifier()
                                   or parts[2] == "--line" and re.fullmatch("[1-9][0-9]{0,7}", parts[3])):
                return parts
    raise ValueError("Unknown action or unsupported arguments.")


def normalize(text):
    # A streamed status sentence can be adjacent to the first action. Only
    # strip a leading preamble, never search inside source blocks for commands.
    return re.sub(r"\A\s*[^@\r\n]{1,600}[.!?]\s*(?=@@(?:(?:WRITE|APPEND|REPLACE) [\w./-]+\r?\n|IMAGE ))",
                  "",text,count=1)


def _actions(text):
    text=normalize(text)
    lines = iter(text.replace("\r\n", "\n").split("\n"))
    for line in lines:
        if not line.startswith("@@") or line == "@@END":
            continue
        cmd, _, arg = line[2:].partition(" ")
        search, body = None, None
        if cmd in {"WRITE", "APPEND", "REPLACE"}:
            block = []
            duplicate = False
            for item in lines:
                if item == "@@END":
                    break
                if item == "@@WITH" and cmd == "REPLACE":
                    duplicate |= search is not None
                    search, block = "\n".join(block), []
                else:
                    block.append(item)
            else:
                yield None, "Missing @@END. Incomplete block skipped.", None, None
                return
            if duplicate or cmd == "REPLACE" and not search:
                yield None, "REPLACE needs a search and exactly one @@WITH.", None, None
                continue
            body = "\n".join(block) + ("\n" if cmd != "REPLACE" and block else "")
        yield cmd, arg.strip(), search, body


def _submission(trial, offset, phase):
    path = trial / "events.jsonl"
    if _entry(path).st_size <= offset:
        return None
    with path.open("rb") as log:
        log.seek(offset)
        lines = log.read().splitlines()
    event = json.loads(lines[-1])
    if isinstance(event, dict) and event.get("phase") == phase:
        return event.get("event")


def perform(root: Path, text: str, image=None) -> tuple[str, bool]:
    """Run only protocol actions. Flush successful edits even if a later action fails."""
    root = root.absolute()
    output, dirty, written = [], False, set()

    def run(argv):
        _trial(root)
        code, result = invoke(root, argv)
        if code == 0 and argv[0] == "files":
            result = "\n".join(line for line in result.splitlines()
                               if _allowed(line, False) or _allowed(line, False, image=True))
        if code == 0 and argv[0] == "find":
            result = "\n".join(line for line in result.splitlines()
                               if _allowed(line.partition(":")[0], False))
        label = "run" if argv[0] == "test" else argv[0]
        output.append(f"[{label} exit {code}]\n{result}")
        return code

    def flush():
        nonlocal dirty
        if dirty:
            dirty = False
            _check(run(["edit"]) == 0, "Edit checkpoint failed.")

    try:
        _trial(root)
        actions = list(_actions(text))
        _check(actions, "No actions found. " + HELP)
        for i, (cmd, arg, search, body) in enumerate(actions):
            if cmd is None:
                output.append("Error: " + arg)
                continue
            if cmd == "IMAGE":
                raw, _, prompt = arg.partition(" ")
                prompt = prompt.strip()
                try:
                    _check(image is not None, "Image generation is unavailable.")
                    _check(prompt and prompt.isprintable(), "Use @@IMAGE path.png description.")
                    _trial(root)
                    path = _source(root, raw, write=True, image=True)
                except (OSError, ValueError) as exc:
                    output.append("Error: " + (str(exc) if type(exc) is ValueError else "Unavailable path."))
                    continue
                message = image(path, prompt)
                output.append(message)
                if message.startswith("Error:"):
                    continue
                if not os.path.lexists(path):
                    output.append("Error: No image saved at " + raw)
                    continue
                _source(root, raw, image=True)
                dirty = True
                continue
            if body is not None:
                key = os.path.normcase(arg)
                append = cmd == "APPEND" or cmd == "WRITE" and key in written
                _save(root, arg, search, body, append=append)
                if cmd == "WRITE":
                    written.add(key)
                dirty = True
                output.append("Saved " + arg)
                continue
            flush()
            try:
                argv = _query(root, cmd, arg)
            except (OSError, ValueError) as exc:
                output.append("Error: " + (str(exc) if type(exc) is ValueError else "Unavailable path."))
                continue
            if cmd == "FINISH":
                _check(i == len(actions)-1, "FINISH must be the last action.")
                trial = _trial(root)
                phase = int((trial / "phase").read_text("ascii"))
                log = trial / "events.jsonl"
                offset = _entry(log).st_size if log.exists() else 0
                status = _submission(_trial(root), offset, phase) if run(argv) == 0 else None
                if status == "finish":
                    return "\n".join(output + ["Submitted."]), True
                if status != "review":
                    output.append("Not submitted. Address feedback and finish again.")
            else:
                run(argv)
        flush()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        output.append("Error: " + (str(exc) if type(exc) is ValueError else "Invalid input or runner failure."))
        try:
            flush()
        except (OSError, ValueError, subprocess.SubprocessError):
            output.append("Edit checkpoint failed.")
    return "\n".join(output), False
