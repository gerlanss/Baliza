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
          *, remove=False) -> bytes | None:
    """Merge one startup command. Only its exact definition may be removed."""
    if client not in ("cursor", "vscode"):
        raise ValueError("unknown editor")
    if before is None and remove:
        return None
    command = f"& {_literal(python)} -B -I -S {_literal(script)} {client}"
    entry = ({"command": command, "timeout": 5} if client == "cursor" else
             {"type": "command", "powershell": command, "timeoutSec": 5})
    config = parse(before) if before is not None else {"version": 1, "hooks": {}}
    if client == "cursor" and config in ({}, {"hooks": {}}):
        if remove:
            return before
        config = {"version": 1, "hooks": {}}
    hooks = config.get("hooks")
    if type(config.get("version")) is not int or config["version"] != 1 or not isinstance(hooks, dict):
        raise ValueError(f"incompatible hook configuration in {client}")
    starts = hooks.get("sessionStart", [])
    if not isinstance(starts, list) or any(not isinstance(item, dict) for item in starts):
        raise ValueError(f"invalid sessionStart in {client}")
    # A duplicate, an edited timeout, or a stale installation must not cause
    # two invitations. Leave such a configuration intact for review.
    matches = [item for item in starts if any(
        script.name.casefold() in str(item.get(key, "")).casefold()
        for key in ("command", "powershell", "args"))]
    if matches and matches != [entry]:
        raise ValueError(f"Baliza hook changed or duplicated in {client}")
    if remove:
        if not matches:
            return before
        starts.remove(entry)
        if not starts:
            del hooks["sessionStart"]
        if not hooks and set(config) == {"version", "hooks"}:
            return None
    else:
        if matches:
            return before
        if client == "vscode" and before is not None:
            raise ValueError("Copilot baliza.json already belongs to another configuration")
        hooks["sessionStart"] = [*starts, entry]
    return encoded(config)
