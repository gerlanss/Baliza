"""Local Claude Code package. Creation never changes client configuration."""
import json
from pathlib import Path
import re
import subprocess
import sys


EVENT = "PostToolUse"
START = "SessionStart"
TOOLS = ("Edit", "Write")
MAX_INPUT = 512 * 1024


def bundle(root: Path, output: Path, apply=True, *, portable=False) -> dict:
    """Generate an example configuration with the interpreter and project baseline."""
    from .hook_runtime import CHECK_TIMEOUT
    from .install import FILES, SOURCES, encoded, local_git_root

    root = root.resolve(strict=True)
    baseline = local_git_root(root)
    if portable:
        from .portable import validate_root
        validate_root(root)
    else:
        from .manifest import load
        load(root)
    if output.exists() or output.is_symlink() or output.resolve().is_relative_to(root):
        raise ValueError("use a new output folder outside the test repository")
    output = output.resolve()
    runtime = output / "runtime" / "baliza"
    # Claude Code exec form. Paths and arguments are passed without a shell.
    args = ["-I", "-B", "-S", str(runtime / "claude.py"), str(root), baseline]
    if portable:
        args.append("--portable")
    handler = dict(type="command", command=sys.executable, args=args, timeout=CHECK_TIMEOUT + 5)
    startup = {**handler, "args": [*args, "--startup"]}
    settings = {"hooks": {START: [dict(matcher="startup", hooks=[startup])],
                          EVENT: [dict(matcher="|".join(TOOLS), hooks=[handler])]}}
    example = output / "settings.local.json"
    if apply:
        files = {name: (SOURCES / name).read_bytes() for name in sorted(set(FILES) | {"claude.py"})}
        output.mkdir()
        for name, content in files.items():
            target = runtime / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        # Publish the configuration only after copying the complete runtime.
        example.write_bytes(encoded(settings))
    return dict(agent="claude", bundle=str(output), baseline=baseline, activated=False,
                action="prepared" if apply else "plan", portable=portable, settings=str(example),
                note="Review the example and merge the hooks into the project's .claude/settings.local.json.")


def _event(root, raw, expected):
    """Minimize the event. No tool text is sent to the checker."""
    if len(raw) > MAX_INPUT:
        return None
    event = json.loads(raw)
    if not isinstance(event, dict) or event.get("hook_event_name") != expected:
        return None
    session = event.get("session_id")
    if not isinstance(session, str) or not session.strip():
        return None
    cwd = Path(event["cwd"])
    if not cwd.is_absolute() or ".." in cwd.parts or not cwd.is_relative_to(root):
        return None
    cwd = cwd.resolve(strict=True)
    if not cwd.is_relative_to(root) or not cwd.is_dir():
        return None
    if expected == START:
        if event.get("source") != "startup":
            return None
        return dict(cwd=str(cwd), hook_event_name=START, session_id=session)
    if event.get("tool_name") not in TOOLS:
        return None
    name = event["tool_input"]["file_path"]
    if not isinstance(name, str) or not name.strip():
        return None
    target = Path(name)
    if not target.is_absolute():
        target = cwd / target
    if ".." in target.parts or not target.is_relative_to(root) or not target.resolve().is_relative_to(root):
        return None
    return dict(cwd=str(cwd), hook_event_name=EVENT, session_id=session)


def _bridge(argv, raw):
    startup = argv[-1:] == ["--startup"]
    if startup:
        argv = argv[:-1]
    if len(argv) < 2 or argv[2:] not in ([], ["--portable"]):
        return {}
    root, baseline = Path(argv[0]), argv[1]
    if (not root.is_absolute() or not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", baseline)
            or not Path.cwd().resolve().is_relative_to(root) or root.resolve(strict=True) != root):
        return {}
    event = _event(root, raw, START if startup else EVENT)
    if event is None:
        return {}
    # Executed as an isolated file. Load only modules from this package.
    package = Path(__file__).resolve().parent
    sys.path.insert(0, str(package.parent))
    if startup:
        from baliza.preference import integration_prompt
        prompt = integration_prompt(root)
        return {"hookSpecificOutput":{"hookEventName":START, "additionalContext":prompt}} if prompt else {}
    from baliza.hook_runtime import CHECK_TIMEOUT, MAX_BYTES, clipped, feedback

    command = [sys.executable, "-I", "-B", "-S", str(package / "hook_runtime.py"),
               "--root", str(root), "--base", baseline, "--event", EVENT, *argv[2:]]
    try:
        result = subprocess.run(command, cwd=root, input=json.dumps(event).encode(),
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=CHECK_TIMEOUT + 3, check=True)
        data = json.loads(result.stdout)
        if data == {}:
            return {}
        context = data["hookSpecificOutput"]["additionalContext"]
        if not isinstance(context, str):
            raise ValueError("invalid response")
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        context = "Baliza could not verify the change. Check it with baliza check."
        # The adapter accepts context only, without replacing results or blocking.
    return feedback(EVENT, clipped(context, MAX_BYTES)) if context else {}


if __name__ == "__main__":
    try:
        response = _bridge(sys.argv[1:], sys.stdin.buffer.read(MAX_INPUT + 1))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError):
        response = {}
    print(json.dumps(response, ensure_ascii=True))
