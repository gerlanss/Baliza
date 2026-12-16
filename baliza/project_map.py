"""Mapa de manutenção gerado a partir do mesmo índice das consultas."""
from collections import Counter
from hashlib import sha256
import re

from .portable import _TEST
from . import responsibilities, review
from .rules import LIMIT, WARNING

MAP = "docs/BALIZA.md"
_MARKER = "<!-- baliza:mapa sha256="


def checked_map(data):
    """Não incorporar automaticamente um documento preexistente ou editado à mão."""
    if data is None:
        return
    first, _, body = data.replace(b"\r\n", b"\n").partition(b"\n")
    if (not body.startswith(b"# Mapa do projeto\n")
            or first != f"{_MARKER}{sha256(body).hexdigest()} -->".encode()):
        raise ValueError(f"{MAP} já existe ou foi editado manualmente. Preserve a edição antes de atualizar.")


def _code(item):
    # Trate nomes vindos do projeto como texto, inclusive em tabelas Markdown.
    value = re.sub(r"[\x00-\x1f`\x7f]", " ", str(item)).replace("|", r"\|")
    return "`" + value[:240] + "`"


def _sample(names, size=4):
    names = list(dict.fromkeys(names))
    result = ", ".join(_code(n) for n in names[:size])
    if len(names) > size:
        result += f" e mais {len(names)-size}"
    return result or "—"


def _area(path):
    return path.rpartition("/")[0] or "."


