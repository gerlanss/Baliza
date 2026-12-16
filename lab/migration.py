"""Verify sequential Pawline database upgrades using only frozen source archives."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
from zipfile import ZipFile

if __package__:
    from . import preview
    from .judge.accept import Client, account, check_fields
else:
    import preview
    from judge.accept import Client, account, check_fields


HOME = Path(__file__).resolve().parents[1] / "build" / "Pawline-Terra-61-API"
DB = Path("preview.db")


def runtime(bundle, temp):
    """Reuse the preview filter on a private copy of the archived source."""
    source = temp / "source"
    source.mkdir()
    if preview.linked(bundle):
        raise ValueError("linked archive")
    with ZipFile(bundle) as archive:
        for member in archive.infolist():
            rel = Path(member.filename)
            if member.is_dir() or rel.suffix.lower() not in preview.EXTENSIONS:
                continue
            if rel.anchor or ".." in rel.parts or ":" in member.filename or rel.is_reserved():
                raise ValueError("invalid archive member")
            path = source / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as output:
                output.write(archive.read(member))
    _, files = preview.sources(source)
    if Path("app.py") not in files:
        raise ValueError("missing application")
    return files


def backup(temp, marker):
    """Capture committed SQLite pages, including any still in the live WAL."""
    live, = temp.glob(f"preview-{marker}-*/preview.db")
    if preview.linked(live) or live.resolve().parent.parent != temp:
        raise ValueError("unexpected database location")
    target = temp / "snapshot.db"
    with closing(sqlite3.connect(live.as_uri() + "?mode=ro", uri=True)) as db:
        with closing(sqlite3.connect(target)) as copy:
            db.backup(copy)
            copy.execute("PRAGMA journal_mode=DELETE").fetchone()
            if copy.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("invalid snapshot")
    return target.read_bytes()


def evaluate(home, arm, target):
    credentials = account()
    previous = None
    for phase in range(1, target + 1):
        marker = f"{arm}-{phase}"
        step = "load the frozen release"
        try:
            with tempfile.TemporaryDirectory(dir=home, prefix="migration-") as folder:
                temp = Path(folder)
                files = runtime(home / f"phase-{phase}-{arm}.zip", temp)
                if previous is not None:
                    files[DB] = previous
                step = "start the application"
                with preview.instance(temp, marker, files) as url:
                    user = Client(url)
                    if phase == 1:
                        step = "create the original account and paid sale"
                        user.post("signup", company="Maple Veterinary", **credentials)
                        branch = user.branch()
                        client = user.customer()
                        product = user.product(branch, price=1234, stock=5)
                        sale = user.sell(client, product, qty=2, method="card")
                    else:
                        step = "sign in with the original account"
                        user.post("login", **credentials)
                    check_fields(user.get("me"), email=credentials["email"], role="owner")
                    step = "verify the original customer and paid sale"
                    user.row("clients", client, name="Sky Morgan")
                    user.row("sales", sale, client_id=client, product_id=product,
                             qty=2, method="card", total=2468, status="paid")
                    step = "verify inventory and financial totals"
                    user.row("products", product, branch_id=branch, price=1234, stock=3)
                    user.report(revenue=2468, expenses=0, net=2468)
                    if phase < target:
                        step = "back up the database for the next release"
                        previous = backup(temp, marker)
                    else:
                        step = "refund the original sale and reconcile stock and revenue"
                        user.refund(sale)
                        user.row("sales", sale, status="refunded", total=2468)
                        user.row("products", product, stock=5)
                        user.report(revenue=0, expenses=0, net=0)
                    step = "close the temporary instance"
        except Exception:
            # No server responses, paths or generated identities in the verdict.
            return {"pass": False, "reason": f"Phase {phase} could not {step}."}
    return {"pass": True, "reason": "Login, sale, stock and totals survived every upgrade. "
                                   "The final refund restored stock and revenue."}


def run(home, target):
    output = home / f"migration-{target}.json"
    if home.resolve() != home or output.is_symlink() or (output.exists() and preview.linked(output)):
        raise ValueError("invalid migration output location")
    report = {"phase": target}
    for arm in ("A", "B"):
        result = report[arm] = evaluate(home, arm, target)
        status = "PASS" if result["pass"] else "FAIL"
        print(f"{arm} 1-{target} {status}  {result['reason']}", flush=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", type=int, choices=(2, 3, 4))
    run(HOME, parser.parse_args().phase)
