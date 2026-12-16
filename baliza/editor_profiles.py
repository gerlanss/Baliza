"""User-level Windows hooks for Cursor and the shared VS Code Copilot runtime."""
from pathlib import Path

from .install import encoded, parse


def targets(profile: Path, appdata: Path) -> dict[str, Path]:
    # VS Code's Copilot harness reads personal hooks from the Copilot home.
    # The editor's general User/settings.json is not a hook configuration.
    return {"cursor": profile / ".cursor/hooks.json",
            "vscode": profile / ".copilot/hooks/baliza.json"}


def _literal(path: Path) -> str:
    """A PowerShell literal, never a value taken from a workspace or event."""
    if not path.is_absolute() or any(c in str(path) for c in '\0\r\n‘’‚‛'):
        raise ValueError("invalid editor hook path")
    return "'" + str(path).replace("'", "''") + "'"


def patch(client: str, before: bytes | None, python: Path, script: Path,
          *, remove=False, owned=True, keep_empty=False) -> bytes | None:
    """Merge startup and completion commands. Remove only exact definitions."""
    if client not in ("cursor", "vscode"):
        raise ValueError("unknown editor")
    if before is None and remove:
        return None
    command = f"& {_literal(python)} -B -I -S {_literal(script)} {client}"
    if client == "cursor":
        entries = {"sessionStart": {"command": command, "timeout": 5},
                   "stop": {"command": command, "timeout": 35}}
    else:
        entries = {"sessionStart": {"type": "command", "powershell": command, "timeoutSec": 5},
                   "agentStop": {"type": "command", "powershell": command + "-stop", "timeoutSec": 35}}
    config = parse(before) if before is not None else {"version": 1, "hooks": {}}
    if client == "cursor" and config in ({}, {"hooks": {}}):
        if remove:
            return before
        config = {"version": 1, "hooks": {}}
    hooks = config.get("hooks")
    if type(config.get("version")) is not int or config["version"] != 1 or not isinstance(hooks, dict):
        raise ValueError(f"incompatible hook configuration in {client}")
    matches = set()
    for event, entry in entries.items():
        items = hooks.get(event, [])
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise ValueError(f"invalid {event} in {client}")
        existing = [item for item in items if any(
            script.name.casefold() in str(item.get(key, "")).casefold()
            for key in ("command", "powershell", "args"))]
        if existing and existing != [entry]:
            raise ValueError(f"Baliza hook changed or duplicated in {client}")
        if existing:
            matches.add(event)
    if matches and not owned:
        return before
    if not remove and not matches and client == "vscode" and before is not None:
        raise ValueError("Copilot baliza.json already belongs to another configuration")
    changed = False
    for event, entry in entries.items():
        if (event in matches) != remove:
            continue
        changed = True
        if remove:
            hooks[event].remove(entry)
            if not hooks[event] and not (keep_empty and event != "sessionStart"):
                del hooks[event]
        else:
            hooks.setdefault(event, []).append(entry)
    if not changed:
        return before
    if not hooks and set(config) == {"version", "hooks"}:
        return None
    return encoded(config)
