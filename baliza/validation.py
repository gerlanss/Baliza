"""Descoberta estática, identificação de executores e leitura dos seus resumos."""
import ast
import json
from pathlib import PurePosixPath
import re
import sys

from .manifest import confined, load
from .portable import _IGNORED, _TEST, imports
from .languages import analyze
from .test_gate import RUNNER


_TSC = "node_modules/typescript/bin/tsc"
_TS = (".ts", ".tsx", ".mts", ".cts")
_JS = (".js", ".mjs", ".cjs")
_MAX_TESTS = 128
_MAX_ARGS = 8192


def _regular(root, path, *, maximum=None):
    try:
        target = confined(root, path)
        if target.is_file():
            size = target.stat().st_size
            return size > 0 and (maximum is None or size <= maximum)
    except (OSError, ValueError):
        pass
    return False


def _argument(path):
    # Sem opções de linha de comando, padrões de glob ou caracteres de controle.
    return (len(path) <= 240 and not path.startswith("-")
            and re.fullmatch(r"[\w./()@ -]+", path) is not None)


def _types(project):
    if "tsconfig.json" not in project.files or not _regular(project.root, _TSC):
        return None
    try:
        config = json.loads(project.files["tsconfig.json"])
    except (ValueError, RecursionError):
        return None
    if not isinstance(config, dict) or config.get("references") or config.get("extends"):
        return None
    options = config.get("compilerOptions", {})
    if (not isinstance(options, dict) or options.get("composite") or options.get("noCheck")
            or options.get("tsBuildInfoFile")):
        return None
    typed = any(p.endswith(_TS) for p in project.records)
    javascript = (options.get("allowJs") and options.get("checkJs")
                  and any(p.endswith(_JS + (".jsx",)) for p in project.records))
    if not typed and not javascript:
        return None
    return dict(kind="types", argv=["node", _TSC, "--noEmit", "--incremental", "false"],
                evidence=f"tsconfig.json e {_TSC}")


def _node_test(record):
    names = {local for item in record["imports"]
             if item["source"] == "node:test" and "type" not in item["names"]
             for local, imported in item["names"].items()
             if imported in {"test", "suite", "describe", "it", "default"}}
    return bool(names) and any(call["name"] in names for call in record["calls"])


def _node(project, *, loader):
    extensions = _TS + (".jsx",) if loader else _JS
    files = sorted(path for path, record in project.records.items()
                   if path.endswith(extensions) and _TEST.search(path) and _node_test(record))
    if not files or len(files) > _MAX_TESTS:
        return None
    if loader and not all(_regular(project.root, f"node_modules/tsx/{item}")
                          for item in ("package.json", "dist/loader.mjs")):
        return None
    argv = ["node", *(["--import", "tsx"] if loader else []), "--test", *files]
    if sum(len(arg.encode("utf-8")) + 3 for arg in argv) > _MAX_ARGS:
        return None
    if not all(_argument(path) and _regular(project.root, path) for path in files):
        return None
    source = files[0] if len(files[0]) <= 100 else "arquivo de teste"
    extra = f" e mais {len(files)-1}" if len(files) > 1 else ""
    evidence = f"node:test em {source}{extra}" + (" com tsx local" if loader else "")
    return dict(kind="tests", argv=argv, evidence=evidence)


