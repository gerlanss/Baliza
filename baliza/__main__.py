"""CLI: keep native tools and agent adapters pointed at the same verifier."""
import argparse
import json
from pathlib import Path
import sys
from . import __version__
from .manifest import load, with_header
from .git_scope import scope
from .rules import check

def main(argv=None):
    p=argparse.ArgumentParser(prog="baliza", description="Valide os limites e contratos dos módulos Python.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--root",type=Path,default=Path("."))
    s=p.add_subparsers(dest="cmd",required=True)
    c=s.add_parser("check", help="valida sem alterar o código")
    c.add_argument("--base",default="HEAD")
    c.add_argument("--all",action="store_true")
    format_opt=c.add_mutually_exclusive_group()
    format_opt.add_argument("--format",choices=("json","text"),default="json",help="json para CI/hooks; text para leitura no terminal")
    format_opt.add_argument("--json",action="store_const",const="json",dest="format",help="saída explícita para CI/hooks")
    m=s.add_parser("map");m.add_argument("module")
    e=s.add_parser("explain",help="localiza o contrato de um arquivo existente")
    e.add_argument("file")
    m=s.add_parser("headers");m.add_argument("--write",action="store_true")
    for cmd in ("install","uninstall","doctor"):
        phase=s.add_parser(cmd)
        phase.add_argument("--agent",choices=("codex",),default="codex")
        if cmd!="doctor":
            opt=phase.add_mutually_exclusive_group()
            opt.add_argument("--apply",action="store_true")
            opt.add_argument("--dry-run",action="store_true",help="somente planejar (padrão)")
    b=s.add_parser("bundle",help="prepara pacote local de integração sem ativá-lo")
    b.add_argument("--agent",choices=("harness","opencode"),required=True)
    b.add_argument("--output",type=Path,required=True)
    s.add_parser("demo",help="cria e prepara um checkout descartável para testar")
    a=p.parse_args(argv)
    try:
        if a.cmd in {"install","uninstall","doctor"}:
            from .install import install, inspect, read_state, remove
            root=a.root.resolve()
            if a.cmd=="doctor":
                info=inspect(root,read_state(root))
                print(json.dumps(info,ensure_ascii=True,indent=2))
                return 1 if not info["installed"] or info["changed_files"] or info["hook_mismatch"] else 0
            print(json.dumps((install if a.cmd=="install" else remove)(root,a.apply),ensure_ascii=True,indent=2))
            return 0
        if a.cmd=="bundle":
            from .bundle import prepare
            print(json.dumps(prepare(a.root.resolve(),a.agent,a.output),ensure_ascii=True,indent=2))
            return 0
        if a.cmd=="demo":
            from .demo import create
            print(json.dumps(create(),ensure_ascii=True,indent=2))
            return 0
        man=load(a.root)
        if a.cmd=="map":
            print(man.header(man.modules[a.module]));return 0
        if a.cmd=="explain":
            path=man.path(a.file)
            if not path.is_file():
                raise ValueError(f"arquivo não encontrado: {a.file}")
            module=man.match(a.file)
            if module is None:
                matches=[m for m in man.modules.values() if any(a.file == p or a.file.startswith(p+"/") for p in m.tests)]
                if not matches:
                    raise ValueError(f"arquivo não pertence a módulo ou teste no manifesto: {a.file}")
            else:
                matches=[module]
            print("\n\n".join(man.header(m) for m in matches))
            return 0
        if a.cmd=="headers":
            stale=[]
            for module in man.modules.values():
                path=man.path(module.entry)
                text=path.read_text(encoding="utf-8")
                out=with_header(text,man.header(module))
                if text!=out:
                    stale.append(module.entry)
                    if a.write:
                        path.write_text(out,encoding="utf-8")
            print(json.dumps({"stale":stale,"written":bool(a.write)},ensure_ascii=True))
            return 1 if stale and not a.write else 0
        paths,reference=scope(man.workspace,a.base,a.all)
        fs=check(man,paths,reference,a.all)
        ok=not any(f["severity"]=="erro" for f in fs)
        if a.format == "text":
            print(f"baliza {__version__} · manifesto sha256:{man.sha256}")
            if not fs:
                print("Arquitetura: OK, nenhum apontamento.")
            for f in fs:
                print(f"{f['severity'].upper()} [{f['rule']}] {f['path']}: {f['note']}")
        else:
            print(json.dumps({"ok":ok,"checker_version":__version__,"manifest_sha256":man.sha256,"findings":fs},ensure_ascii=True,indent=2))
        return 0 if ok else 1
    except (OSError,ValueError,KeyError,TypeError) as e:
        print(json.dumps({"ok":False,"error":str(e)},ensure_ascii=True),file=sys.stderr)
        return 2

if __name__=="__main__":
    raise SystemExit(main())
