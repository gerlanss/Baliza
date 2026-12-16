"""Mede o custo de analisar 1 mil, 10 mil, 50 mil e 150 mil linhas sintéticas.

Rode python -B -m experiments.scale na raiz. Cada amostra usa um repositório
Git novo com quatro pacotes, mapas, funções de cálculo e testes. A contagem
inclui todas as linhas físicas Python. A geração fica fora do cronômetro.

Cada fase abre outro processo Python e mede tempo de parede, incluindo leitura
do manifesto, Git, análise e persistência do índice quando aplicável. Na fase
fria o SQLite ainda não existe. Na quente muda só um dígito de uma função.
A terceira fase relê o projeto após a mesma edição sem consultar o índice.

Os 8 s são referência histórica para o núcleo da checagem. Não há cancelamento aos 8 s,
execução de testes, cliente de IA ou medição do hook completo. O cache do
sistema operacional não é limpo. As medições valem para esta carga e máquina.
Com --hooks mede o processo PostToolUse e seu verificador em quatro edições,
incluindo a inicialização de ambos. O cliente de IA continua fora da medição.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter


ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("catalog", "orders", "payments", "reports")
EDIT = "catalog/rates0.py"
FUNCTION = """\
def charge_{number}(row):
    units = row["units"]
    if units < 0:
        raise ValueError("unidades")
    cents = row["cents"]
    if cents < 0:
        raise ValueError("centavos")
    return cents * units * 2

