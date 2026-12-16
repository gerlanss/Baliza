"""CLI: keep native tools and agent adapters pointed at the same verifier."""
import argparse
import json
from pathlib import Path
import sys
from . import __version__
from .manifest import load, with_header
from .git_scope import scope
from .rules import check

def output_options(parser):
    fmt = parser.add_mutually_exclusive_group()
    fmt.add_argument("--format", choices=("json","text"), help="json para integração ou text para leitura")
    fmt.add_argument("--json", action="store_const", const="json", dest="format")

def target_options(parser):
    parser.add_argument("file")
    parser.add_argument("--portable",action="store_true",default=argparse.SUPPRESS,
                        help="consultar o índice multilíngue")
    target=parser.add_mutually_exclusive_group()
    target.add_argument("--line",type=int,help="linha do trecho, a partir de 1")
    target.add_argument("--symbol",help="nome da função ou ação literal")
    parser.add_argument("--session",help="na mesma sessão, mostrar só novidades em texto")
    parser.add_argument("--full",action="store_true",help="mostrar o contexto completo, mesmo se já exibido")
    output_options(parser)


def main(argv=None):
    p=argparse.ArgumentParser(prog="baliza", description="Consulte projetos em várias linguagens e valide contratos de módulos Python.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--root",type=Path,default=Path("."))
    p.add_argument("--portable", action="store_true", help="análise estática multilíngue, sem exigir um manifesto Python")
    s=p.add_subparsers(dest="cmd",required=True)
    scan=s.add_parser("scan",help="identifica linguagens, frameworks e rotas sem executar o projeto")
    scan.add_argument("--limit",type=int,default=5)
    output_options(scan)
    review=s.add_parser("review",help="avalia duplicações e responsabilidades em várias linguagens")
    review.add_argument("--file",metavar="ARQUIVO",help="incluir evidências do arquivo e filtrar os achados")
    review.add_argument("--limit",type=int,default=5)
    review.add_argument("--changed",action="store_true",help="somente novos achados na diferença com o Git")
    review.add_argument("--base",default="HEAD")
    output_options(review)
    organize=s.add_parser("organize",help="agrupar fontes relacionadas em pastas verificadas")
    organize.add_argument("--apply",action="store_true")
    organize.add_argument("--changed",action="store_true")
    organize.add_argument("--base",default="HEAD")
    organize.add_argument("--verify",nargs=argparse.REMAINDER)
    maintain=s.add_parser("maintain",help="atalhos locais e decisões para documentar no código")
    maintain.add_argument("--file",metavar="ARQUIVO")
    maintain.add_argument("--changed",action="store_true")
    maintain.add_argument("--base",default="HEAD")
    maintain.add_argument("--limit",type=int,default=3)
    maintain.add_argument("--keys",action="store_true",help="incluir chaves para dismiss")
    maintain.add_argument("--apply",action="store_true",help="sincronizar os caminhos gerenciados da integração")
    maintain.add_argument("--preview",action="store_true",help="prever as atualizações de caminhos")
    maintain.add_argument("--remove",action="store_true",help="remover apenas as notas de caminhos íntegras")
    maintain.add_argument("--language",choices=("pt","en"),default="pt")
    output_options(maintain)
    for name,desc in (("debt","compara indicadores com a base Git"),
                      ("scenarios","localiza condições e testes associados"),
                      ("mutate","planeja mutações dirigidas a comparações alteradas")):
        cmd=s.add_parser(name,help=desc)
        cmd.add_argument("--base",default="HEAD")
        cmd.add_argument("--limit",type=int,default=5)
        if name!="debt":
            cmd.add_argument("--file",metavar="ARQUIVO")
            cmd.add_argument("--symbol",metavar="FUNÇÃO")
        if name=="scenarios":
            cmd.add_argument("--changed",action="store_true")
        if name=="mutate":
            cmd.add_argument("--run",action="store_true",help="executar testes confiáveis em cópias temporárias")
            cmd.add_argument("--timeout",type=int,default=30,help="orçamento total em segundos")
        output_options(cmd)
    mute=s.add_parser("dismiss",help="dispensa uma sugestão nesta sessão enquanto a evidência for a mesma")
    mute.add_argument("--session")
    mute.add_argument("--key",required=True,help="identificador de review ou scenarios")
    mute.add_argument("--base",help="padrão da instalação ou HEAD")
    mute.add_argument("--undo",action="store_true")
    sync=s.add_parser("sync",help="confere ou atualiza só o mapa de um projeto integrado")
    sync.add_argument("--apply",action="store_true",help="atualizar o mapa e preservar o recibo do lote")
    output_options(sync)
    c=s.add_parser("check", help="valida sem alterar o código")
    c.add_argument("--base",default="HEAD")
    c.add_argument("--all",action="store_true")
    c.add_argument("--test-status",action="store_true",help="inclui evidência de testes sem executá-los")
    c.add_argument("--require-boundaries",action="store_true",help="exige ao menos dois módulos declarados")
    c.add_argument("--concentration",action="store_true",help="experimento de concentração de lógica, sem bloqueio")
    c.add_argument("--protections",action="store_true",help="sugere uma validação recorrente na diferença com a base Git")
    c.add_argument("--performance",action="store_true",help="sugere uma consulta filtrada se a mudança introduzir busca excessiva")
    c.add_argument("--editing",action="store_true",help=argparse.SUPPRESS)
    output_options(c)
    t=s.add_parser("test",help="executa a suíte Python declarada somente por pedido explícito")
    t.add_argument("--run",action="store_true",required=True)
    t.add_argument("--reuse",action="store_true",help="em modo portátil, reaproveitar aprovação idêntica")
    t.add_argument("--timeout",type=int,default=120,choices=range(1,301),metavar="SEGUNDOS")
    t.add_argument("command",nargs=argparse.REMAINDER,help="somente em --portable, informe -- seguido do comando de teste")
    m=s.add_parser("map");m.add_argument("module")
    target_options(s.add_parser("explain",help="localiza regras, chamadas e testes"))
    impact_parser=s.add_parser("impact",help="localiza dependências, consumidores, tabelas e testes")
    impact_parser.add_argument("--limit",type=int,default=5,help="máximo por categoria")
    target_options(impact_parser)
    h=s.add_parser("health",help="diagnóstico estático sob demanda, sem bloquear")
    h.add_argument("--base",default="HEAD")
    h.add_argument("--limit",type=int,default=10,help="máximo de itens por categoria")
    h.add_argument("--tests",action="store_true",help="possíveis lacunas de testes, sem executá-los")
    h.add_argument("--changed",action="store_true",help="restringir às mudanças em relação à base Git")
    output_options(h)
    module=s.add_parser("module",help="prepara módulos e os respectivos mapas")
    create=module.add_subparsers(dest="operation",required=True).add_parser("create")
    create.add_argument("name")
    create.add_argument("--responsibility",required=True)
    create.add_argument("--public",action="append",required=True,help="símbolo público, repetível")
    create.add_argument("--tests",action="append",required=True,help="caminho de testes existentes, repetível")
    create.add_argument("--depends",action="append",default=[],help="módulo do qual depende, repetível")
    create.add_argument("--caveat",default="")
    mode=create.add_mutually_exclusive_group()
    mode.add_argument("--dry-run",action="store_true",help="mostrar a prévia (padrão)")
    mode.add_argument("--apply",action="store_true",help="gravar a declaração e os mapas")
    output_options(create)
    m=s.add_parser("headers");m.add_argument("--write",action="store_true")
    pref=s.add_parser("preference",aliases=["preferencia"],help="perguntar ou lembrar a escolha de integração neste projeto")
    choice=pref.add_mutually_exclusive_group()
    choice.add_argument("--answer","--resposta",metavar="TEXTO",help="guardar a resposta literal do usuário")
    choice.add_argument("--reset",action="store_true",help="esquecer a resposta para voltar a perguntar")
    pref.add_argument("--apply",action="store_true",help="registrar a primeira decisão e criar o mapa se afirmativa")
    output_options(pref)
    integrate=s.add_parser("integrate",aliases=["integrar"],help="planeja o mapa, a documentação e a divisão de funções")
    mode=integrate.add_mutually_exclusive_group()
    mode.add_argument("--apply",action="store_true",help="gravar as mudanças da prévia")
    mode.add_argument("--dry-run",action="store_true",help="somente planejar (padrão)")
    integrate.add_argument("--annotate",metavar="ARQUIVO",action="append",default=[],
                           help="documentar no próprio código (repetível)")
    integrate.add_argument("--extract",nargs=3,action="append",default=[],
                           metavar=("ORIGEM","FUNÇÃO","DESTINO"),help="separar uma função independente (repetível)")
    integrate.add_argument("--diff",action="store_true",help="mostrar as alterações propostas")
    integrate.add_argument("--undo",action="store_true",help="reverter a última aplicação intacta")
    integrate.add_argument("--auto",action="store_true",
                           help="planejar por impacto. Com --apply executa as validações detectadas no projeto")
    integrate.add_argument("--expect",metavar="ID",help="aceitar somente o plano indicado pelo agente")
    integrate.add_argument("--verify",nargs=argparse.REMAINDER,metavar="COMANDO",
                           help="por último, comando de validação após gravar. Reverte se falhar")
    output_options(integrate)
    for cmd,help_text in (("install","instalação"),("uninstall","remoção"),("doctor","diagnóstico")):
        phase=s.add_parser(cmd,help=f"{help_text} local dos hooks ou da CLI do usuário no Windows")
        phase.add_argument("--user",action="store_true",
                           help="CLI, PATH e plugins globais dos clientes detectados no Windows")
        phase.add_argument("--agent",choices=("codex",),default="codex")
        if cmd!="doctor":
            opt=phase.add_mutually_exclusive_group()
            opt.add_argument("--apply",action="store_true")
            opt.add_argument("--dry-run",action="store_true",help="somente planejar (padrão)")
    b=s.add_parser("bundle",help="prepara pacote local de integração sem ativá-lo")
    b.add_argument("--agent",choices=("harness","opencode","claude","zcode","kimi","generic"),required=True)
    b.add_argument("--output",type=Path,required=True)
    demo=s.add_parser("demo",help="cria e prepara um checkout descartável para testar")
    demo.add_argument("--agent",choices=("codex","harness","opencode"),default="codex")
    a=p.parse_args(argv)
    try:
        if a.cmd=="dismiss":
            from .advice import dismiss
            return dismiss(a)
        if a.cmd=="debt":
            from .debt import report
            return report(a)
        if a.cmd=="scenarios":
            from .advice import report
            return report(a)
        if a.cmd=="mutate":
            from .mutation import report
            return report(a)
        if a.cmd=="sync":
            from .map_sync import sync as sync_map
            from .portable import Project
            result=sync_map(Project(a.root,persist=False),apply=a.apply)
            print(result["status"] if a.format=="text" else json.dumps(result))
            return 0 if result["status"] in {"current","updated","stale"} else 2
        if a.cmd=="organize":
            from .organize import report
            return report(a)
        if a.cmd=="maintain":
            from .maintenance import report
            return report(a)
        if a.cmd=="review":
            from .portable import Project
            from .review import report
            return report(Project(a.root,persist=False),a)
        if a.cmd in {"preference","preferencia"}:
            from .preference import update, emit
            if a.apply:
                from .onboarding import decide
                result=decide(a.root.resolve(),a.answer)
            else:
                result=update(a.root.resolve(),answer=a.answer,reset=a.reset)
            return emit(result,text=a.format=="text")
        if a.cmd in {"integrate","integrar"}:
            from .integration import run
            return run(a)
        if a.cmd in {"install","uninstall","doctor"}:
            if a.user:
                if a.portable or a.root!=Path("."):
                    raise ValueError("use --user separadamente da configuração de um projeto")
                if not Path(__file__).with_name("user_install.py").is_file():
                    raise ValueError("execute --user a partir da distribuição completa da Baliza")
                from .user_install import windows
                result=windows(a.cmd,getattr(a,"apply",False))
                print(json.dumps(result,ensure_ascii=True,indent=2))
                if a.cmd=="doctor" and not result["ok"]:
                    return 1
                return 0
            from .install import install, inspect, read_state, remove
            root=a.root.resolve()
            if a.cmd=="doctor":
                info=inspect(root,read_state(root))
                print(json.dumps(info,ensure_ascii=True,indent=2))
                return 1 if not info["installed"] or info["changed_files"] or info["hook_mismatch"] else 0
            result=install(root,a.apply,portable=a.portable) if a.cmd=="install" else remove(root,a.apply)
            print(json.dumps(result,ensure_ascii=True,indent=2))
            return 0
        if a.cmd=="bundle":
            from .bundle import prepare
            print(json.dumps(prepare(a.root.resolve(),a.agent,a.output,portable=a.portable),ensure_ascii=True,indent=2))
            return 0
        if a.cmd=="demo":
            from .demo import create
            print(json.dumps(create(a.agent),ensure_ascii=True,indent=2))
            return 0
        if a.cmd=="scan" or a.portable or (a.cmd in {"explain","impact"} and not a.file.endswith(".py")):
            from .portable_cli import run
            return run(a)
        if a.cmd=="test" and (a.command or a.reuse):
            raise ValueError("um comando externo requer --portable test --run -- <comando>")
        man=load(a.root)
        if a.cmd=="test":
            from .test_gate import run_tests
            from .note_sync import automatic
            automatic(man.workspace)
            result=run_tests(man,a.timeout)
            print(json.dumps(result,ensure_ascii=True))
            return {"aprovado":0,"falhou":1,"nao_verificado":2}[result["status"]]
        if a.cmd=="map":
            print(man.header(man.modules[a.module]));return 0
        if a.cmd=="health":
            from .health import health, render
            from .index import collect
            data=health(man,collect(man,persist=True),base=a.base,limit=a.limit,
                        tests=a.tests,changed_only=a.changed)
            print(json.dumps(data,indent=2) if a.format=="json" else render(data))
            return 0
        if a.cmd in {"explain","impact"}:
            if a.cmd=="explain":
                from .explain import explain, render
                data=explain(man,a.file,line=a.line,symbol=a.symbol)
            else:
                from .impact import impact, render
                from .index import collect
                data=impact(man,collect(man,persist=True),a.file,line=a.line,symbol=a.symbol,limit=a.limit)
            if a.format=="json":
                print(json.dumps(data,indent=2))
            else:
                from .memory import delta
                message=render(data,full=True) if a.full and a.cmd=="explain" else render(data)
                if not a.full:
                    message=delta(man,a,message)
                if message:
                    print(message)
            return 0
        if a.cmd=="module":
            from .modules import create as create_module
            result=create_module(man,a.name,responsibility=a.responsibility,public=a.public,
                                 tests=a.tests,depends=a.depends,caveat=a.caveat,apply=a.apply)
            if a.format=="text":
                print("Arquivos atualizados" if a.apply else "Prévia (use --apply para gravar)")
                print(result["diff"])
                if result["pending_exports"]:
                    print("Implementação pendente de", ", ".join(result["pending_exports"]))
            else:
                print(json.dumps(result,indent=2))
            return 0
        if a.cmd=="headers":
            stale=[]
            for module in man.modules.values():
                path=man.path(module.entry)
                blob=path.read_bytes()
                codec="utf-8-sig" if blob.startswith(b"\xef\xbb\xbf") else "utf-8"
                text=blob.decode(codec).replace("\r\n","\n")
                out=with_header(text,man.header(module))
                if text!=out:
                    stale.append(module.entry)
                    if a.write:
                        path.write_text(out,encoding=codec,newline="\r\n" if b"\r\n" in blob else "\n")
            print(json.dumps({"stale":stale,"written":bool(a.write)},ensure_ascii=True))
            return 1 if stale and not a.write else 0
        paths,reference=scope(man.workspace,a.base,a.all)
        analyzed=set()
        options=dict(concentration=a.concentration,analyzed=analyzed)
        if a.editing and not (a.all or a.test_status or a.require_boundaries):
            from .index import collect, local_cache
            with local_cache(man,defer=True) as cache:
                index=collect(man,cache=cache)
                fs=check(man,paths,reference,cache=cache,context=index,**options)
        else:
            context=None
            if (a.protections or a.performance) and reference:
                from .index import collect
                context=collect(man)
            fs=check(man,paths,reference,a.all,context=context,protections=a.protections,
                     performance=a.performance,**options)
        count=len(man.modules)
        if a.editing and (man.workspace/".baliza/integration/last.json").is_file() and not fs:
            from .review import project_hint
            fs.extend(project_hint(man.workspace, paths, reference))
        if a.require_boundaries and count<2:
            fs.append({"severity":"erro","rule":"fronteiras_nao_declaradas","path":"architecture.json",
                       "note":"Declare pelo menos dois módulos com responsabilidades distintas."})
        ok=not any(f["severity"]=="erro" for f in fs)
        unmapped=sorted({f["path"] for f in fs if f["rule"]=="fora_do_manifesto"})
        coverage={"unmapped_files":unmapped,"mode":"com_fronteiras" if count>=2 else "sem_fronteiras",
                  "declared_modules":count,"source_scope":"entire_project" if a.all else "changed_files"}
        tests={}
        if a.test_status:
            from .test_gate import test_status
            tests={"tests":test_status(man,coverage=coverage)}
            coverage.update(analyzed_files=sorted(analyzed),behavior_coverage="nao_medida")
            if not fs and tests["tests"]["status"]=="aprovado":
                from .advice import integrated_validation
                if suggestions:=integrated_validation(man.workspace,paths,reference):
                    tests["suggestions"]=suggestions
        if a.format == "text":
            print(f"baliza {__version__} · manifesto sha256:{man.sha256}")
            if count<2:
                print(f"Cobertura: {count} módulo(s); não há fronteiras entre módulos para verificar.")
            if not fs:
                print("Arquitetura: verificações aplicáveis sem apontamentos."
                      if count<2 else "Arquitetura: OK, nenhum apontamento.")
            if tests:
                print("Testes:",tests["tests"]["status"])
                print("Arquivos Python analisados:",", ".join(sorted(analyzed)) or "nenhum")
                inputs=coverage["test_inputs"]
                print("Arquivos que afetam a evidência:",", ".join(inputs) if inputs else "indisponível")
                print("A cobertura de comportamentos individuais não foi medida.")
            for f in fs:
                print(f"{f['severity'].upper()} [{f['rule']}] {f['path']}: {f['note']}")
        else:
            print(json.dumps({"ok":ok,"status":("violacao" if not ok else "sem_fronteiras" if count<2 else "aprovado_parcial" if unmapped else "aprovado"),"checker_version":__version__,"manifest_sha256":man.sha256,"coverage":coverage,"findings":fs,**tests},ensure_ascii=True,indent=2))
        return 0 if ok else 1
    except (OSError,ValueError,KeyError,TypeError) as e:
        print(json.dumps({"ok":False,"status":"nao_verificado","error":str(e)},ensure_ascii=True),file=sys.stderr)
        return 2

if __name__=="__main__":
    # An unrepresentable preview must not turn a successful write into an error.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    raise SystemExit(main())