def generate(project, overview, pressure):
    paths = sorted(project.records)
    languages = [f"{name} ({count})" for name, count in overview["languages"].items()]
    lines = [
        "# Mapa do projeto", "",
        f"{len(paths)} fontes analisadas · {overview['symbols']} símbolos · "
        f"{len(overview['routes'])} rotas · {overview['contracts']} vínculos com tarefas Sema.", "",
        "**Linguagens**  " + _sample(languages, 30), "",
        "**Tecnologias detectadas**  " + _sample((row["name"] for row in overview["frameworks"]), 30), "",
        "Mapa estático gerado por `baliza integrate`. Revise as relações inferidas no código. "
        "Referências em testes não comprovam execução ou cobertura. "
        "O gancho Stop atualiza este mapa quando autorizado. Para atualizar só o mapa, use `baliza sync --apply`.", "",
        "Para retomar uma alteração, comece por `baliza maintain --file CAMINHO`. "
        "Use `maintain --changed` com Git ou `maintain` sem Git. Deixe no código apenas a razão das decisões "
        "não óbvias e os caminhos locais que ajudam a próxima IA a editar e testar.", "",
        "Antes de criar arquivos, confira as pastas existentes. Mantenha entradas e configuração na raiz. "
        "Agrupe módulos em pacotes por responsabilidade. Aninhe apenas subgrupos coesos. "
        "Veja a prévia com `baliza organize`. Um teste portátil aprovado pode aplicar e revalidar um grupo.", "",
    ]
    if project.skipped:
        lines += [f"**Leitura parcial**  {len(project.skipped)} arquivos ficaram fora da análise. "
                  "Confira `scan --json`.", ""]
    lines += ["## Onde revisar o tamanho", "",
              f"Aviso a partir de {WARNING} linhas. O teto é {LIMIT} linhas.", ""]
    if not pressure:
        lines += ["Nenhuma fonte analisada atingiu o aviso.", ""]
    for row in pressure[:30]:
        note = "Acima do teto" if row["lines"] > LIMIT else "Aviso"
        symbols = " Revise " + _sample(row["symbols"]) + "." if row["symbols"] else ""
        lines.append(f"- {note} · {_code(row['path'])} · {row['lines']} linhas.{symbols}")
    if len(pressure) > 30:
        lines.append(f"- Mais {len(pressure)-30} arquivos em `integrate --json`.")
    areas = Counter(_area(p) for p in paths)
    tests = {p for p in paths if _TEST.search(p)}
    uses = {p: {r["path"] for r in project.incoming[p] if r["path"] != p} for p in paths}
    ranked = sorted((p for p in paths if p not in tests),
                    key=lambda p: (-len(uses[p]-tests), -len(project.records[p]["symbols"]), p))
    shared = sorted((p for p in ranked if uses[p] or project.records[p]["routes"]
                     or any(s["name"] in project.contracts for s in project.records[p]["symbols"])),
                    key=lambda p: (not bool(uses[p]&tests), -len(uses[p]-tests), p))
    if shared:
        lines += ["", "## Responsabilidades observadas", "",
                  "Até 12 referências. Prioridade para código com chamadas em testes e mais consumidores.",
                  "Use `baliza review --file <arquivo>` para ver as evidências.", "",
                  "| Arquivo | Relação observada | Contrato ou teste |",
                  "| --- | --- | --- |"]
        for p in shared[:12]:
            info = responsibilities.describe(project, p)
            refs = (f"{r['path']}:{r['line']}" for r in info["evidence"]
                    if r["kind"] in {"contract", "caller_contract", "test"})
            lines.append(f"| {_code(p)} | {_code(info['summary'])} | {_sample(refs, 2)} |")
    findings = review.audit(project)
    if findings:
        lines += ["", "## Organização", "",
                  f"{len(findings)} pontos de revisão estática. Confira os novos com `baliza review --changed`.", ""]
        for row in findings[:8]:
            confidence = "Alta" if row["confidence"] == "high" else "Média"
            location = f"{row['path']}:{row['line']}"
            lines.append(f"- {confidence} · {_code(location)} · {_code(row['note'])}")
    entry = {}
    for p in sorted(ranked,key=lambda p: p.endswith("/__init__.py") and not project.files[p].strip()):
        entry.setdefault(_area(p), p)
    lines += ["", "## Por onde começar", "",
              "A referência de cada pasta prioriza o arquivo com mais chamadores identificados.", "",
              "| Pasta | Fontes | Referência | Símbolos encontrados |",
              "| --- | ---: | --- | --- |"]
    for area, count in areas.most_common(40):
        path = entry.get(area)
        names = [s["name"] for s in project.records[path]["symbols"]] if path else []
        lines.append(f"| {_code(area)} | {count} | {_code(path) if path else 'Testes'} | {_sample(names)} |")
    if len(areas) > 40:
        lines += ["", f"As 40 maiores áreas aparecem aqui, de {len(areas)} identificadas."]
    linked = [p for p in ranked if uses[p]]
    if linked:
        lines += ["", "## Chamadas a conferir antes de editar", "",
                  "Até 20 arquivos, por quantidade de chamadores distintos.", "",
                  "| Arquivo | Chamadores | Referências em testes |",
                  "| --- | --- | --- |"]
        for p in linked[:20]:
            lines.append(f"| {_code(p)} | {_sample(sorted(uses[p]-tests), 3)} | {_sample(sorted(uses[p]&tests), 2)} |")
    if overview["routes"]:
        lines += ["", "## Rotas identificadas", ""]
        for route in overview["routes"][:40]:
            lines.append(f"- {_code(route['method']+' '+route['route'])} em {_code(route['path'])}, linha {route['line']}")
        if len(overview["routes"]) > 40:
            lines += ["", "Consulte todas as rotas com `scan --json`."]
    if project.contracts:
        lines += ["", "## Referências de contratos", ""]
        for symbol in sorted(project.contracts)[:30]:
            p, record = project.symbols[symbol][0]
            lines.append(f"- {_sample(sorted(project.contracts[symbol]))} → {_code(symbol)} "
                         f"em {_code(p)}, linha {record['line']}")
    body = ("\n".join(lines).rstrip() + "\n").encode()
    return f"{_MARKER}{sha256(body).hexdigest()} -->\n".encode() + body
