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
    fmt.add_argument("--format", choices=("json","text"), help="json for integration or text for reading")
    fmt.add_argument("--json", action="store_const", const="json", dest="format")

def target_options(parser):
    parser.add_argument("file")
    parser.add_argument("--portable",action="store_true",default=argparse.SUPPRESS,
                        help="query the multilingual index")
    target=parser.add_mutually_exclusive_group()
    target.add_argument("--line",type=int,help="source line, starting at 1")
    target.add_argument("--symbol",help="function name or literal action")
    parser.add_argument("--session",help="show only new text within the same session")
    parser.add_argument("--full",action="store_true",help="show full context even if previously displayed")
    output_options(parser)


def main(argv=None):
    p=argparse.ArgumentParser(prog="baliza", description="Query multilingual projects and validate Python module contracts.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--root",type=Path,default=Path("."))
    p.add_argument("--portable", action="store_true", help="multilingual static analysis without a Python manifest")
    s=p.add_subparsers(dest="cmd",required=True)
    scan=s.add_parser("scan",help="identify languages, frameworks, and routes without running the project")
    scan.add_argument("--limit",type=int,default=5)
    output_options(scan)
    plan=s.add_parser("plan",help="prioritize maintenance or trace a proposed change with local evidence")
    plan.add_argument("task",nargs="?",default="",help="short task description in the person's language")
    plan.add_argument("--term",action="append",default=[],help="additional code term or synonym, repeatable")
    plan.add_argument("--file",action="append",default=[],help="explicit source anchor, repeatable")
    plan.add_argument("--scope",help="proposed partition key to check in defaults and literal SQL")
    plan.add_argument("--limit",type=int,default=3,help="maximum per section, 1 to 20")
    plan.add_argument("--session",help="return only new text for an explicit session")
    plan.add_argument("--full",action="store_true",help="bypass query memory")
    output_options(plan)
    decision=s.add_parser("decision",help="recall architecture decisions or prepare an explicit rationale")
    decision.add_argument("--file",action="append",default=[],help="indexed source, repeatable")
    decision.add_argument("--title",help="confirmed decision in the requested language")
    decision.add_argument("--why",help="confirmed rationale in the requested language")
    decision.add_argument("--supersedes",help="identifier of a previous decision")
    decision.add_argument("--history",action="store_true",help="include superseded records")
    decision.add_argument("--apply",action="store_true",help="create a new record in an integrated project")
    decision.add_argument("--limit",type=int,default=3)
    output_options(decision)
    review=s.add_parser("review",help="review duplication and responsibilities across languages")
    review.add_argument("--file",metavar="FILE",help="include file evidence and filter findings")
    review.add_argument("--limit",type=int,default=5)
    review.add_argument("--changed",action="store_true",help="only new findings in the Git diff")
    review.add_argument("--base",default="HEAD")
    output_options(review)
    organize=s.add_parser("organize",help="group related sources in verified folders")
    organize.add_argument("--apply",action="store_true")
    organize.add_argument("--changed",action="store_true")
    organize.add_argument("--base",default="HEAD")
    organize.add_argument("--verify",nargs=argparse.REMAINDER)
    maintain=s.add_parser("maintain",help="local links and decisions to document in code")
    maintain.add_argument("--file",metavar="FILE")
    maintain.add_argument("--changed",action="store_true")
    maintain.add_argument("--base",default="HEAD")
    maintain.add_argument("--limit",type=int,default=3)
    maintain.add_argument("--keys",action="store_true",help="include keys for dismiss")
    maintain.add_argument("--apply",action="store_true",help="synchronize integration-managed paths")
    maintain.add_argument("--preview",action="store_true",help="preview path updates")
    maintain.add_argument("--remove",action="store_true",help="remove only intact path notes")
    maintain.add_argument("--language",choices=("pt","en"),default="en")
    output_options(maintain)
    for name,desc in (("debt","compare metrics with the Git base"),
                      ("scenarios","locate conditions and associated tests"),
                      ("mutate","plan mutations targeting changed comparisons")):
        cmd=s.add_parser(name,help=desc)
        cmd.add_argument("--base",default="HEAD")
        cmd.add_argument("--limit",type=int,default=5)
        if name!="debt":
            cmd.add_argument("--file",metavar="FILE")
            cmd.add_argument("--symbol",metavar="FUNCTION")
        if name=="scenarios":
            cmd.add_argument("--changed",action="store_true")
        if name=="mutate":
            cmd.add_argument("--run",action="store_true",help="run trusted tests in temporary copies")
            cmd.add_argument("--timeout",type=int,default=30,help="total time budget in seconds")
        output_options(cmd)
    mute=s.add_parser("dismiss",help="dismiss a suggestion for this session while evidence remains unchanged")
    mute.add_argument("--session")
    mute.add_argument("--key",required=True,help="review or scenarios identifier")
    mute.add_argument("--base",help="installation default or HEAD")
    mute.add_argument("--undo",action="store_true")
    sync=s.add_parser("sync",help="check or update only the map of an integrated project")
    sync.add_argument("--apply",action="store_true",help="update the map and preserve the batch receipt")
    output_options(sync)
    c=s.add_parser("check", help="validate without changing code")
    c.add_argument("--base",default="HEAD")
    c.add_argument("--all",action="store_true")
    c.add_argument("--test-status",action="store_true",help="include test evidence without running tests")
    c.add_argument("--require-boundaries",action="store_true",help="require at least two declared modules")
    c.add_argument("--concentration",action="store_true",help="non-blocking logic concentration experiment")
    c.add_argument("--protections",action="store_true",help="suggest recurring validation in changes from the Git base")
    c.add_argument("--performance",action="store_true",help="suggest a filtered query when a change introduces excessive searching")
    c.add_argument("--editing",action="store_true",help=argparse.SUPPRESS)
    output_options(c)
    t=s.add_parser("test",help="run the declared Python suite only when explicitly requested")
    t.add_argument("--run",action="store_true",required=True)
    t.add_argument("--reuse",action="store_true",help="in portable mode, reuse identical approval")
    t.add_argument("--timeout",type=int,default=120,choices=range(1,301),metavar="SECONDS")
    t.add_argument("command",nargs=argparse.REMAINDER,help="only with --portable, pass -- followed by the test command")
    m=s.add_parser("map");m.add_argument("module")
    target_options(s.add_parser("explain",help="locate rules, calls, and tests"))
    impact_parser=s.add_parser("impact",help="locate dependencies, consumers, tables, and tests")
    impact_parser.add_argument("--limit",type=int,default=5,help="maximum per category")
    target_options(impact_parser)
    h=s.add_parser("health",help="on-demand, non-blocking static diagnostics")
    h.add_argument("--base",default="HEAD")
    h.add_argument("--limit",type=int,default=10,help="maximum items per category")
    h.add_argument("--tests",action="store_true",help="potential test gaps without running tests")
    h.add_argument("--changed",action="store_true",help="restrict to changes from the Git base")
    output_options(h)
    module=s.add_parser("module",help="prepare modules and their maps")
    create=module.add_subparsers(dest="operation",required=True).add_parser("create")
    create.add_argument("name")
    create.add_argument("--responsibility",required=True)
    create.add_argument("--public",action="append",required=True,help="public symbol; repeatable")
    create.add_argument("--tests",action="append",required=True,help="existing test path; repeatable")
    create.add_argument("--depends",action="append",default=[],help="module dependency; repeatable")
    create.add_argument("--caveat",default="")
    mode=create.add_mutually_exclusive_group()
    mode.add_argument("--dry-run",action="store_true",help="show preview (default)")
    mode.add_argument("--apply",action="store_true",help="write declaration and maps")
    output_options(create)
    m=s.add_parser("headers");m.add_argument("--write",action="store_true")
    pref=s.add_parser("preference",aliases=["preferencia"],help="ask or recall this project's integration choice")
    choice=pref.add_mutually_exclusive_group()
    choice.add_argument("--answer","--resposta",metavar="TEXT",help="save the user's literal response")
    choice.add_argument("--reset",action="store_true",help="forget the response so the question can be asked again")
    pref.add_argument("--apply",action="store_true",help="record the first decision and create the map if affirmative")
    output_options(pref)
    integrate=s.add_parser("integrate",aliases=["integrar"],help="plan the map, documentation, and function extraction")
    mode=integrate.add_mutually_exclusive_group()
    mode.add_argument("--apply",action="store_true",help="write the previewed changes")
    mode.add_argument("--dry-run",action="store_true",help="plan only (default)")
    integrate.add_argument("--annotate",metavar="FILE",action="append",default=[],
                           help="document in source code (repeatable)")
    integrate.add_argument("--extract",nargs=3,action="append",default=[],
                           metavar=("SOURCE","FUNCTION","DESTINATION"),help="extract an independent function (repeatable)")
    integrate.add_argument("--diff",action="store_true",help="show proposed changes")
    integrate.add_argument("--language",choices=("pt","en"),default=None,
                           help="language for the generated map and code annotations")
    integrate.add_argument("--undo",action="store_true",help="undo the last intact application")
    integrate.add_argument("--auto",action="store_true",
                           help="plan by impact; with --apply, run detected project validations")
    integrate.add_argument("--expect",metavar="ID",help="accept only the plan specified by the agent")
    integrate.add_argument("--verify",nargs=argparse.REMAINDER,metavar="COMMAND",
                           help="last argument: validation command after writing; undo on failure")
    output_options(integrate)
    for cmd,help_text in (("install","install"),("uninstall","remove"),("doctor","diagnose")):
        phase=s.add_parser(cmd,help=f"{help_text} local hooks or the user CLI on Windows")
        phase.add_argument("--user",action="store_true",
                           help="CLI, PATH, and global plugins for detected Windows clients")
        phase.add_argument("--agent",choices=("codex",),default="codex")
        if cmd!="doctor":
            opt=phase.add_mutually_exclusive_group()
            opt.add_argument("--apply",action="store_true")
            opt.add_argument("--dry-run",action="store_true",help="plan only (default)")
    b=s.add_parser("bundle",help="prepare a local integration bundle without activating it")
    b.add_argument("--agent",choices=("harness","opencode","claude","zcode","kimi","generic"),required=True)
    b.add_argument("--output",type=Path,required=True)
    demo=s.add_parser("demo",help="create and prepare a disposable checkout for testing")
    demo.add_argument("--agent",choices=("codex","harness","opencode"),default="codex")
    a=p.parse_args(argv)
    try:
        if a.cmd=="plan":
            from .planning import report
            return report(a)
        if a.cmd=="decision":
            from .decisions import report
            return report(a)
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
            result=sync_map(Project(a.root,persist=False,allow_empty=True),apply=a.apply)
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
                    raise ValueError("use --user separately from project configuration")
                if not Path(__file__).with_name("user_install.py").is_file():
                    raise ValueError("run --user from the complete Baliza distribution")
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
            raise ValueError("an external command requires --portable test --run -- <command>")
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
                print("Files updated" if a.apply else "Preview (use --apply to write)")
                print(result["diff"])
                if result["pending_exports"]:
                    print("Implementation pending for", ", ".join(result["pending_exports"]))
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
                if text!=out and (a.write or not man.header_matches(text, module)):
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
                       "note":"Declare at least two modules with distinct responsibilities."})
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
            print(f"baliza {__version__} · manifest sha256:{man.sha256}")
            if count<2:
                print(f"Coverage: {count} module(s); there are no module boundaries to verify.")
            if not fs:
                print("Architecture: applicable checks found no issues."
                      if count<2 else "Architecture: OK, no issues.")
            if tests:
                print("Tests:",tests["tests"]["status"])
                print("Python files analyzed:",", ".join(sorted(analyzed)) or "none")
                inputs=coverage["test_inputs"]
                print("Files affecting the evidence:",", ".join(inputs) if inputs else "unavailable")
                print("Coverage of individual behaviors was not measured.")
            severity_labels = {"aviso": "warning", "erro": "error", "dívida": "debt"}
            for f in fs:
                print(f"{severity_labels.get(f['severity'], f['severity']).upper()} [{f['rule']}] {f['path']}: {f['note']}")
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
