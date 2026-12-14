"""Resolve the planned baseline and enumerate only real files, never Git metadata contents."""
from pathlib import Path
import os
import json
from hashlib import sha256
import subprocess

def git(root: Path, *args, optional=False):
    result = subprocess.run(["git","-C",str(root),*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if result.returncode and not optional:
        raise ValueError(result.stderr.decode(errors="replace").strip() or "git falhou")
    return None if result.returncode else result.stdout

def installed_sources(root: Path):
    # The generated runner is tooling, not application source. Exempt only the
    # exact expected copies when their bytes match the local install record.
    registry=root/".baliza/install.json"
    if registry.is_symlink() or registry.parent.is_symlink() or not registry.is_file():
        return set()
    try:
        rows=json.loads(registry.read_bytes())
        if rows.get("schema")!=1 or rows.get("agent")!="codex":
            return set()
        names={"__init__.py","__main__.py","git_scope.py","manifest.py","rules.py","import_forms.py","hook_runtime.py","install.py"}
        if (root/".baliza/runtime").is_symlink() or (root/".baliza/runtime/baliza").is_symlink():
            return set()
        verified=set()
        for name in names:
            item=f".baliza/runtime/baliza/{name}"
            file=root/item
            if not file.is_symlink() and file.is_file() and sha256(file.read_bytes()).hexdigest()==rows.get("files",{}).get(item):
                verified.add(item)
        return verified
    except (OSError,ValueError,AttributeError,TypeError):
        return set()

def scope(root: Path, base: str, all_files: bool):
    managed=installed_sources(root)
    if all_files:
        return {p.relative_to(root).as_posix() for p in root.glob("**/*.py") if ".git" not in p.parts and "__pycache__" not in p.parts}-managed,None
    ref = git(root,"rev-parse","--verify",f"{base}^{{commit}}").decode().strip()
    changed = (git(root,"diff","--name-only","-z","--diff-filter=ACMRT",ref,"--") or b"").split(b"\x00")
    changed += (git(root,"ls-files","-z","--others","--exclude-standard") or b"").split(b"\x00")
    return {os.fsdecode(n) for n in changed if n}-managed,ref

def before(root: Path, ref: str | None, path: str) -> bytes | None:
    return None if ref is None else git(root,"show",f"{ref}:{path}",optional=True)
