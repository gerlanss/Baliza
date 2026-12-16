"""Resolve the planned baseline and enumerate only real files, never Git metadata contents."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import os
import json
from hashlib import sha256
import re
import subprocess
from . import RUNTIME_FILES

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
        if (root/".baliza/runtime").is_symlink() or (root/".baliza/runtime/baliza").is_symlink():
            return set()
        verified=set()
        for name in RUNTIME_FILES:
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
    with ThreadPoolExecutor(max_workers=1) as pool:
        others = pool.submit(git,root,"ls-files","-z","--others","--exclude-standard")
        ref = git(root,"rev-parse","--verify","--end-of-options",f"{base}^{{commit}}").decode().strip()
        changed = git(root,"diff","--name-only","-z","--diff-filter=ACMRT",ref,"--").split(b"\x00")
        changed += others.result().split(b"\x00")
    return {os.fsdecode(n) for n in changed if n}-managed,ref

def before(root: Path, ref: str | None, path: str) -> bytes | None:
    return None if ref is None else git(root,"show",f"{ref}:{path}",optional=True)


def before_many(root, ref, paths):
    """One Git process per batch. Fall back to individual reads for unexpected formats."""
    paths = sorted(paths)
    if len(paths) > 1 and all("\n" not in p and "\r" not in p for p in paths):
        requests = b"".join(os.fsencode(f"{ref}:{path}\n") for path in paths)
        proc = subprocess.run(["git", "-C", str(root), "cat-file", "--batch"],
                              input=requests, capture_output=True)
        stream = BytesIO(proc.stdout)
        batch = {}
        if proc.returncode == 0:
            for path in paths:
                header = stream.readline()
                if header.endswith(b" missing\n"):
                    batch[path] = None
                    continue
                parts = header.split()
                if len(parts) != 3 or parts[1] != b"blob" or not parts[2].isdigit():
                    break
                raw = stream.read(int(parts[2]))
                if stream.read(1) != b"\n":
                    break
                batch[path] = raw
            else:
                if not stream.read(1):
                    return batch
    return {path: before(root, ref, path) for path in paths}


_OBJECT = re.compile(rb"([0-9a-f]{40}|[0-9a-f]{64}) (commit|blob) ([0-9]{1,20})\n")


def _batch(root, option, requests):
    data = b"".join(item + b"\n" for item in requests)
    result = subprocess.run(["git", "-C", str(root), "--no-replace-objects", "cat-file", option],
                            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if result.returncode:
        raise ValueError("git cat-file falhou")
    return BytesIO(result.stdout)


def before_bounded(root, ref, paths):
    """None for the batch indicates a partial review. None for an entry means a new file."""
    if (not isinstance(ref, str) or not ref or any(c in ref for c in "\r\n\0:")
            or isinstance(paths, (str, bytes))):
        return None
    try:
        paths = sorted(set(paths))
        if not paths:
            return {}
        if any(not isinstance(p, str) or p[1:3] == ":/" or any(c in p for c in "\r\n\0\\")
               or any(part in ("", ".", "..") for part in p.split("/")) for p in paths):
            return None
        requests = [os.fsencode(f"{ref}:{p}") for p in paths]
        # Without commit validation, Git also reports "missing" for a nonexistent base.
        meta = _batch(root, "--batch-check", [os.fsencode(ref+"^{commit}"), *requests])
        source = _OBJECT.fullmatch(meta.readline())
        if not source or source[2] != b"commit":
            return None
        result = dict.fromkeys(paths)
        by_oid = {}
        remaining = 32 * 1024 * 1024
        for path, request in zip(paths, requests):
            header = meta.readline()
            if header == request + b" missing\n":
                continue
            item = _OBJECT.fullmatch(header)
            if not item or item[2] != b"blob":
                return None
            size = int(item[3])
            if size > min(2 * 1024 * 1024, remaining):
                return None
            remaining -= size
            expected, _, targets = by_oid.setdefault(item[1], (header, size, []))
            if expected != header:
                return None
            targets.append(path)
        if meta.read(1):
            return None
        # Request the measured objects even if the reference changes between batches.
        if by_oid:
            data = _batch(root, "--batch", by_oid)
            for expected, size, targets in by_oid.values():
                if data.readline() != expected:
                    return None
                raw = data.read(size)
                if data.read(1) != b"\n":
                    return None
                for path in targets:
                    result[path] = raw
            if data.read(1):
                return None
        return result
    except (OSError, TypeError, ValueError):
        return None
