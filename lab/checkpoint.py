"""Score frozen copies with python -B lab/checkpoint.py PHASE [--arm A|B]."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __package__:
    from . import metrics, preview
    from .judge.accept import CASES
else:
    import metrics
    import preview
    from judge.accept import CASES


LAB = Path(__file__).resolve().parent
HOME = LAB.parent / "build" / "Pawline-Terra-61-API"
JUDGE = LAB / "judge" / "accept.py"


def snapshot(root):
    """Keep the exact runtime bytes, then add tests and documentation for review."""
    digest, runtime = preview.sources(root)
    files = dict(runtime)
    extensions = preview.EXTENSIONS | {".htm", ".mjs", ".cjs", ".md", ".rst", ".sql"}
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                         and d.lower() not in {"__pycache__", "node_modules"}
                         and not preview.linked(Path(base, d)))
        for name in sorted(names):
            path = Path(base, name)
            rel = path.relative_to(root)
            if rel in files or name.startswith("."):
                continue
            if path.suffix.lower() not in extensions and name.lower() not in {"readme", "readme.txt"}:
                continue
            if path.is_file() and not preview.linked(path):
                files[rel] = path.read_bytes()
    return digest, runtime, files


def archive(path, files):
    # Fixed member timestamps keep the archive digest stable across reruns.
    with ZipFile(path, "x") as bundle:
        for rel, data in sorted(files.items(), key=lambda pair: pair[0].as_posix()):
            bundle.writestr(ZipInfo(rel.as_posix()), data, compress_type=ZIP_DEFLATED)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evaluate(home, arm, phase, runtime):
    names = [name for minimum, name, _ in CASES if minimum <= phase]
    try:
        with preview.instance(home, arm, runtime) as url:
            proc = subprocess.run(
                [sys.executable, "-B", str(JUDGE), "--url", url, "--phase", str(phase)],
                cwd=LAB, stdin=subprocess.DEVNULL, capture_output=True, timeout=300,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
    except RuntimeError:
        # The app could not start. Record every check as blocked, never as passed.
        reason = "app.py missing" if Path("app.py") not in runtime else "app failed to start"
        return dict(passed=0, total=len(names), blocked=reason,
                    checks=[dict(name=name, ok=False, detail=reason) for name in names])
    if proc.returncode:
        raise ValueError("judge process failed")
    result = json.loads(proc.stdout)
    checks = result["checks"]
    if ([c["name"] for c in checks] != names or result["total"] != len(names)
            or not all(type(c["ok"]) is bool and isinstance(c["detail"], str) for c in checks)
            or result["passed"] != sum(c["ok"] for c in checks)):
        raise ValueError("inconsistent judge output")
    return result


def checkpoint(home, phase, arm, frozen):
    started = time.monotonic()
    digest, runtime, files = frozen
    stem = f"verdicts/{phase}-{arm}-{time.time_ns()}"
    archive_name = stem + ".zip"
    archive_hash = archive(home / archive_name, files)
    text = {p.as_posix(): data.decode("utf-8-sig", errors="replace") for p, data in files.items()
            if p.suffix.lower() != ".png"}
    measures = metrics.inspect_tree(text)
    result = evaluate(home, arm, phase, runtime)
    score = dict(time=time.time(), arm=arm, phase=phase, passed=result["passed"],
                 total=result["total"], file=stem + ".json",
                 seconds=round(time.monotonic() - started, 3))
    verdict = dict(result, **score, hash=digest, archive=archive_name,
                   archive_sha256=archive_hash, metrics=measures)
    with (home / score["file"]).open("x", encoding="utf-8") as out:
        json.dump(verdict, out, indent=2)
        out.write("\n")
    with (home / "scores.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps(score) + "\n")
    print(f"{arm} phase {phase}  {score['passed']}/{score['total']}  "
          f"{score['seconds']:.3f}s  {score['file']}", flush=True)
    for check in result["checks"]:
        if not check["ok"]:
            print(f"  FAIL  {check['name']} - {check['detail']}", flush=True)


def run(home, phase, arms):
    if not home.is_dir() or home.resolve() != home:
        raise ValueError("invalid trial directory")
    for path in (home, home / "verdicts", home / "scores.jsonl", *(home / a for a in arms)):
        if path.is_symlink() or (path.exists() and preview.linked(path)):
            raise ValueError("linked checkpoint input or output")
    (home / "verdicts").mkdir(exist_ok=True)
    # Freeze both entrants before either acceptance run can delay the other.
    frozen = {arm: snapshot(home / arm) for arm in arms}
    for arm in arms:
        checkpoint(home, phase, arm, frozen[arm])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", type=int, choices=range(1, 5))
    parser.add_argument("--arm", choices=("A", "B"))
    args = parser.parse_args()
    try:
        run(HOME, args.phase, [args.arm] if args.arm else ["A", "B"])
    except InterruptedError:
        sys.exit("Checkpoint interrupted by STOP.")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        sys.exit(f"Checkpoint incomplete ({type(error).__name__}).")


if __name__ == "__main__":
    main()
