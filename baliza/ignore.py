"""Apply Git's ignore rules to source candidates before reading their contents."""
import os
from pathlib import PurePosixPath
import subprocess
from tempfile import TemporaryDirectory


def _repository(root):
    for parent in (root, *root.parents):
        if (parent / ".git").exists():
            return True
    return False


def _rules(root, paths):
    directories = {root}
    for path in paths:
        parent = root
        for part in PurePosixPath(path).parts[:-1]:
            parent = parent / part
            directories.add(parent)
    return any((folder / ".gitignore").exists() for folder in directories)


def _run(args, *, data=None, cwd=None):
    env = os.environ.copy()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        env.pop(key, None)
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0")
    try:
        return subprocess.run(args, input=data, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, cwd=cwd, env=env, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("não foi possível verificar as regras de exclusão do Git") from exc


def ignore_paths(root, paths):
    """Return ignored relative paths. Fail closed when exclusion rules cannot be checked."""
    paths = list(dict.fromkeys(paths))
    if not paths:
        return set()
    repo = _repository(root)
    if not repo and not _rules(root, paths):
        return set()
    raw = b"".join(os.fsencode(path) + b"\0" for path in paths)

    def check(prefix):
        result = _run([*prefix, "check-ignore", "--no-index", "-z", "--stdin"], data=raw, cwd=root)
        if result.returncode not in (0, 1) or (result.stdout and not result.stdout.endswith(b"\0")):
            raise ValueError("não foi possível verificar as regras de exclusão do Git")
        ignored = {os.fsdecode(item) for item in result.stdout.split(b"\0") if item}
        if not ignored.issubset(paths):
            raise ValueError("resposta inválida ao verificar as regras de exclusão do Git")
        return ignored

    if repo:
        return check(["git", "-C", str(root)])
    # A bare, disposable repository lets Git interpret the project's ignore
    # files without creating .git or executing any code from the project.
    with TemporaryDirectory(prefix="baliza-ignore-") as temp:
        created = _run(["git", "-c", "init.templateDir=", "init", "--bare", "-q", temp])
        if created.returncode:
            raise ValueError("não foi possível verificar as regras de exclusão do Git")
        return check(["git", "--git-dir", temp, "--work-tree", str(root), "-C", str(root)])
