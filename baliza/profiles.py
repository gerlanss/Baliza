"""Plan per-user client registrations without persisting the user's settings."""
from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import sys

from .install import atomic, digest, safe

EMPTY_CONFIGS = {
    "empty": b'{}\n',
    "empty-hooks": b'{"hooks":{}}\n',
    "empty-version": b'{"version":1,"hooks":{}}\n',
}


def opencode(before, plugin, *, remove=False):
    # OpenCode 1 discovers JS modules in its global plugins directory.
    entry = ('export { Baliza } from ' + json.dumps(plugin.as_uri()) + ';\n').encode()
    if before is not None and before != entry:
        raise ValueError("OpenCode plugin changed or unmanaged")
    return None if remove else entry


@dataclass(frozen=True)
class Target:
    base: Path
    path: Path
    client: str

    def read(self):
        if not self.base.is_absolute() or self.base.resolve() != self.base:
            raise ValueError("profile root is redirected")
        name = self.path.relative_to(self.base).as_posix()
        path = safe(self.base, name)
        if not path.exists():
            return None
        info = path.stat()
        if info.st_nlink != 1 or info.st_size > 8 * 1024 * 1024:
            raise ValueError("configuration exceeds limits or is shared by a link")
        return path.read_bytes()

    def render(self, home, before, remove, *, owned=True, keep_empty=False):
        from . import chat_profiles, editor_profiles, harness_profile
        package = home / "app/baliza"
        script = package / "global_hook.py"
        if self.client == "harness":
            return harness_profile.patch(self.path, before, package/"native/harness.mjs", remove=remove)
        if self.client == "opencode":
            return opencode(before, package/"native/opencode.mjs", remove=remove)
        handler = chat_profiles if self.client in ("codex", "claude") else editor_profiles
        return handler.patch(self.client, before, Path(sys.executable), script, remove=remove,
                             owned=owned, keep_empty=keep_empty)


def discover(profile, appdata, home, previous):
    """Use fixed destinations, never write to paths taken from the receipt."""
    from . import chat_profiles, editor_profiles, harness_profile
    clients = {**chat_profiles.targets(profile), **editor_profiles.targets(profile, appdata),
               "opencode": profile / ".config/opencode/plugins/baliza.js"}
    probes = {"codex": (".codex","codex"), "claude": (".claude","claude"),
              "cursor": (".cursor","cursor"), "vscode": (".copilot","code"),
              "opencode": (".config/opencode","opencode")}
    result = {}
    for name, path in clients.items():
        directory, command = probes[name]
        if (name in previous or (profile/directory).is_dir() or shutil.which(command)
                or (name == "vscode" and (appdata/"Code/User").is_dir())):
            base = profile if path.is_relative_to(profile) else appdata
            result[name] = Target(base, path, name)
    dsh = profile / ".dsh"
    if dsh.is_dir() or shutil.which("dsh") or any(k.startswith("harness:") for k in previous):
        if dsh.resolve() != dsh:
            raise ValueError("Harness directory is redirected")
        plugin = home / "app/baliza/native/harness.mjs"
        for path in harness_profile.targets(dsh, plugin):
            name = "harness:" + path.parent.name
            result[name] = Target(profile, path, "harness")
    # OpenCode and Harness also discover the shared agents directory.
    result["skill:agents"] = Target(profile, profile / ".agents/skills/baliza/SKILL.md", "skill")
    if "claude" in result or "skill:claude" in previous:
        result["skill:claude"] = Target(profile, profile / ".claude/skills/baliza/SKILL.md", "skill")
    if "vscode" in result or "skill:copilot" in previous:
        result["skill:copilot"] = Target(profile, profile / ".copilot/skills/baliza/SKILL.md", "skill")
    return result


def ownership(before):
    # Never back up a settings file in the CLI receipt. Only empty structures
    # need special handling when removing a hook from a pre-existing file.
    if before is None:
        return "new"
    try:
        data = json.loads(before)
        for key, template in EMPTY_CONFIGS.items():
            if data == json.loads(template):
                return key
    except (ValueError, UnicodeError):
        pass
    return "shared"


def plan(command, home, roots, previous):
    if not isinstance(previous, dict):
        raise ValueError("invalid plugin record")
    targets = discover(*roots, home, previous)
    removing = command == "uninstall"
    pending, statuses, record = [], {}, {}
    for name in sorted(set(targets) | set(previous)):
        owned = name in previous
        if removing and not owned:
            continue
        try:
            if name not in targets:
                raise ValueError("previous profile is unavailable")
            target = targets[name]
            before = target.read()
            if target.client == "skill":
                # A receipt owns an exact content hash, not the whole directory.
                old_hash = previous.get(name)
                if owned and (not isinstance(old_hash, str) or not old_hash.startswith("sha256:")):
                    raise ValueError("invalid skill record")
                if owned and before is not None and digest(before) != old_hash[7:]:
                    raise ValueError("skill modified by the user")
                if removing:
                    after = None
                else:
                    from .install import SOURCE_SKILL
                    after = SOURCE_SKILL.read_bytes()
                    if not owned and before is not None:
                        if before == after:
                            statuses[name] = "external"
                            continue
                        raise ValueError("existing skill is unmanaged")
                    record[name] = "sha256:" + digest(after)
                if before == after:
                    statuses[name] = "absent" if removing else "registered"
                else:
                    pending.append((target, before, after))
                    statuses[name] = "remove" if removing else "register"
                continue
            origin = previous[name] if owned else ownership(before)
            if origin not in ("new", "shared", "empty-stop", *EMPTY_CONFIGS):
                raise ValueError("invalid plugin record")
            if removing and before is None:
                statuses[name] = "absent"
                continue
            stop = {"codex":"Stop", "claude":"Stop", "cursor":"stop", "vscode":"agentStop"}.get(name)
            if stop and not removing and before is not None:
                # Preserve an explicitly empty event that predates this registration.
                config = json.loads(before)
                hooks = config.get("hooks") if isinstance(config, dict) else None
                if isinstance(hooks, dict) and hooks.get(stop) == []:
                    origin = "empty-stop"
            after = target.render(home, before, removing, owned=owned, keep_empty=origin=="empty-stop")
            if removing and after is None and origin != "new":
                after = EMPTY_CONFIGS.get(origin, b'{}\n')
            if not removing:
                if not owned and before == after:
                    # An identical registration owned by someone else stays theirs.
                    statuses[name] = "external"
                    continue
                record[name] = origin
            if before == after:
                statuses[name] = "registered" if not removing else "absent"
            else:
                pending.append((target, before, after))
                statuses[name] = "remove" if removing else "register"
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            if command != "doctor":
                raise ValueError(f"{name}: configuration preserved. Review the profile ({type(exc).__name__}).") from exc
            statuses[name] = "conflict"
    return record, statuses, pending


def write(changes):
    """Rollback only writes from this attempt. Never replace a concurrent edit."""
    completed = []
    try:
        for target, old, new in changes:
            if target.read() != old:
                raise ValueError(f"the {target.client} profile changed during installation")
            if new is None:
                target.path.unlink()
            else:
                atomic(target.path, new)
            completed.append((target, new, old))
    except (ValueError, OSError):
        restore(completed)
        raise
    return completed


def restore(completed):
    for target, current, original in reversed(completed):
        if target.read() != current:
            raise ValueError(f"concurrent change preserved in {target.client}")
        if original is None:
            target.path.unlink()
        else:
            atomic(target.path, original)
