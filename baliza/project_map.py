"""Maintenance map generated from the same index as queries."""
from collections import Counter
from functools import partial
from hashlib import sha256
import re

from .portable import _TEST
from . import responsibilities, review
from .rules import LIMIT, WARNING

MAP = "docs/BALIZA.md"
_MARKER = "<!-- baliza:mapa sha256="


def checked_map(data):
    """Never automatically take over an existing or manually edited document."""
    if data is None:
        return
    first, _, body = data.replace(b"\r\n", b"\n").partition(b"\n")
    if (not body.startswith((b"# Mapa do projeto\n", b"# Project map\n"))
            or first != f"{_MARKER}{sha256(body).hexdigest()} -->".encode()):
        raise ValueError(f"{MAP} already exists or was edited manually. Preserve the edit before updating.")


def _code(item):
    # Treat project-provided names as text, including in Markdown tables.
    value = re.sub(r"[\x00-\x1f`\x7f]", " ", str(item)).replace("|", r"\|")
    return "`" + value[:240] + "`"


def _sample(names, size=4, *, language="pt"):
    names = list(dict.fromkeys(names))
    result = ", ".join(_code(n) for n in names[:size])
    if len(names) > size:
        result += (f" and {len(names)-size} more" if language == "en"
                   else f" e mais {len(names)-size}")
    return result or "—"


def _area(path):
    return path.rpartition("/")[0] or "."


_FINDING_TRANSLATIONS = {
    "tipo_duplicado": (
        (r"^([\w.$]+) repete o tipo ([\w.$]+) de (.+)\. Avalie compartilhar a definição\.$",
         "{0} repeats type {1} from {2}. Consider sharing the definition."),),
    "lista_duplicada": (
        (r"^([\w.$]+) repete a sequência de ([\w.$]+) em (.+)\. Avalie usar uma lista comum\.$",
         "{0} repeats the sequence of {1} in {2}. Consider a shared list."),),
    "transformacao_repetida": (
        (r"^([\w.$]+) repete uma conversão em (\d+) locais\. Avalie extrair um adaptador comum\.$",
         "{0} repeats a conversion in {1} places. Consider extracting a shared adapter."),),
    "tipo_repetido": (
        (r"^([\w.$]+) replica (\d+) campos de ([\w.$]+) em (.+)\. Avalie derivar o tipo do retorno\.$",
         "{0} replicates {1} fields from {2} in {3}. Consider deriving the type from the return value."),),
    "persistencia_na_interface": (
        (r"^Cliente chama ([\w.$]+)\. Revise a fronteira de persistência\.$",
         "Client calls {0}. Review the persistence boundary."),),
    "regra_repetida_na_interface": (
        (r"^A comparação (.+) também aparece em ([\w.$]+)\. Avalie compartilhar a regra\.$",
         "The comparison {0} also appears in {1}. Consider sharing the rule."),),
    "responsabilidades_concentradas": (
        (r"^Ações de (\d+) módulos Sema no mesmo arquivo\. Revise a divisão por tarefa\.$",
         "Actions from {0} Sema modules share one file. Review the task boundaries."),),
    "ciclo": (
        (r"^(\d+) arquivos se referenciam em ciclo\.$",
         "{0} files reference each other in a cycle."),),
    "codigo_compactado": (
        (r"^Linha com (\d+) caracteres\. Confira se a fonte precisa de formatação\.$",
         "Line with {0} characters. Check whether the source needs formatting."),
        (r"^(\d+) caracteres em uma linha\. Formate a fonte editável para facilitar alterações em regras isoladas\.$",
         "{0} characters on one line. Format the editable source so rules can be changed independently."),),
    "complexidade": (
        (r"^([\w.$]+) · complexidade estimada (\d+), profundidade (\d+)\. Avalie separar operações em funções testáveis\.$",
         "{0} · estimated complexity {1}, depth {2}. Consider separating operations into testable functions."),
        (r"^([\w.$]+) · complexidade estimada (\d+), profundidade (\d+)\.$",
         "{0} · estimated complexity {1}, depth {2}."),),
    "acoplamento": (
        (r"^(\d+) dependências locais diretas\. Confira a divisão\.$",
         "{0} direct local dependencies. Review the boundaries."),),
    "grupos_independentes": (
        (r"^(\d+) grupos de funções usam dependências distintas\. Avalie separação\.$",
         "{0} function groups use distinct dependencies. Consider separating them."),),
}


def _finding_note(row, language):
    note = row["note"]
    if language == "en":
        for pattern, template in _FINDING_TRANSLATIONS.get(row["rule"], ()):
            match = re.fullmatch(pattern, note)
            if match:
                return template.format(*match.groups())
    return note


