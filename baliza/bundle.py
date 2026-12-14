"""Prepare an opt-in local plugin bundle without altering runtime profiles."""
import json
from pathlib import Path
import sys

from . import __version__
from .install import FILES, SOURCE_SKILL, SOURCES, local_git_root
from .manifest import load

def prepare(root: Path, agent: str, output: Path):
    baseline=local_git_root(root)
    load(root)
    if output.exists() or output.is_symlink() or output.resolve().is_relative_to(root):
        raise ValueError("use uma pasta de saída nova e fora do repositório de teste")
    config={"root":str(root),"baseline":baseline,"python":sys.executable}
    assets=SOURCES/"resources"
    files={"project.json":json.dumps(config,ensure_ascii=True),
           "bridge.mjs":(assets/"bridge.mjs").read_bytes(),
           f"runtime/baliza/resources/{SOURCE_SKILL.name}":SOURCE_SKILL.read_bytes(),
           "skills/baliza/SKILL.md":SOURCE_SKILL.read_bytes()}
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
