"""User SessionStart hooks for Codex and Claude Code. No writes or trust changes."""
import json
import os
from pathlib import Path
import re
import shlex

from .install import parse


def targets(profile: Path) -> dict[str, Path]:
    return {"codex": profile / ".codex/hooks.json", "claude": profile / ".claude/settings.json"}


def _command(client, python, script):
    if not python.is_absolute() or not script.is_absolute():
        raise ValueError("use caminhos absolutos para o gancho da Baliza")
    exe, path = python.as_posix(), script.as_posix()
    if os.name != "nt":
        return shlex.join([exe, "-B", "-I", "-S", path, client])
    # Claude Code 2.1.69 ignores args. Use a shell string that also works
    # with the Windows Codex command runner (cmd.exe or PowerShell).
    simple = re.compile(r"[A-Za-z]:/[A-Za-z0-9_./-]+")
    if any(c in exe + path for c in "\"'\r\n$%!`"):
        raise ValueError("caminho incompatível com o shell do gancho da Baliza")
    if simple.fullmatch(exe):
        return f'{exe} -B -I -S "{path}" {client}'
    # A quoted executable at the start of a command isn't callable in
    # PowerShell. Use an absolute launcher, never a program from the project.
    ps = (Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe").as_posix()
    if not simple.fullmatch(ps):
        raise ValueError("caminho do PowerShell incompatível com o gancho da Baliza")
    return f"{ps} -NoProfile -NonInteractive -Command \"& '{exe}' -B -I -S '{path}' {client}\""


def _group(client, python, script):
    command = _command(client, python, script)
    handler = {"type": "command", "command": command, "timeout": 10}
    if client == "codex" and os.name == "nt":
        handler["commandWindows"] = command
    return {"matcher": "startup", "hooks": [handler]}


# Edit only the JSON member we own. Never re-serialize unrelated settings
# (notably credentials, escaped strings and high-precision numbers).
def _skip(text, pos):
    while text[pos] in " \t\r\n":
        pos += 1
    return pos


def _members(text, pos):
    """Map keys or array indices to (member start, value start, end) after validation."""
    obj = text[pos] == "{"
    decoder = json.JSONDecoder()
    current = _skip(text, pos + 1)
    result = {}
    while text[current] not in "]}":
        begin = current
        key = len(result)
        if obj:
            key, end = decoder.raw_decode(text, begin)
            current = _skip(text, _skip(text, end) + 1)
        _, end = decoder.raw_decode(text, current)
        result[key] = (begin, current, end)
        current = _skip(text, end)
        if text[current] == ",":
            current = _skip(text, current + 1)
    return result


def _splice(text, path, group, remove):
    pos = _skip(text, 0)
    for depth, key in enumerate(path):
        members = _members(text, pos)
        if remove and depth == len(path)-1:
            keys = list(members)
            index = keys.index(key)
            start, _, end = members[key]
            if index + 1 < len(keys):
                end = members[keys[index+1]][0]
            elif index:
                start = members[keys[index-1]][2]
            return text[:start] + text[end:]
        if key not in members:
            value = group
            for part in reversed(path[depth+1:]):
                value = [value] if isinstance(part, int) else {part:value}
            at = _skip(text, pos+1)
            space = text[pos+1:at]
            inserted = json.dumps(value, ensure_ascii=True)
            if isinstance(key, str):
                inserted = json.dumps(key) + ": " + inserted
            if members:
                inserted += "," + space
            return text[:at] + inserted + text[at:]
        pos = members[key][1]
    raise ValueError("o ponto de instalação do gancho da Baliza mudou")


def patch(client: str, before: bytes | None, python: Path, script: Path, *,
          remove=False) -> bytes | None:
    if client not in ("codex", "claude"):
        raise ValueError("cliente de hooks desconhecido")
    target = _group(client, python, script)
    if before is None:
        return None if remove else (json.dumps({"hooks":{"SessionStart":[target]}}, indent=2)+"\n").encode()
    try:
        text = before.decode("utf-8-sig")
        obj = parse(text)
    except (ValueError, RecursionError):
        raise ValueError(f"{client}: configuração JSON inválida ou ambígua") from None
    if not remove and obj.get("disableAllHooks"):
        raise ValueError(f"{client}: hooks desativados na configuração do usuário")
    hooks = obj.get("hooks", {})
    if not isinstance(hooks, dict) or not isinstance(hooks.get("SessionStart", []), list):
        raise ValueError(f"{client}: configuração de hooks inválida")
    for event, collection in hooks.items():
        if event != "SessionStart" and isinstance(collection, list):
            for group in collection:
                if isinstance(group, dict) and isinstance(group.get("hooks"), list):
                    if any(_ours(h, script) for h in group["hooks"]):
                        raise ValueError(f"{client}: gancho da Baliza em outro evento")
    groups = hooks.get("SessionStart", [])
    match = None
    for index, group in enumerate(groups):
        if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
            raise ValueError(f"{client}: grupo SessionStart inválido")
        if group == target and match is None:
            match = index
        elif any(_ours(h, script) for h in group["hooks"]):
            raise ValueError(f"{client}: gancho da Baliza duplicado ou alterado")
    if (remove and match is None) or (not remove and match is not None):
        return before
    path = ["hooks", "SessionStart", match if remove else len(groups)]
    if remove and len(groups) == 1:
        path.pop()
        if len(hooks) == 1:
            path.pop()
            if len(obj) == 1:
                return None
    updated = _splice(text, path, target, remove)
    return updated.encode("utf-8-sig" if before.startswith(b"\xef\xbb\xbf") else "utf8")


def _ours(handler, script):
    if not isinstance(handler, dict):
        raise ValueError("handler de SessionStart inválido")
    values = [handler.get("command"), handler.get("commandWindows"), handler.get("args")]
    normalized = str(values).replace("\\\\", "/").casefold()
    return script.as_posix().casefold() in normalized or "/baliza/global_hook.py" in normalized
