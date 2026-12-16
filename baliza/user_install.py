"""Reversible Windows CLI, user PATH and client registrations."""
import os
from pathlib import Path
import shutil
import sys

from . import RUNTIME_FILES, __version__, preference, user_path
from .install import digest, encoded, parse, safe, transaction


SOURCE = Path(__file__).resolve().parents[1]
RECEIPT = "cli-install.json"
COMMAND = "bin/baliza.cmd"
MODULES = RUNTIME_FILES + ("user_install.py", "user_path.py", "demo.py", "bundle.py", "claude.py",
                           "profiles.py", "global_hook.py", "chat_profiles.py", "editor_profiles.py",
                           "harness_profile.py")
RESOURCES = ("SKILL.md", "bridge.mjs", "search-loop.mjs", "harness/cordis.patch.yml",
             "harness/index.mjs", "opencode/index.mjs")
EXAMPLES = ("AGENTS.md", "architecture.json", "orders/__init__.py", "orders/pricing.py",
            "payments/__init__.py", "payments/checkout.py", "tests/test_checkout.py")


def launcher():
    # Do not allow an unrelated package in the current directory or PYTHONPATH
    # to shadow the installed CLI. Preserve cwd for the default project root.
    exe = Path(sys.executable)
    local = os.environ.get("LOCALAPPDATA")
    python = str(exe).replace("%", "%%")
    if local and exe.is_relative_to(local):
        python = "%LOCALAPPDATA%\\" + str(exe.relative_to(local)).replace("%", "%%")
    if not python.isascii() or any(c in python for c in '"\r\n'):
        raise ValueError("use um Python com caminho compatível com o lançador do Windows")
    script = ("import runpy,sys;sys.path.insert(0,sys.argv.pop(1));"
              "runpy.run_module('baliza',run_name='__main__')")
    # End the batch context before dispatch so that self-removal does not
    # reopen a deleted .cmd and the caller receives Python's exit status.
    return ("@echo off\r\nsetlocal DisableDelayedExpansion\r\n"
            f'(goto) 2>nul & "{python}" -B -I -S -X utf8 -c "{script}" "%~dp0..\\app" %*\r\n').encode("ascii")


def payload():
    names = [*("baliza/" + m for m in MODULES),
             *("baliza/resources/" + r for r in RESOURCES),
             *("example/" + e for e in EXAMPLES)]
    files = {COMMAND: launcher(), **{"app/" + name: safe(SOURCE, name).read_bytes() for name in names}}
    native = "app/baliza/native/"
    for item in ("bridge.mjs", "search-loop.mjs", "harness/index.mjs", "opencode/index.mjs"):
        files[native + item.replace("/index.mjs", ".mjs")] = files["app/baliza/resources/" + item]
    files[native + "project.json"] = encoded(dict(mode="user", python=sys.executable, timeoutMs=35000,
                                                  preference=preference.native_policy()))
    return files


def previous(home):
    if not home.is_absolute() or home.name.lower() != "baliza":
        raise ValueError("destino de instalação inválido")
    if home.parent.resolve() != home.parent or home.resolve() != home:
        raise ValueError("destino de instalação redirecionado")
    receipt = safe(home, RECEIPT)
    if not receipt.is_file():
        if home.exists() and any(home.iterdir()):
            raise ValueError("pasta da Baliza já contém arquivos não gerenciados")
        return None, {}
    data = parse(receipt.read_bytes())
    files = data.get("files")
    if (data.get("product") != "baliza-cli" or not isinstance(files, dict)
            or COMMAND not in files or not isinstance(data.get("added"), bool)
            or not isinstance(data.get("created"), bool)):
        raise ValueError("registro da CLI inválido")
    old = {}
    for name in files:
        if (name != COMMAND and not name.startswith(("app/baliza/", "app/example/"))) or ":" in name:
            raise ValueError("registro da CLI contém caminho inesperado")
        path = safe(home, name)
        old[name] = path.read_bytes() if path.exists() else None
    return data, old


def clear_empty(home, names):
    folders = set()
    for name in names:
        directory = (home / name).parent
        while directory != home:
            folders.add(directory)
            directory = directory.parent
    for folder in sorted(folders, key=lambda path: len(path.parts), reverse=True) + [home]:
        try:
            folder.rmdir()
        except OSError:
            pass  # Preserve unowned entries, including user-created files.