def _uses_unittest(text):
    if "unittest" not in text:
        return False
    try:
        statements = ast.parse(text).body
    except (SyntaxError, ValueError, RecursionError):
        return False
    for node in statements:
        if isinstance(node, ast.Import) and any(item.name == "unittest" for item in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module == "unittest":
            return True
    return False


def _python(project):
    directory = None
    try:
        if confined(project.root, "architecture.json").exists():
            if not _regular(project.root, "architecture.json", maximum=2 * 1024 * 1024):
                return None
            directory = load(project.root).test_directory
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None
    if directory:
        evidence = "unittest declarado em architecture.json"
    else:
        for path in sorted(project.records):
            name = PurePosixPath(path)
            if (not path.startswith(("tests/", "test/")) or name.suffix != ".py"
                    or not name.stem.startswith("test") or not name.stem.isidentifier()):
                continue
            if _argument(path) and _uses_unittest(project.files[path]) and _regular(project.root, path):
                directory = name.parts[0]
                evidence = f"unittest em {path}" if len(path) <= 100 else f"unittest em {directory}/"
                break
    if not directory or not _argument(directory) or not confined(project.root, directory).is_dir():
        return None
    # Mesmo executor do verificador Python. Suíte vazia também retorna erro.
    return dict(kind="tests", argv=[sys.executable, "-I", "-B", "-c", RUNNER, directory],
                evidence=evidence)


def discover(project):
    """No máximo quatro ações fixas. Nunca truncar um lote de arquivos para caber."""
    actions = (_types(project), _node(project, loader=False), _node(project, loader=True),
               _python(project))
    return [action for action in actions if action is not None]


RUNNERS = {"pytest", "unittest", "node:test", "tsx", "jest", "vitest", "phpunit",
           "go", "cargo", "dotnet", "maven", "gradle"}
_NO_TESTS = {"-h", "--help", "--version", "-V", "--collect-only", "--co", "--fixtures",
             "--setup-plan", "--listTests", "--list-tests", "--list", "--dry-run",
             "--no-run", "--test-list-tests", "-DskipTests", "-Dmaven.test.skip=true"}
_NODE_LOADERS = (["--import", "tsx"], ["--import=tsx"])


def _node_command(exe, args):
    # Até `node arquivo.js --test` é só uma execução de script.
    while args:
        if args[0] == "--test":
            if any(args[1:len(p)+1] == p for p in _NODE_LOADERS):
                return "tsx"
            return "tsx" if exe == "tsx" else "node:test"
        loader = next((p for p in _NODE_LOADERS if args[:len(p)] == p), None)
        if not loader:
            return None
        args = args[len(loader):]
        exe = "tsx"
    return None


def runner(command):
    """Reconheça a posição do executor. Não interprete comandos de shell ou scripts npm."""
    path = command[0].replace("\\", "/")
    exe = re.sub(r"\.(exe|cmd|bat)$", "", path.rsplit("/", 1)[-1].lower())
    args = list(command[1:])
    if _NO_TESTS.intersection(args) or any(a.startswith("@") for a in args):
        return None
    # Caminhos externos e arquivos de argumentos ficam fora do inventário.
    if any(re.search(r"(?:^|=)(?:/|[a-zA-Z]:)|(?:^|=|/)\.\.(?:/|$)", a.replace("\\", "/"))
           for a in args):
        return None
    if ("/" in path and command[0] != sys.executable
            and not re.fullmatch(r"(?:\./)?(?:node_modules/\.bin/(?:jest|vitest|tsx)|"
                                 r"vendor/bin/phpunit|gradlew|mvnw)(?:\.cmd|\.bat)?", path)):
        return None
    if re.fullmatch(r"(?:python(?:3(?:\.\d+)?)?|py)", exe):
        if len(args) == 5 and args[:4] == ["-I", "-B", "-c", RUNNER]:
            return "unittest"
        while args and args[0] in {"-3", "-B", "-I", "-S", "-s", "-E", "-u"}:
            args.pop(0)
        if len(args) > 1 and args[0] == "-m" and args[1] in {"unittest", "pytest"}:
            return args[1]
    if exe in {"pytest", "py.test"}:
        return "pytest"
    if exe in {"node", "tsx"}:
        if args and exe == "node":
            js = args[0].replace("\\", "/").removeprefix("./")
            if js in {"node_modules/jest/bin/jest.js", "node_modules/vitest/vitest.mjs"}:
                return js.split("/")[1]
        return _node_command(exe, args)
    if exe == "npx" and args[:1] == ["--no-install"] and len(args) > 1:
        if args[1] not in {"jest", "vitest", "tsx"}:
            return None
        exe, args = args[1], args[2:]
        if exe == "tsx":
            return _node_command(exe, args)
    if exe in {"jest", "vitest", "phpunit"}:
        return exe
    if exe == "php" and args and args[0].replace("\\", "/").removeprefix("./") == "vendor/bin/phpunit":
        return "phpunit"
    if exe in {"go", "cargo", "dotnet"} and args[:1] == ["test"]:
        return exe
    if "test" in args:
        return {"mvn": "maven", "mvnw": "maven", "gradle": "gradle", "gradlew": "gradle"}.get(exe)
    return None


def _local_targets(name, command, files):
    for i, arg in enumerate(command[1:], start=1):
        if arg == RUNNER:
            continue
        option, eq, value = arg.partition("=")
        target = value if eq and arg.startswith("-") else arg
        discovery = name == "unittest" and (command[i-1] in {"-s", "--start-directory", RUNNER}
                                             or eq and option == "--start-directory")
        if name == "unittest" and arg.startswith("-s") and len(arg) > 2:
            target, discovery = arg[2:].removeprefix("="), True
        target = target.replace("\\", "/").removeprefix("./").rstrip("/")
        if i == 1 and target in {"vendor/bin/phpunit", "node_modules/jest/bin/jest.js",
                                  "node_modules/vitest/vitest.mjs"}:
            continue
        if set(target.split("/")) & _IGNORED:
            return False
        if discovery and target not in {"", "."}:
            if not any(p.startswith(target + "/") and p.endswith(".py") for p in files):
                return False
    return True


def has_inputs(name, command, files):
    """Só atribua testes a fontes da seleção local."""
    if not _local_targets(name, command, files):
        return False
    if name in {"pytest", "phpunit", "jest", "vitest", "maven", "gradle"}:
        for i, arg in enumerate(command[1:], start=1):
            option, eq, value = arg.partition("=")
            if option in {"-c", "-f", "--config", "--configuration", "--settings-file", "--file"}:
                target = value if eq else command[i+1] if i + 1 < len(command) else ""
                if target.replace("\\", "/").removeprefix("./") not in files:
                    return False
    if name in {"node:test", "tsx"}:
        # O Node conta um arquivo sem casos como um sucesso. Confira a inscrição
        # de testes na própria fonte antes de confiar no número do TAP.
        selected = [a.replace("\\", "/").removeprefix("./") for a in command[1:]
                    if not a.startswith("-") and a.endswith(_JS + _TS + (".jsx",))]
        paths = selected or [p for p in files if _TEST.search(p) and p.endswith(_JS + _TS)]
        return bool(paths) and all(
            p in files and "node:test" in files[p] and
            _node_test({**analyze(p, files[p]), "imports": list(imports(files[p]))}) for p in paths)
    if name in {"unittest", "pytest"} and (f"{name}.py" in files or f"{name}/__init__.py" in files):
        return False
    for arg in command[1:]:
        target = arg.replace("\\", "/").removeprefix("./").split("::")[0]
        if (not arg.startswith("-") and target.endswith((".py", ".php", ".csproj"))
                and target not in files):
            return False
    suffixes = {"pytest": (".py",), "unittest": (".py",), "phpunit": (".php",),
                "go": ("_test.go",), "cargo": (".rs",), "dotnet": (".cs",),
                "maven": (".java",), "gradle": (".java",)}
    return any(p.endswith(suffixes.get(name, _JS + _TS + (".jsx",))) for p in files)


def _totals(total, failed=0, ignored=0):
    return total - ignored - failed, failed


def _aggregate(rows):
    return tuple(map(sum, zip(*rows))) if rows else (0, 0)


def _python_counts(name, text):
    if name == "unittest":
        if "unittest.loader._FailedTest" in text or len(re.findall(r"^Ran \d+ tests? in ", text, re.M)) != 1:
            return 0, 0
        match = re.search(r"^Ran (\d+) tests? in [\d.]+s\n\n(OK|FAILED)(?: \(([^)]+)\))?\s*\Z",
                          text, re.M)
        if match:
            values = dict(re.findall(r"(?:^|, )([\w ]+)=(\d+)", match[3] or ""))
            stats = {k.strip(): int(v) for k, v in values.items()}
            failed = sum(stats.get(k, 0) for k in ("failures", "errors", "unexpected successes"))
            if (match[2] == "FAILED") == bool(failed):
                return _totals(int(match[1]), failed, stats.get("skipped", 0))
    else:
        match = re.search(r"^=* *(\d+ [\w-]+(?:, \d+ [\w-]+)*) in [\d.]+s(?: \([\d:]+\))? *=*\Z",
                          text, re.M)
        if match:
            stats = {k: int(v) for v, k in re.findall(r"(\d+) (\w+)", match[1])}
            return stats.get("passed", 0), stats.get("failed", 0)
    return 0, 0


def _js_counts(name, text):
    if name in {"node:test", "tsx"}:
        # Na ausência de inscrições o Node pode produzir um caso com o nome
        # do próprio arquivo, mesmo com uma chamada de teste em código morto.
        if re.search(r"^ok \d+ - .+\.(?:[cm]?[jt]s|[jt]sx)$", text, re.M):
            return 0, 0
        matches = re.findall(r"^(?:#|ℹ) (tests|pass|fail|cancelled|skipped|todo) (\d+)$", text, re.M)
        stats = {key: int(n) for key, n in matches}
        if len(stats) == len(matches) == 6 and stats["tests"] * 2 == sum(stats.values()):
            return stats["pass"], stats["fail"] + stats["cancelled"]
    else:
        pattern = (r"^Tests:\s+(.+?), (\d+) total$" if name == "jest" else
                   r"^Tests\s+(.+?) \((\d+)\)$")
        matches = re.findall(pattern, text, re.M)
        if len(matches) == 1:
            summary, total = matches[0]
            stats = {key: int(n) for n, key in re.findall(r"(\d+) (\w+)", summary)}
            if int(total) == sum(stats.values()):
                return stats.get("passed", 0), stats.get("failed", 0)
    return 0, 0


def _go_counts(text):
    # Sem -v ou -json, o simples "ok" não informa o número de casos.
    actions = []
    for line in text.splitlines():
        if line.startswith("{"):
            row = json.loads(line)
            if row.get("Test") and "/" not in row["Test"]:
                actions.append(row.get("Action"))
        elif match := re.match(r"--- (PASS|FAIL): (Test|Example|Fuzz)\w* \(", line):
            actions.append(match[1].lower())
    return actions.count("pass"), actions.count("fail")


def counts(name, output):
    """Casos exercitados e com falha no resumo do processo. Sem estimar por arquivos."""
    try:
        text = re.sub(r"\x1b\[[\d;]*m", "", output)
        text = "\n".join(line.strip() for line in text.splitlines()).strip()
        if name in {"unittest", "pytest"}:
            return _python_counts(name, text)
        if name in {"node:test", "tsx", "jest", "vitest"}:
            return _js_counts(name, text)
        if name == "go":
            return _go_counts(text)
        if name == "cargo":
            rows = re.findall(r"^test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed;", text, re.M)
            return _aggregate([(int(p), int(f)) for p, f in rows])
        if name == "dotnet":
            rows = re.findall(r"^(?:Passed|Failed)!\s+- Failed:\s*(\d+), Passed:\s*(\d+), "
                              r"Skipped:\s*(\d+), Total:\s*(\d+)(?:,|$)", text, re.M)
            return _aggregate([(int(p), int(f)) for f, p, s, t in rows if int(f)+int(p)+int(s)==int(t)])
        if name == "maven":
            rows = re.findall(r"^\[(?:INFO|ERROR)] Tests run: (\d+), Failures: (\d+), "
                              r"Errors: (\d+), Skipped: (\d+)$", text, re.M)
            return _aggregate([_totals(int(t), int(f)+int(e), int(s)) for t, f, e, s in rows])
        if name == "gradle":
            rows = re.findall(r"^(\d+) tests? completed(?:, (\d+) failed)?(?:, (\d+) skipped)?$", text, re.M)
            return _aggregate([_totals(int(t), int(f or 0), int(s or 0)) for t, f, s in rows])
        if name == "phpunit":
            match = re.search(r"^OK \((\d+) tests?, \d+ assertions?\)$", text, re.M)
            if match:
                return int(match[1]), 0
            match = re.search(r"^Tests: (\d+), Assertions: \d+, (.+)\.$", text, re.M)
            if match:
                stats = {k: int(v) for k, v in re.findall(r"(\w+): (\d+)", match[2])}
                return _totals(int(match[1]), stats.get("Failures", 0) + stats.get("Errors", 0),
                               stats.get("Skipped", 0) + stats.get("Incomplete", 0))
    except (TypeError, ValueError, RecursionError):
        pass
    return 0, 0
