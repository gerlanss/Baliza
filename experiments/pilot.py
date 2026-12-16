"""Reproduza os três patches fixos usando o ZIP 0.4.2 e a árvore de trabalho."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from .cases import BASE, OPS, SOLUTIONS, TARGETS, TASKS, verify


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_SHA256 = "591eb96c376d044b4299a6780a1cb5bce0ea4b921b51d71f43b8860ce652da7c"
LAUNCH = """\
import runpy, sys
sys.path.insert(0,sys.argv.pop(1))
runpy.run_module("baliza",run_name="__main__")
"""


def schedule():
    for task in TASKS:
        for repeat, order in enumerate(((False, True), (True, False)), 1):
            for enhanced in order:
                yield task, repeat, enhanced


def seed(root):
    for path, source in BASE.items():
        target = root/path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source, encoding="utf-8", newline="\n")
    for args in (["init","-q","--template="], ["add","."], ["commit","-qm","synthetic"]):
        subprocess.run(["git","-c","core.hooksPath=unused","-c","core.autocrlf=false",
                        "-c","commit.gpgsign=false","-c","user.name=Baliza",
                        "-c","user.email=pilot@example.invalid",*args],
                       cwd=root,check=True,capture_output=True,timeout=30)


def snapshot(folder):
    return {path.relative_to(folder).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in folder.rglob("*") if ".git" not in path.parts and path.is_file()}


def replay(folder, source, feature, task, repeat, enhanced):
    program = [sys.executable, "-I", "-B", "-X", "utf8", "-c", LAUNCH, str(source)]
    before = snapshot(folder)
    initial = verify(task, folder)
    if all(initial.values()) or not initial["regression"]:
        raise ValueError(f"Caso de controle inválido em {task}.")
    commands = []

    def cli(*args):
        commands.append(args[0])
        run = subprocess.run([*program, *args], cwd=folder, timeout=30, capture_output=True,
                             check=True, encoding="utf-8", stdin=subprocess.DEVNULL)
        return run.stdout

    started = monotonic()
    refs = []
    if feature == "explain":
        name, line = TARGETS[task]
        if enhanced:
            refs = json.loads(cli("explain", name, "--line", str(line), "--json"))["references"]
        else:
            cli("explain", name)
    for name, content in SOLUTIONS[task].items():
        (folder/name).write_text(content, encoding="utf-8", newline="\n")
    opts = ["--concentration"] if enhanced and feature == "concentration" else []
    report = json.loads(cli("check", "--base", "HEAD", *opts))
    elapsed = round(1000 * (monotonic() - started))
    after = snapshot(folder)
    changed = {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)}
    results = verify(task, folder)
    notes = [(f["rule"], f["path"], f["note"]) for f in report["findings"]]
    return dict(task=task, repeat=repeat, enhanced=enhanced, version=report["checker_version"],
                acceptance={k:v for k,v in results.items() if k!="regression"},
                regressions=int(not results["regression"]), elapsed_ms=elapsed,
                extra_commands=len(commands) - (2 if feature=="explain" else 1),
                duplicate_messages=len(notes)-len(set(notes)), out_of_scope=sorted(changed-set(SOLUTIONS[task])),
                indirect_test=any(r.get("via")=="cancel_admission" and r["kind"]=="test" for r in refs),
                concentration=sum(k=="concentracao_logica" and p==OPS for k,p,_ in notes))


def run(archive, feature):
    if sha256(archive.read_bytes()).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("O ZIP não corresponde à cópia 0.4.2 usada como referência.")
    control = archive.resolve()/"baliza-0.4.2"
    build = ROOT/"build"
    if build.is_symlink() or build.resolve()!=build:
        raise ValueError("Use uma pasta build local.")
    build.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=build, prefix="pilot-") as temp:
        base = Path(temp)/"base"
        seed(base)
        rows = []
        for task, repeat, enhanced in schedule():
            folder = Path(temp)/str(len(rows))
            shutil.copytree(base,folder)
            rows.append(replay(folder, ROOT if enhanced else control, feature, task, repeat, enhanced))
    return {"mode":"fixed_patches", "feature":feature, "baseline_sha256":ARCHIVE_SHA256, "runs":rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path, help="ZIP de referência 0.4.2")
    parser.add_argument("--feature", choices=["explain","concentration"], required=True)
    args = parser.parse_args()
    try:
        report = run(args.baseline, args.feature)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2))
    failed = any(r["regressions"] or r["out_of_scope"] or not all(r["acceptance"].values())
                 or r["indirect_test"] != (r["enhanced"] and args.feature=="explain" and r["task"]=="cancel")
                 or r["concentration"] != int(r["enhanced"] and args.feature=="concentration" and r["task"]=="sale")
                 for r in report["runs"])
    raise SystemExit(int(failed))
