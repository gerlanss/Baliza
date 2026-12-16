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


def location(client, event):
    """Use the client's actual project, not the launcher's process directory."""
    if any(event.get(key) for key in ("parentAgentId", "agentId", "parent_session_id",
                                      "is_background_agent", "agent_id")):
        return None
    name = event.get("hook_event_name")
    source = event.get("source")
    directory = event.get("cwd")
    if client == "cursor":
        roots = event.get("workspace_roots")
        if name != "sessionStart" or not isinstance(roots, list) or len(roots) != 1:
            return None
        directory, = roots
    elif client == "vscode":
        if source not in (None, "new", "startup") or name not in (None, "SessionStart", "sessionStart"):
            return None
    elif client in ("codex", "claude"):
        if name != "SessionStart" or source != "startup":
            return None
    elif client == "native":
        if name not in ("SessionStart", "PostToolUse"):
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


def local_startup(client, root):
    # An older project-specific hook can coexist with the user installation.
    if client == "codex":
        receipt = safe(root, ".baliza/install.json")
        settings = safe(root, ".codex/hooks.json")
        if receipt.is_file() and settings.is_file():
            groups = json.loads(settings.read_bytes()).get("hooks", {}).get("SessionStart", [])
            own = json.loads(receipt.read_bytes()).get("groups", {}).get("SessionStart")
            return bool(own and own in groups)
    if client == "claude":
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
    root = location(client, event)
    if root is None:
        return {}
    if client == "native" and event["hook_event_name"] == "PostToolUse":
        return review(root, event)
    if local_startup(client, root):
        return {}
    text = preference.integration_prompt(root, reminder=client == "native" and event.get("reminder") is True)
    executable = Path(__file__).resolve().parents[2]/"bin"/"baliza.cmd"
    available = os.name == "nt" and executable.is_file()
    if (not text and client != "native" and available and
            preference.state(root)["status"] == "yes" and
            safe(root, ".baliza/integration/last.json").is_file()):
        quoted = str(executable).replace("'", "''")
        text = ("Baliza integrada. Se baliza não estiver no PATH, no PowerShell "
                f"use & '{quoted}' com os mesmos argumentos.")
        available = False
    if not text:
        return {}
    # SessionStart-only clients rely on the model to save the answer.
    # The managed executable is fixed relative to this installed hook.
    if client != "native" and available:
        quoted = str(executable).replace("'", "''")
        text += f" Se baliza não estiver no PATH, no PowerShell use & '{quoted}' com os mesmos argumentos."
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
