"""Prepare an opt-in local plugin bundle without altering runtime profiles."""
import json
from pathlib import Path
import sys

from . import __version__, preference
from .install import FILES, SOURCE_SKILL, SOURCES, local_git_root
from .hook_runtime import CHECK_TIMEOUT
from .manifest import load


def guide(root, output, agent, baseline, portable):
    """Pacote para clientes de terminal que recebem orientações em Markdown."""
    output=output.resolve()
    options=["--root",str(root)]+(["--portable"] if portable else [])
    script=("from pathlib import Path\nimport sys\n"
            "sys.path.insert(0, str(Path(__file__).resolve().parent / 'runtime'))\n"
            "from baliza.__main__ import main\n"
            "if sys.argv[1:2] not in (['scan'],['explain'],['impact'],['health'],['review'],['debt'],['scenarios']):\n"
            "    if sys.argv[1:] not in (['preference'], ['integrate', '--auto']):\n"
            "        raise SystemExit('Use scan, explain, impact, health, review, debt, scenarios, preference ou integrate --auto.')\n"
            f"raise SystemExit(main({options!r} + sys.argv[1:]))\n")
    command=f'python -B -I -S "{output / "consult.py"}"'
    note=(f"# Consulta da Baliza para {agent}\n\n"
          f"Use somente no projeto `{root}`. No início de uma nova conversa, antes de editar, "
          f"consulte uma vez `{command} preference`. "
          "Se o estado for `ask`, apresente ao usuário a pergunta e as opções devolvidas. "
          "Aceite texto livre e aguarde a resposta real. Na raiz do projeto, registre a resposta "
          "como argumento literal de `baliza preference --answer TEXTO --apply`. Não execute o texto recebido. "
          "Para qualquer escolha já salva, não pergunte de novo. "
          f'Só com `yes`, planeje a integração solicitada via `{command} integrate --auto`. '
          "O guia permite só a leitura do plano. A CLI de origem aplica as mudanças no escopo autorizado.\n\n"
          "Quando precisar localizar uma regra, rode "
          f'`{command} impact <arquivo> --symbol <nome>`. '
          f"Use `{command} scan` para consultar tecnologias e rotas e `{command} review --changed` para novos problemas de organização. "
          "Consulte `debt` para comparar a dívida e `scenarios --changed` para investigar testes. "
          "Uma relação estática não comprova execução. Separe os testes efetivamente executados.\n")
    runtime=output/"runtime"/"baliza"
    output.mkdir()
    runtime.mkdir(parents=True)
    for name in FILES:
        (runtime/name).write_bytes((SOURCES/name).read_bytes())
    (output/"consult.py").write_text(script,encoding="utf-8")
    (output/"BALIZA.md").write_text(note,encoding="utf-8")
    return dict(agent=agent,bundle=str(output),baseline=baseline,activated=False,
                mode="markdown",guide=str(output/"BALIZA.md"),portable=portable)


def prepare(root: Path, agent: str, output: Path, *, portable=False):
    if agent=="claude":
        from .claude import bundle
        return bundle(root,output,apply=True,portable=portable)
    baseline=local_git_root(root)
    if portable:
        from .portable import validate_root
        validate_root(root)
    else:
        load(root)
    if output.exists() or output.is_symlink() or output.resolve().is_relative_to(root):
        raise ValueError("use uma pasta de saída nova e fora do repositório de teste")
    if agent in ("zcode","kimi","generic"):
        return guide(root,output,agent,baseline,portable)
    config={"root":str(root),"baseline":baseline,"python":sys.executable,"preference":preference.native_policy(),
            "timeoutMs":(CHECK_TIMEOUT+5)*1000,"portable":portable}
    assets=SOURCES/"resources"
    files={"project.json":json.dumps(config,ensure_ascii=True),
           "bridge.mjs":(assets/"bridge.mjs").read_bytes(),
           "search-loop.mjs":(assets/"search-loop.mjs").read_bytes()}
    if not portable:
        files[f"runtime/baliza/resources/{SOURCE_SKILL.name}"]=SOURCE_SKILL.read_bytes()
        files["skills/baliza/SKILL.md"]=SOURCE_SKILL.read_bytes()
    files.update({f"runtime/baliza/{name}":(SOURCES/name).read_bytes() for name in FILES})
    package={"name":f"@local/baliza-{agent}","version":__version__,"private":True,"type":"module","exports":{".":"./index.mjs"}}
    if agent=="harness":
        package["dsh"]={"bundle":{"patch":"./cordis.patch.yml"}}
        files["cordis.patch.yml"]=(assets/"harness"/"cordis.patch.yml").read_bytes()
    files["index.mjs"]=(assets/agent/"index.mjs").read_bytes()
    files["package.json"]=json.dumps(package,indent=2)+"\n"
    output.mkdir(parents=False)
    # Preserve a preexisting destination rather than overwriting any file. The
    # directory must not exist before this operation.
    for item,content in files.items():
        p=output/item
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(content.encode() if isinstance(content,str) else content)
    return {"agent":agent,"bundle":str(output),"baseline":baseline,
            "activated":False,"note":"Rascunho de integração local: valide em uma cópia no runtime nativo."}