def generate(project, overview, pressure, *, language="pt"):
    if language not in {"pt", "en"}:
        raise ValueError("unsupported map language")
    english = language == "en"
    t = lambda pt, en: en if english else pt
    sample = partial(_sample, language=language)
    paths = sorted(project.records)
    languages = [f"{name} ({count})" for name, count in overview["languages"].items()]
    lines = [
        t("# Mapa do projeto", "# Project map"), "",
        (f"{len(paths)} sources analyzed · {overview['symbols']} symbols · "
         f"{len(overview['routes'])} routes · {overview['contracts']} Sema task links." if english else
         f"{len(paths)} fontes analisadas · {overview['symbols']} símbolos · "
         f"{len(overview['routes'])} rotas · {overview['contracts']} vínculos com tarefas Sema."), "",
        t("**Linguagens**  ", "**Languages**  ") + sample(languages, 30), "",
        t("**Tecnologias detectadas**  ", "**Detected technologies**  ") + sample((row["name"] for row in overview["frameworks"]), 30), "",
        t("Mapa estático gerado por `baliza integrate`. Revise as relações inferidas no código. "
        "Referências em testes não comprovam execução ou cobertura. "
        "O gancho Stop atualiza este mapa quando autorizado. Para atualizar só o mapa, use `baliza sync --apply`.",
        "Static map generated by `baliza integrate`. Review relationships inferred from the code. "
        "Test references do not establish execution or coverage. "
        "The Stop hook updates this map when authorized. To update only the map, use `baliza sync --apply`."), "",
        t("Para retomar uma alteração, comece por `baliza maintain --file CAMINHO`. "
        "Use `maintain --changed` com Git ou `maintain` sem Git. Deixe no código apenas a razão das decisões "
        "não óbvias e os caminhos locais que ajudam a próxima IA a editar e testar.",
        "To resume a change, start with `baliza maintain --file PATH`. "
        "Use `maintain --changed` with Git or `maintain` without Git. Document non-obvious decisions "
        "and local paths that help the next AI edit and test the code."), "",
        t("Antes de criar arquivos, confira as pastas existentes. Mantenha entradas e configuração na raiz. "
        "Agrupe módulos em pacotes por responsabilidade. Aninhe apenas subgrupos coesos. "
        "Veja a prévia com `baliza organize`. Um teste portátil aprovado pode aplicar e revalidar um grupo.",
        "Before creating files, inspect existing folders. Keep entry points and configuration at the root. "
        "Group modules by responsibility and nest cohesive subgroups. Preview with `baliza organize`. "
        "An approved portable test can apply and revalidate a group."), "",
    ]
    if project.skipped:
        lines += [t(f"**Leitura parcial**  {len(project.skipped)} arquivos ficaram fora da análise. Confira `scan --json`.",
                    f"**Partial analysis**  {len(project.skipped)} files were excluded. See `scan --json`."), ""]
    lines += [t("## Onde revisar o tamanho", "## Size review"), "",
              t(f"Aviso a partir de {WARNING} linhas. O teto é {LIMIT} linhas.",
                f"Warning at {WARNING} lines. The limit is {LIMIT} lines."), ""]
    if not pressure:
        lines += [t("Nenhuma fonte analisada atingiu o aviso.", "No analyzed source reached the warning threshold."), ""]
    for row in pressure[:30]:
        note = t("Acima do teto", "Above the limit") if row["lines"] > LIMIT else t("Aviso", "Warning")
        symbols = " " + t("Revise", "Review") + " " + sample(row["symbols"]) + "." if row["symbols"] else ""
        lines.append(f"- {note} · {_code(row['path'])} · {row['lines']} {t('linhas', 'lines')}.{symbols}")
    if len(pressure) > 30:
        lines.append(t(f"- Mais {len(pressure)-30} arquivos em `integrate --json`.",
                       f"- {len(pressure)-30} more files in `integrate --json`."))
    areas = Counter(_area(p) for p in paths)
    tests = {p for p in paths if _TEST.search(p)}
    uses = {p: {r["path"] for r in project.incoming[p] if r["path"] != p} for p in paths}
    ranked = sorted((p for p in paths if p not in tests),
                    key=lambda p: (-len(uses[p]-tests), -len(project.records[p]["symbols"]), p))
    shared = sorted((p for p in ranked if uses[p] or project.records[p]["routes"]
                     or any((p, s["name"]) in project.contracts for s in project.records[p]["symbols"])),
                    key=lambda p: (not bool(uses[p]&tests), -len(uses[p]-tests), p))
    if shared:
        lines += ["", t("## Responsabilidades observadas", "## Observed responsibilities"), "",
                  t("Até 12 referências. Prioridade para código com chamadas em testes e mais consumidores.",
                    "Up to 12 references, prioritized by test calls and number of consumers."),
                  t("Use `baliza review --file <arquivo>` para ver as evidências.",
                    "Use `baliza review --file <file>` to inspect the evidence."), "",
                  t("| Arquivo | Relação observada | Contrato ou teste |",
                    "| File | Observed relationship | Contract or test |"),
                  "| --- | --- | --- |"]
        for p in shared[:12]:
            info = (responsibilities.describe(project, p, language="en") if english
                    else responsibilities.describe(project, p))
            refs = (f"{r['path']}:{r['line']}" for r in info["evidence"]
                    if r["kind"] in {"contract", "caller_contract", "test"})
            lines.append(f"| {_code(p)} | {_code(info['summary'])} | {sample(refs, 2)} |")
    from .relations import edges
    connections = [edge for edge in edges(project) if edge["kind"] != "contract"]
    if connections:
        lines += ["", t("## Conexões entre componentes", "## Component connections"), "",
                  t("Evidências estáticas. Confirme os destinos e os bancos em execução.",
                    "Static evidence. Verify runtime destinations and database identity."), ""]
        for edge in connections[:12]:
            source = f"{edge['source']}:{edge['line']}"
            target = f"{edge['target']}:{edge['target_line']}"
            confidence = (t("Alta", "High") if edge["confidence"] == "high" else
                          t("Candidata", "Candidate"))
            lines.append(f"- {confidence} · {_code(edge['name'])} · {_code(source)} → {_code(target)}")
        if len(connections) > 12:
            lines.append(t("Use `baliza impact --portable` para conferir cada arquivo.",
                           "Use `baliza impact --portable` to inspect individual files."))
    findings = review.audit(project)
    if findings:
        lines += ["", t("## Organização", "## Organization"), "",
                  t(f"{len(findings)} pontos de revisão estática. Confira os novos com `baliza review --changed`.",
                    f"{len(findings)} static review findings. Check new findings with `baliza review --changed`."), ""]
        for row in findings[:8]:
            confidence = t("Alta", "High") if row["confidence"] == "high" else t("Média", "Medium")
            location = f"{row['path']}:{row['line']}"
            lines.append(f"- {confidence} · {_code(location)} · {_code(_finding_note(row, language))}")
    entry = {}
    for p in sorted(ranked,key=lambda p: p.endswith("/__init__.py") and not project.files[p].strip()):
        entry.setdefault(_area(p), p)
    lines += ["", t("## Por onde começar", "## Where to start"), "",
              t("A referência de cada pasta prioriza o arquivo com mais chamadores identificados.",
                "Each folder points to the file with the most identified callers."), "",
              t("| Pasta | Fontes | Referência | Símbolos encontrados |",
                "| Folder | Sources | Reference | Symbols found |"),
              "| --- | ---: | --- | --- |"]
    for area, count in areas.most_common(40):
        path = entry.get(area)
        names = [s["name"] for s in project.records[path]["symbols"]] if path else []
        lines.append(f"| {_code(area)} | {count} | {_code(path) if path else t('Testes', 'Tests')} | {sample(names)} |")
    if len(areas) > 40:
        lines += ["", t(f"As 40 maiores áreas aparecem aqui, de {len(areas)} identificadas.",
                         f"The 40 largest areas are shown, out of {len(areas)} identified.")]
    linked = [p for p in ranked if uses[p]]
    if linked:
        lines += ["", t("## Chamadas a conferir antes de editar", "## Calls to review before editing"), "",
                  t("Até 20 arquivos, por quantidade de chamadores distintos.",
                    "Up to 20 files, ranked by distinct callers."), "",
                  t("| Arquivo | Chamadores | Referências em testes |",
                    "| File | Callers | Test references |"),
                  "| --- | --- | --- |"]
        for p in linked[:20]:
            lines.append(f"| {_code(p)} | {sample(sorted(uses[p]-tests), 3)} | {sample(sorted(uses[p]&tests), 2)} |")
    if overview["routes"]:
        lines += ["", t("## Rotas identificadas", "## Identified routes"), ""]
        for route in overview["routes"][:40]:
            lines.append(f"- {_code(route['method']+' '+route['route'])} {t('em', 'in')} {_code(route['path'])}, {t('linha', 'line')} {route['line']}")
        if len(overview["routes"]) > 40:
            lines += ["", t("Consulte todas as rotas com `scan --json`.", "See all routes with `scan --json`.")]
    if project.contract_refs:
        lines += ["", t("## Referências de contratos", "## Contract references"), ""]
        for path, number, ref, _ in sorted(project.contract_refs, key=lambda r: (r[0], r[1], r[2]["name"]))[:30]:
            binding = f"{ref['path']}:{ref['line']}"
            lines.append(f"- {_code(ref['name'])} · {_code(binding)} → {_code(f'{path}:{number}')}")
    body = ("\n".join(lines).rstrip() + "\n").encode()
    return f"{_MARKER}{sha256(body).hexdigest()} -->\n".encode() + body
