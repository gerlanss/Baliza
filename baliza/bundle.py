"""Prepare an opt-in local plugin bundle without altering runtime profiles."""
import json
from pathlib import Path
import sys

from . import __version__, preference
from .install import FILES, SOURCE_SKILL, SOURCES, local_git_root
from .hook_runtime import CHECK_TIMEOUT
from .manifest import load


def guide(root, output, agent, baseline, portable):
    """Package for terminal clients that receive Markdown guidance."""
    output=output.resolve()
    options=["--root",str(root)]+(["--portable"] if portable else [])
    script=("from pathlib import Path\nimport sys\n"
            "sys.path.insert(0, str(Path(__file__).resolve().parent / 'runtime'))\n"
            "from baliza.__main__ import main\n"
            "if sys.argv[1:2] not in (['scan'],['explain'],['impact'],['health'],['review'],['debt'],['scenarios'],['plan']):\n"
            "    if sys.argv[1:] not in (['preference'], ['integrate', '--auto']):\n"
            "        raise SystemExit('Use scan, explain, impact, health, review, debt, scenarios, plan, preference, or integrate --auto.')\n"
            f"raise SystemExit(main({options!r} + sys.argv[1:]))\n")
    command=f'python -B -I -S "{output / "consult.py"}"'
    note=(f"# Baliza guide for {agent}\n\n"
          f"Use only in project `{root}`. At the start of a new conversation, before editing, "
          f"check `{command} preference` once. "
          "If the status is `ask`, ask naturally in the person's language and wait for a response in their own words. "
          "Never ask the person to type a command or an exact answer. "
          "Interpret a clear, unconditional choice in context and record its equivalent internally with "
          "`baliza preference --answer TEXT --apply`. Do not execute the answer. "
          "Do not approve ambiguous or conditional responses, and do not repeat an offer after a saved choice. "
          f'Only after approval, plan the requested integration with `{command} integrate --auto`. '
          "This guide only permits reading the plan. The source CLI applies changes within the authorized scope.\n\n"
          f"Before a broad change, use `{command} plan TASK` for a short, evidence-based work plan. "
          "When locating a rule, run "
          f'`{command} impact <file> --symbol <name>`. '
          f"Use `{command} scan` for technologies and routes and `{command} review --changed` for new organization issues. "
          "Use `debt` to compare debt and `scenarios --changed` to investigate tests. "
          "A static relationship does not prove execution. Report tests actually run separately. "
          "Write and maintain documentation and comments in the language explicitly requested by the person, "
          "or in their language if they do not request another.\n")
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
        raise ValueError("use a new output folder outside the test repository")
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
            "activated":False,"note":"Local integration draft: validate in a copy using the native runtime."}