"""


def seed(root, lines):
    from baliza.manifest import load, with_header

    packages = []
    (root / "tests").mkdir()
    for i, name in enumerate(PACKAGES):
        (root / name).mkdir()
        test = f"tests/test_{name}.py"
        entry = f"{name}/__init__.py"
        source = "from .rates0 import charge_0\n"
        if i:
            source += f"from {PACKAGES[i-1]} import quote as previous_quote\n"
        source += "\ndef quote(row):\n    return charge_0(row)"
        source += " + previous_quote(row)\n" if i else "\n"
        (root / entry).write_text(source, encoding="utf-8")
        (root / test).write_text(
            f"from {name} import quote\n\ndef test_zero():\n"
            "    assert quote({'units': 0, 'cents': 10}) == 0\n", encoding="utf-8")
        packages.append(dict(name=name, root=name, entry=entry, tests=[test],
                             public=["quote"], depends=[PACKAGES[i-1]] if i else [],
                             responsibility="Calcular cotações sintéticas."))
    (root / "architecture.json").write_text(json.dumps(dict(schema=1, modules=packages)), encoding="utf-8")
    (root / ".gitignore").write_text(".baliza/\n", encoding="utf-8")
    man = load(root)
    for mod in man.modules.values():
        path = man.path(mod.entry)
        path.write_text(with_header(path.read_text(encoding="utf-8"), man.header(mod)), encoding="utf-8")
    remaining = lines - sum(len(p.read_bytes().splitlines()) for p in root.rglob("*.py"))
    files = max(len(packages), (remaining + 499) // 500)
    per_file, extra = divmod(remaining, files)
    for i in range(files):
        page, package = divmod(i, len(packages))
        count, padding = divmod(per_file + int(i < extra), len(FUNCTION.splitlines()))
        source = "".join(FUNCTION.format(number=j) for j in range(count)) + "\n" * padding
        (root / PACKAGES[package] / f"rates{page}.py").write_text(source, encoding="utf-8")
    paths = list(root.rglob("*.py"))
    if sum(len(p.read_bytes().splitlines()) for p in paths) != lines:
        raise ValueError("Contagem de linhas divergente.")
    for args in (["init", "-q", "--template="], ["add", "."], ["commit", "-qm", "synthetic"]):
        subprocess.run(["git", "-c", "core.hooksPath=unused", "-c", "core.autocrlf=false",
                        "-c", "commit.gpgsign=false", "-c", "user.name=Baliza",
                        "-c", "user.email=scale@example.invalid", *args],
                       cwd=root, check=True, capture_output=True, timeout=60)
    return len(paths)


def worker(indexed):
    from baliza.git_scope import scope
    from baliza.manifest import load
    from baliza.rules import check

    man = load(Path.cwd())
    changed, ref = scope(man.workspace, "HEAD", False)
    if changed != {EDIT}:
        raise ValueError("Esperado exatamente um arquivo alterado.")
    stats = {}
    analyzed = set()
    if indexed:
        from baliza.index import collect, local_cache
        with local_cache(man, defer=True) as cache:
            index = collect(man, cache=cache, stats=stats)
            findings = check(man, changed, ref, cache=cache, context=index, analyzed=analyzed)
    else:
        findings = check(man, changed, ref, analyzed=analyzed)
    if findings:
        raise ValueError(f"Achado inesperado na carga sintética {findings[0]}")
    print(json.dumps(dict(analyzed=len(analyzed), **stats)))


def measure(root, mode):
    code = ("import sys;sys.path.insert(0,sys.argv[1]);"
            "from experiments.scale import worker;worker(sys.argv[2]!='full')")
    started = perf_counter()
    # Mesmo isolamento do processo verificador do gancho, nas três fases.
    run = subprocess.run([sys.executable, "-I", "-B", "-S", "-c", code, str(ROOT), mode],
                         cwd=root, stdout=subprocess.PIPE, check=True, timeout=300)
    elapsed = perf_counter() - started
    return dict(elapsed_ms=round(1000 * elapsed), within_8s=elapsed < 8, **json.loads(run.stdout))


def sample(root, lines):
    files = seed(root, lines)
    path = root / EDIT
    original = path.read_bytes()
    path.write_bytes(original.replace(b"units * 2", b"units * 3", 1))
    cold = measure(root, "cold")
    path.write_bytes(original.replace(b"units * 2", b"units * 4", 1))
    warm = measure(root, "warm")
    full = measure(root, "full")
    if not (cold["persistent"] and warm["persistent"] and cold["misses"] == files and
            warm["hits"] == files - 1 and warm["misses"] == 1):
        raise ValueError(f"Reuso do índice divergente {cold}, {warm}")
    if not all(r["analyzed"] == files - len(PACKAGES) for r in (cold, warm, full)):
        raise ValueError("Quantidade de fontes verificadas divergente.")
    return dict(lines=lines, files=files, modules=len(PACKAGES), tests=len(PACKAGES),
                cold=cold, warm=warm, full=full)


def hook_sample(root, lines):
    from contextlib import closing
    from hashlib import sha256
    import sqlite3
    from statistics import median
    from baliza.git_scope import git
    from baliza.hook_runtime import CHECK_TIMEOUT, ROOT_SCRIPT
    from baliza.index import DATABASE

    files = seed(root, lines)
    ref = git(root, "rev-parse", "HEAD").decode().strip()
    path = root / EDIT
    original = path.read_bytes()
    event = "PostToolUse"
    message = json.dumps(dict(cwd=str(root), session_id="timing", hook_event_name=event)).encode()
    command = [sys.executable, "-I", "-B", "-S", str(ROOT_SCRIPT), "--root", str(root),
               "--base", ref, "--event", event]
    times = []
    for value in (3, 4, 5, 6):
        raw = original.replace(b"units * 2", f"units * {value}".encode(), 1)
        path.write_bytes(raw)
        started = perf_counter()
        result = subprocess.run(command, cwd=root, input=message, capture_output=True,
                                check=True, timeout=CHECK_TIMEOUT + 5)
        times.append(round(1000 * (perf_counter() - started)))
        if json.loads(result.stdout) != {} or not (root / DATABASE).is_file():
            raise ValueError(f"Evento inesperado na carga sintética {result.stdout[:300]!r}")
        # Silêncio sozinho também pode indicar que o gancho não rodou.
        with closing(sqlite3.connect(root / DATABASE)) as db:
            row = db.execute("SELECT digest FROM files WHERE path=?", (EDIT,)).fetchone()
        if not row or not row[0].endswith(":" + sha256(raw).hexdigest()):
            raise ValueError("O gancho não indexou a edição atual.")
    return dict(lines=lines, files=files, cold_ms=times[0], warm_ms=times[1:],
                median_warm_ms=median(times[1:]), messages=0)


def main():
    from baliza import __version__
    from baliza.hook_runtime import CHECK_TIMEOUT

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hooks", action="store_true", help="medir quatro edições via PostToolUse")
    parser.add_argument("--repeat", type=int, default=1, help="amostras independentes por tamanho")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("use pelo menos uma amostra")
    build = ROOT / "build"
    if build.is_symlink() or build.resolve() != build:
        parser.error("use uma pasta build local")
    build.mkdir(exist_ok=True)
    rows = []
    for run in range(args.repeat):
        for lines in (1_000, 10_000, 50_000, 150_000):
            with TemporaryDirectory(dir=build, prefix="scale-") as tmp:
                measure_sample = hook_sample if args.hooks else sample
                rows.append(dict(repeat=run + 1, **measure_sample(Path(tmp), lines)))
    print(json.dumps(dict(baliza=__version__, python=sys.version.split()[0], platform=sys.platform,
                          reference_ms=8000, hook_timeout_ms=CHECK_TIMEOUT * 1000,
                          hooks=args.hooks, samples=rows), indent=2))


if __name__ == "__main__":
    main()