def commit(home, changes, registry, before, after, plugins=(), removing=False):
    from . import profiles
    original = {}
    for name in changes:
        path = safe(home, name)
        original[name] = path.read_bytes() if path.is_file() else None
    completed = []
    installed = False
    try:
        if removing:
            completed = profiles.write(plugins)
        transaction(home, changes)
        installed = True
        if not removing:
            completed = profiles.write(plugins)
        if before != after:
            registry.replace(before, after)
    except (ValueError, OSError):
        if installed:
            transaction(home, original)
        profiles.restore(completed)
        clear_empty(home, changes)
        raise


def manage(command, apply, home, registry, *, roots=None):
    state, old = previous(home)
    before = registry.read()
    folder = home / "bin"
    present = user_path.contains(before, folder)
    changed = sorted(name for name, blob in old.items()
                     if blob is None or digest(blob) != state["files"][name])
    result = dict(scope="user", directory=str(home), command=str(home / COMMAND))
    registrations, statuses, pending = {}, {}, []
    if roots is not None:
        from .profiles import plan
        registrations, statuses, pending = plan(command, home, roots, (state or {}).get("plugins", {}))
        result["plugins"] = statuses
        if "codex" in statuses and command != "uninstall":
            result["codex_review"] = "Revise o gancho da Baliza em /hooks. O registro não concede confiança."
    if command == "doctor":
        ready = all(v in ("registered", "external") for v in statuses.values())
        return dict(result, installed=bool(state), changed_files=changed,
                    version=(state or {}).get("version"), in_user_path=present,
                    ok=bool(state and not changed and present and ready))
    if changed:
        raise ValueError("arquivos da CLI alterados, preservados para revisão com doctor --user")
    if command == "uninstall":
        if not state:
            return dict(result, action="unchanged")
        after = user_path.remove(before, folder, state["created"]) if state["added"] else before
        changes = dict.fromkeys([*old, RECEIPT])
        action = "removed" if apply else "plan-uninstall"
    elif command == "install":
        found = shutil.which("baliza")
        if found and Path(found).resolve() != home / COMMAND:
            raise ValueError("outro comando baliza já existe no PATH. Revise antes de instalar.")
        after = user_path.add(before, folder)
        files = payload()
        for name in files.keys() - old.keys():
            if safe(home, name).exists():
                raise ValueError(f"arquivo não gerenciado existente: {name}")
        record = dict(product="baliza-cli", version=__version__,
                      files={name:digest(content) for name, content in files.items()},
                      added=not present or bool(state and state["added"]),
                      created=before is None or bool(state and state["created"]))
        if roots is not None:
            record["plugins"] = registrations
        if record == state and present and not pending:
            return dict(result, action="unchanged", version=__version__, path_change=False)
        changes = {**dict.fromkeys(old.keys() - files.keys()), **files, RECEIPT:encoded(record)}
        action = ("updated" if state else "installed") if apply else "plan"
    else:
        raise ValueError("comando inválido")
    if apply:
        commit(home, changes, registry, before, after, pending, command == "uninstall")
        for name, status in statuses.items():
            if status in ("remove", "register"):
                statuses[name] = "removed" if status == "remove" else "registered"
        if command == "uninstall":
            clear_empty(home, changes)
    return dict(result, action=action, version=__version__, path_change=after != before)


def windows(command, apply):
    if os.name != "nt" or not os.environ.get("LOCALAPPDATA"):
        raise ValueError("--user requer Windows e LOCALAPPDATA")
    base = Path(os.environ["LOCALAPPDATA"])
    if not base.is_absolute():
        raise ValueError("LOCALAPPDATA inválida")
    profile = Path(os.environ.get("USERPROFILE", ""))
    appdata = Path(os.environ.get("APPDATA", ""))
    if not profile.is_absolute() or not appdata.is_absolute():
        raise ValueError("perfil de usuário inválido")
    result = manage(command, apply, base / "Programs" / "Baliza", user_path.UserPath(),
                    roots=(profile, appdata))
    if command == "doctor":
        visible = shutil.which("baliza")
        result["available_in_session"] = bool(visible and Path(visible).resolve() == Path(result["command"]))
    elif apply and result.get("path_change"):
        result["notified"] = user_path.announce()
        result["restart_terminal"] = True
    return result
