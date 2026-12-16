"""User hooks run from the installed copy, never from the project being opened."""
import json
import os
from pathlib import Path
import re
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from baliza import preference
from baliza.install import local_git_root, safe

MAX_INPUT = 512 * 1024


def location(client, event, *, completion=False):
    """Use the client's actual project, not the launcher's process directory."""
    if any(event.get(key) for key in ("parentAgentId", "agentId", "parent_session_id",
                                      "is_background_agent", "agent_id")):
        return None
    name = event.get("hook_event_name")
    source = event.get("source")
    directory = event.get("cwd")
    if client == "cursor":
        roots = event.get("workspace_roots")
        if name != ("stop" if completion else "sessionStart") or not isinstance(roots, list) or len(roots) != 1:
            return None
        if completion and event.get("status") != "completed":
            return None
        directory, = roots
    elif client == "vscode":
        if completion:
            if name not in (None, "Stop", "agentStop"):
                return None
        elif source not in (None, "new", "startup") or name not in (None, "SessionStart", "sessionStart"):
            return None
    elif client in ("codex", "claude"):
        if name != ("Stop" if completion else "SessionStart") or (not completion and source != "startup"):
            return None
    elif client == "native":
        if name not in (("Stop",) if completion else ("SessionStart", "PostToolUse")):
            return None
    else:
        return None
    if not isinstance(directory, str) or not directory.strip():
        return None
    if client == "cursor" and os.name == "nt" and re.match(r"^/[A-Za-z]:[\\/]", directory):
        directory = directory[1:]
    path = Path(directory)
    if not path.is_absolute() or ".." in path.parts:
        return None
    root = path.resolve(strict=True)
    return root if root.is_dir() else None


def local_hook(client, root, name):
    # An older project-specific hook can coexist with the user installation.
    if client == "codex":
        receipt = safe(root, ".baliza/install.json")
        settings = safe(root, ".codex/hooks.json")
        if receipt.is_file() and settings.is_file():
            groups = json.loads(settings.read_bytes()).get("hooks", {}).get(name, [])
            own = json.loads(receipt.read_bytes()).get("groups", {}).get(name)
            return bool(own and own in groups)
    if client == "claude" and name == "SessionStart":
        for name in (".claude/settings.local.json", ".claude/settings.json"):
            path = safe(root, name)
            if path.is_file():
                groups = json.loads(path.read_bytes()).get("hooks", {}).get("SessionStart", [])
                for group in groups:
                    for hook in group.get("hooks", []):
                        # Older Claude Code releases ignore a separate args array.
                        # Such a local definition cannot reliably replace this hook.
                        command = hook.get("command", "")
                        if "--startup" in command and "claude.py" in command:
                            return True
    return False


def review(root, event):
    """An ambient client may check edits only after an explicit local integration."""
    if not safe(root, ".baliza/integration/last.json").is_file() or preference.state(root)["status"] != "yes":
        return {}
    if not (root/".git").exists():
        return {}
    from baliza.hook_runtime import event_result
    return event_result(root, local_git_root(root), "PostToolUse", event,
                        portable=not safe(root, "architecture.json").is_file())


def handle(client, event):
    if not isinstance(event, dict):
        return {}
    # Copilot may omit the hook name. Dispatch its completion command separately.
    completion = client == "vscode-stop" or event.get("hook_event_name") in ("Stop", "agentStop", "stop")
    if client == "vscode-stop":
        client = "vscode"
    root = location(client, event, completion=completion)
    if root is None:
        return {}
    if completion:
        if (not event.get("stop_hook_active") and safe(root, ".baliza/integration/last.json").is_file()
                and not local_hook(client, root, "Stop")):
            from baliza.hook_runtime import refresh_map
            refresh_map(root, 0)
        return {}
    if client == "native" and event["hook_event_name"] == "PostToolUse":
        return review(root, event)
    if local_hook(client, root, "SessionStart"):
        return {}
    text = preference.integration_prompt(root, reminder=client == "native" and event.get("reminder") is True)
    executable = Path(__file__).resolve().parents[2]/"bin"/"baliza.cmd"
    available = os.name == "nt" and executable.is_file()
    if (not text and client != "native" and available and
            preference.state(root)["status"] == "yes" and
            safe(root, ".baliza/integration/last.json").is_file()):
        quoted = str(executable).replace("'", "''")
        text = ("Baliza is integrated. If baliza is not on PATH, in PowerShell "
                f"use & '{quoted}' with the same arguments.")
        available = False
    if not text:
        return {}
    # Clients without an answer adapter rely on the model to save the choice.
    # The managed executable is fixed relative to this installed hook.
    if client != "native" and available:
        quoted = str(executable).replace("'", "''")
        text += f" If baliza is not on PATH, in PowerShell use & '{quoted}' with the same arguments."
    if client == "cursor":
        return {"additional_context": text}
    if client == "vscode" and event.get("hook_event_name") != "SessionStart":
        return {"additionalContext": text}
    return {"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":text}}


if __name__ == "__main__":
    try:
        raw = sys.stdin.buffer.read(MAX_INPUT + 1)
        output = handle(sys.argv[1], json.loads(raw)) if len(sys.argv) == 2 and len(raw) <= MAX_INPUT else {}
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, AttributeError):
        output = {}
    print(json.dumps(output, ensure_ascii=True))
