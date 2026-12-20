"""Codex project hook. Never executes a tool payload or reads a transcript."""
from datetime import datetime, timezone
from hashlib import sha256
from tempfile import NamedTemporaryFile
from time import monotonic, sleep
import argparse
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

EVENTS={"SessionStart", "PostToolUse", "Stop"}
CHECK_TIMEOUT=30  # Initial indexing and the final check traverse the entire project.
ROOT_SCRIPT=Path(__file__).resolve()
SAFE_SHA=re.compile(r"[a-f0-9]{40,64}\Z")

def report(root, baseline, with_tests=False, *, portable=False):
    proc=subprocess.run(
        [sys.executable, "-B", "-I", "-S", "-c",
         "import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('baliza',run_name='__main__')",
         str(ROOT_SCRIPT.parents[1]), "--root", str(root), *(["--portable"] if portable else []),
         "check", "--base", baseline, "--json",
         "--test-status" if with_tests else "--editing",
         *(["--concentration"] if not portable and not with_tests and os.getenv("BALIZA_CONCENTRATION")=="1" else [])],
        cwd=ROOT_SCRIPT.parents[1], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, encoding="utf-8", errors="replace", timeout=CHECK_TIMEOUT,
    )
    if proc.returncode not in (0,1):
        return None
    data=json.loads(proc.stdout)
    coverage=data.get("coverage",{}).get("mode")
    if coverage not in {"com_fronteiras","sem_fronteiras"}:
        raise ValueError("coverage missing from check response")
    rows=[row for row in data["findings"] if row["severity"]=="erro"]
    if (proc.returncode==1)!=bool(rows):
        raise ValueError("inconsistent check result")
    if data.get("status")=="aprovado_parcial":
        coverage="aprovado_parcial"
    if not with_tests:
        # Do not bring unrelated pre-existing debt into the editing loop.
        rows.extend(row for row in data["findings"] if row["severity"]=="aviso")
    elif not rows:
        rows.extend(r for r in data.get("suggestions",()) if r.get("severity")=="aviso"
                    and r.get("category")=="validation"
                    and r.get("rule") in {"lacuna_teste","contexto_manutencao","referencia_desatualizada"})
    return rows,coverage,normalized_tests(data.get("tests")) if with_tests else None

AUDIT=".baliza/last-stop.json"
OUTCOMES={"aprovado","aprovado_parcial","violacao","sem_fronteiras","nao_verificado"}
MAP_STATES={"current","updated","unmanaged","disabled","partial","busy","conflict","deferred","cache_unavailable"}

STAMP=re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+00:00")
CHECK_REASONS={None,"timeout","resposta_invalida","check_falhou"}
TEST_REASONS={None,"sem_comando","sem_resultado","resultado_desatualizado","evidencia_invalida",
              "timeout","execucao","codigo_mudou","nenhum_teste","check_indisponivel"}

def normalized_tests(d):
    if (not isinstance(d,dict) or d.get("status") not in {"aprovado","falhou","nao_verificado"}
        or type(d.get("configured")) is not bool or d.get("reason") not in TEST_REASONS):
        raise ValueError("invalid test status")
    out={k:d[k] for k in ("status","configured","reason")}
    if d.get("runner") in {"unittest","pytest","node:test","tsx","jest","vitest","phpunit",
                            "go","cargo","dotnet","maven","gradle","multiple"}:
        if type(d.get("count")) is int and 0 < d["count"] <= 10**9:
            out.update(count=d["count"],runner=d["runner"])
    if "at_utc" in d:
        if not STAMP.fullmatch(d["at_utc"]) or type(d.get("duration_ms")) is not int or d["duration_ms"]<0:
            raise ValueError("invalid test metadata")
        out.update(at_utc=d["at_utc"],duration_ms=d["duration_ms"])
    return out

def normalized_stop(d, history=False):
    if (not isinstance(d,dict) or d.get("event")!="Stop" or d.get("status") not in OUTCOMES
        or d.get("reason") not in CHECK_REASONS
        or any(type(d[k]) is not bool for k in ("blocked","retry"))
        or any(type(d[k]) is not int or d[k]<0 for k in ("issues","duration_ms"))
        or not STAMP.fullmatch(d["at_utc"])):
        raise ValueError("invalid Stop record")
    rec={k:d[k] for k in ("event","status","reason","blocked","retry","issues","duration_ms","at_utc")}
    if "map_status" in d:
        if d["map_status"] not in MAP_STATES:
            raise ValueError("invalid map state")
        rec["map_status"]=d["map_status"]
    if "architecture" in d or "tests" in d:
        if d["architecture"]["status"] not in OUTCOMES:
            raise ValueError("invalid architecture status")
        rec["architecture"]={"status":d["architecture"]["status"]}
        rec["tests"]=normalized_tests(d["tests"])
    if history and d.get("previous") is not None:
        rec["previous"]=normalized_stop(d["previous"])
    return rec

def read_json(path,limit):
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info,"st_reparse_tag",0):
        raise ValueError("local file is not regular")
    with path.open("rb") as fd:
        raw=fd.read(limit+1)
    if len(raw)>limit:
        raise ValueError("local file exceeds the limit")
    return json.loads(raw)

def write_record(path,record):
    temp=None
    try:
        with NamedTemporaryFile(dir=path.parent,delete=False) as fd:
            temp=Path(fd.name)
            fd.write(json.dumps(record,ensure_ascii=True,separators=(",",":")).encode())
        # A Windows reader may hold the file open during replacement.
        for delay in (0.01, 0.03, 0.06, None):
            try:
                temp.replace(path)
                break
            except PermissionError:
                if delay is None or os.name!="nt":
                    raise
                sleep(delay)
        return True
    except OSError:
        return False
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)

def read_previous(path):
    try:
        return normalized_stop(read_json(path,4096))
    except (OSError,ValueError,KeyError,TypeError,RecursionError):
        return None

def write_stop(root, status, reason, architecture, tests, blocking, repeated, elapsed, count, map_status=None):
    """Keep the latest two bounded results; never persist inputs or file paths."""
    directory=root/".baliza"
    if directory.is_symlink() or directory.resolve()!=directory or not directory.is_dir():
        return False
    path=root/AUDIT
    record={"event":"Stop","status":status,"reason":reason,"blocked":blocking,
            "retry":repeated,"issues":count,"duration_ms":round(elapsed*1000),
            "at_utc":datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "architecture":{"status":architecture},"tests":tests,"previous":read_previous(path)}
    if map_status in MAP_STATES:
        record["map_status"]=map_status
    return write_record(path,record)

FEEDBACK=".baliza/last-feedback.json"
MAX_SESSIONS=8
MAX_ISSUES=128
MAX_HINTS=3
# Limit in bytes. Token count depends on the client.
MAX_BYTES=300
SIZE_STEP=10

def load_runtime():
    # The installed adapter also runs as an isolated script (-I -S).
    if not __package__:
        runtime = str(ROOT_SCRIPT.parents[1])
        if runtime not in sys.path:
            sys.path.insert(0, runtime)


def refresh_map(root, elapsed):
    """Only at completion for an existing integration. Failures stay local."""
    try:
        if not (root/".baliza/integration/last.json").is_file():
            return None
        if elapsed > CHECK_TIMEOUT / 2:
            return "deferred"
        load_runtime()
        from baliza.map_sync import automatic
        return automatic(root, budget=CHECK_TIMEOUT-elapsed-5)
    except (OSError, ValueError, KeyError, TypeError, ImportError, RecursionError):
        return "conflict"


def integration_hint(root, event, *, reminder=False):
    if event.get("source") not in (None, "startup"):
        return ""
    load_runtime()
    from baliza.preference import integration_prompt
    return integration_prompt(root, compact=not event.get("source"), reminder=reminder)


def session_context(root, prompt=""):
    try:
        spec=read_json(root/"architecture.json",1024*1024)
        if not isinstance(spec,dict) or spec.get("schema")!=1 or not isinstance(spec.get("modules"),list):
            raise ValueError("invalid manifest")
        count=len(spec["modules"])
        summary=("" if count>=2 else
                 "Only one module; no boundaries are declared yet." if count else
                 "Empty manifest; no boundaries are declared yet.")
    except (OSError,ValueError,RecursionError):
        summary="Could not identify boundaries. Check the manifest with baliza check."
    if prompt:
        return (summary+" skill baliza · explain --line/--symbol. "+prompt).strip()
    return (summary+" skill baliza · explain <file> --line N or --symbol name · impact <file>.").strip()

def fingerprint(*parts):
    return sha256(json.dumps(parts,ensure_ascii=True).encode()).hexdigest()

def issue_key(row):
    """Moving a line is silent. More severe, larger or repeated findings can be new."""
    rule=row["rule"]
    text=re.sub(r"^(?:Line|Linha) \d+:\s*","",row["note"])
    primary=0
    if row.get("category") in {"organization","validation"} and SAFE_SHA.fullmatch(str(row.get("key",""))):
        text=row["key"]
        if rule=="complexidade" and row.get("dispatch"):
            # A more specific warning may replace a generic one, never the reverse.
            primary=SIZE_STEP
    elif rule=="concentracao_logica":
        metric=re.match(r"(.+?\(\)) (?:trata|handles) (\d+) (?:alternativas de|cases for) (.+?), (\d+) (?:com|with) ",text)
        if metric:
            text=metric[1]+" "+metric[3]
            primary=int(metric[4])
    elif rule=="protecao_candidata":
        # A reference moving in the peer file does not change the proposed guard.
        text=re.split(r"\? (?:Veja|See) ", text, maxsplit=1)[0]
    elif rule=="consulta_excessiva":
        text=re.sub(r":\d+(?=\))","",text)
    elif rule in {"tamanho","teto_linhas","legado_desmembrar","legado_emergencial"}:
        metric=re.match(r"(\d+) (?:lines|linhas)\b",text)
        if metric:
            rule="tamanho"
            primary=int(metric[1])
            text=""
    key=fingerprint(rule,row["path"],text)
    # Reserve the old total-branches slot to keep existing feedback caches readable.
    return key,[int(row.get("severity","erro")=="erro"),primary,0]

def read_feedback(path):
    try:
        sessions=read_json(path,128*1024)
    except FileNotFoundError:
        return {}
    # Validate before carrying any untrusted state into another session.
    if not isinstance(sessions,dict) or len(sessions)>MAX_SESSIONS:
        raise ValueError("invalid sessions")
    for session,issues in sessions.items():
        if not SAFE_SHA.fullmatch(session) or not isinstance(issues,dict) or len(issues)>MAX_ISSUES:
            raise ValueError("invalid session")
        for key,score in issues.items():
            if (not SAFE_SHA.fullmatch(key) or not isinstance(score,list) or len(score)!=4
                or any(type(n) is not int or not 0<=n<=2**31-1 for n in score)):
                raise ValueError("invalid finding")
    return sessions

def edit_changes(root,baseline,event,rows,*,failure=None):
    """The cache only reduces noise. A missing or unusable cache never hides a finding."""
    path=root/FEEDBACK
    session=event.get("session_id")
    key=fingerprint(baseline,session if isinstance(session,str) else None)
    try:
        folder=path.parent
        if not folder.is_dir() or folder.is_symlink() or folder.resolve()!=folder:
            return rows
        sessions=read_feedback(path)
        previous=sessions.pop(key,{})
        # A transient failure does not mean previous findings were fixed.
        if failure:
            digest=fingerprint("check_indisponivel",failure)
            if digest in previous:
                return []
            current={k:v for k,v in previous.items() if k not in FAILURE_KEYS}
            if len(current)<MAX_ISSUES:
                current[digest]=[0,0,0,1]
                sessions[key]=current
                write_record(path,dict(list(sessions.items())[-MAX_SESSIONS:]))
            return rows
        current={}
        fresh=[]
        overflow=[]
        for row in rows:
            digest,score=issue_key(row)
            if row["rule"] in {"protecao_candidata","consulta_excessiva"} and digest in current:
                continue
            if digest not in current and len(current)>=MAX_ISSUES-1:
                overflow.append((digest,score,row))
                continue
            score.append(current.get(digest,[0])[-1]+1)
            prior=previous.get(digest)
            if prior and prior[0]==score[0] and score[1]:
                # Keep the last notified value through small edits and reversals.
                step=1 if row["rule"]=="concentracao_logica" else SIZE_STEP
                if score[1]<prior[1]+step:
                    score[1]=prior[1]
            current[digest]=score
            if not prior or score>prior:
                fresh.append(row)
        if overflow:
            # Beyond the bound only remember one aggregate, still independent of line numbers.
            key_tail=fingerprint(sorted((digest,score) for digest,score,_ in overflow))
            current[key_tail]=[0,0,0,len(overflow)]
            if key_tail not in previous:
                fresh.extend(row for _,_,row in overflow)
        if current!=previous:
            if current:
                sessions[key]=current
            if not write_record(path,dict(list(sessions.items())[-MAX_SESSIONS:])):
                return rows
        return fresh
    except (OSError,ValueError,RuntimeError):
        return rows

FAILURE_KEYS={fingerprint("check_indisponivel",reason) for reason in CHECK_REASONS if reason}

def clipped(text,limit,*,keep_reference=False):
    raw=text.encode("utf-8",errors="replace")
    if len(raw)<=limit:
        return text
    if limit<3:
        return ""
    tail=""
    if keep_reference and limit>=96:
        tail=raw[-min(limit//3,80):].decode("utf-8",errors="ignore")
    return raw[:limit-3-len(tail.encode())].decode("utf-8",errors="ignore")+"…"+tail

def describe(rows,slots=MAX_HINTS,budget=MAX_BYTES):
    """Summarize actionable findings without changing check output or blocking rules."""
    # Deduplicate every group before selecting one. Never crowd out a primary diagnostic.
    primary=[r for r in rows if r.get("category")!="organization"]
    focused=[r for r in rows if r.get("category")=="organization" and r.get("confidence")=="high"
             and (r.get("dispatch") or r["rule"]=="codigo_compactado")]
    if focused and all(r["rule"]=="tamanho" and r.get("severity")=="aviso" for r in primary):
        rows=[min(focused,key=lambda r:not r.get("dispatch"))]
    elif rows and not primary:
        row=rows[0]
        if len(rows)>1:
            row=dict(row, note=f"{row['note']} (+{len(rows)-1} in baliza review --changed)")
        rows=[row]
    else:
        errors=[r for r in primary if r.get("severity")!="aviso"]
        rows=errors or primary[:1]
    lines=[]
    maps=sum(row["rule"]=="mapa_desatualizado" for row in rows)
    candidate=False
    for row in sorted(rows,key=lambda r:r.get("severity")=="aviso"):
        if row["rule"]=="mapa_desatualizado":
            if maps:
                count="One outdated map" if maps==1 else f"{maps} outdated maps"
                lines.append(f"[mapa_desatualizado] {count}. Check the manifest and use baliza headers --write.")
                maps=0
            continue
        if row["rule"] in {"protecao_candidata","consulta_excessiva"}:
            if candidate:
                continue
            candidate=True
        level="Warning" if row.get("severity")=="aviso" else "Error"
        line=f"{level} [{row['rule']}] {clipped(row['path'],80)}: {row['note']}"
        lines.append(" ".join(line.split()))
    tail=""
    if len(lines)>slots:
        flags=" --concentration" if any(row["rule"]=="concentracao_logica" for row in rows) else ""
        if any(row["rule"]=="protecao_candidata" for row in rows):
            flags+=" --protections"
        if any(row["rule"]=="consulta_excessiva" for row in rows):
            flags+=" --performance"
        tail=f" (+{len(lines)-slots} in baliza check{flags})"
    selected=lines[:slots]
    if not selected:
        return ""
    available=budget-len(tail.encode())-(len(selected)-1)
    # Redistribute space from short lines before abbreviating guidance.
    slots=len(selected)
    for index in sorted(range(len(selected)),key=lambda i:len(selected[i].encode())):
        hint=selected[index].startswith(("Warning [protecao_candidata]", "Warning [consulta_excessiva]",
                                         "Aviso [protecao_candidata]", "Aviso [consulta_excessiva]"))
        selected[index]=clipped(selected[index],available//slots,keep_reference=hint)
        available-=len(selected[index].encode())
        slots-=1
    return "\n".join(selected)+tail

def feedback(kind, msg):
    if kind=="PostToolUse":
        return {"hookSpecificOutput":{"hookEventName":kind,"additionalContext":msg}}
    return {}

def event_result(root, baseline, expected, event, *, portable=False, preference_context=None):
    if event.get("hook_event_name")!=expected or not SAFE_SHA.fullmatch(baseline):
        return {}
    cwd=event.get("cwd")
    if not isinstance(cwd,str) or not Path(cwd).resolve().is_relative_to(root):
        if expected=="Stop":
            return {"systemMessage":"Baliza: final check not verified. Check the folder and run baliza doctor."}
        return {}
    if expected=="SessionStart":
        if not preference_context and not event.get("session_id"):
            edit_changes(root,baseline,event,[])
        prompt=integration_hint(root,event,reminder=preference_context=="reminder")
        if preference_context or (prompt and event.get("source") == "startup"):
            return {"hookSpecificOutput":{"hookEventName":expected,"additionalContext":prompt}}
        hint=(("Baliza · partial analysis · scan · --portable impact <file> --symbol name. "+
               (prompt or "scenarios --changed · --portable test --run --reuse -- <authorized command>.")).strip()
              if portable else session_context(root,prompt))
        if not prompt and event.get("source")!="resume":
            load_runtime()
            from baliza.placement import startup, language
            layout=startup(root,event)
            if layout and portable:
                head=("Partial analysis" if language()=="en" else "Análise parcial")
                hint=f"Baliza · {head} · impact · test --run --reuse. {layout}"
            elif layout:
                hint=session_context(root,layout)
                if len(hint.encode())>MAX_BYTES:
                    hint="Baliza · skill baliza · explain --line/--symbol. "+layout
        return {"hookSpecificOutput":{"hookEventName":expected,"additionalContext":hint}}
    started=monotonic()
    notes={}
    if (root/".baliza/integration/last.json").is_file():
        load_runtime()
        from baliza.note_sync import automatic
        notes=automatic(root,baseline)
    reason=None
    try:
        result=report(root,baseline,expected=="Stop",portable=True) if portable else report(root,baseline,expected=="Stop")
        if result is None:
            reason="check_falhou"
    except subprocess.TimeoutExpired:
        reason="timeout"
    except (OSError,ValueError,KeyError,TypeError):
        reason="resposta_invalida"
    rows,coverage,tests=result if reason is None else ([],None,None)
    if any(row.get("category") in {"organization","validation"} for row in rows):
        load_runtime()
        from baliza.advice import allowed
        rows=allowed(root,baseline,event.get("session_id"),rows)
    if expected=="PostToolUse" and not reason:
        fresh=edit_changes(root,baseline,event,rows)
        return feedback(expected,describe(fresh)) if fresh else {}
    errors=[row for row in rows if row.get("severity","erro")=="erro"]
    architecture=("nao_verificado" if reason else "violacao" if errors else
                  coverage if coverage in {"sem_fronteiras","aprovado_parcial"} else "aprovado")
    if reason:
        why={"timeout":"time limit reached","resposta_invalida":"invalid response or unavailable call",
             "check_falhou":"check execution failed"}[reason]
        msg=f"Baliza: check not verified ({why}). Run the check with the same base."
    elif portable and tests and tests["status"]=="aprovado":
        msg=""
    elif portable:
        msg="Baliza · partial analysis, without Python boundary validation."
    elif architecture=="aprovado_parcial":
        msg="Baliza: partial coverage. Some files are outside the map."
    elif architecture=="sem_fronteiras":
        msg="Baliza: no boundaries are declared between modules."
    else:
        msg=""
    if expected!="Stop":
        return feedback(expected,msg) if edit_changes(root,baseline,event,[msg],failure=reason) else {}
    tests=tests or {"status":"nao_verificado","configured":False,"reason":"check_indisponivel"}
    repeated=bool(event.get("stop_hook_active"))
    bad_tests=tests["configured"] and tests["status"]!="aprovado"
    blocking=(architecture in {"violacao","nao_verificado"} or bad_tests) and not repeated
    status=("violacao" if architecture=="violacao" or tests["status"]=="falhou" else
            "nao_verificado" if architecture=="nao_verificado" or tests["status"]!="aprovado" else architecture)
    notices=[]
    if notes.get("status")=="conflict":
        notices.append("Check preserved comments with maintain --preview.")
    if tests["status"]=="falhou":
        notices.append("Tests: failure recorded. Fix it and run baliza test --run.")
    elif tests["configured"] and tests["status"]=="nao_verificado":
        notices.append("Tests not verified for current code. If authorized, run baliza test --run.")
    elif portable and tests["status"]=="nao_verificado":
        notices.append("Project tests not verified.")
    elif tests.get("reason")=="sem_comando":
        notices.append("Tests: not verified (no test_command declared).")
    try:
        map_status=refresh_map(root, monotonic()-started) if not (reason or errors or bad_tests) else None
        audit=write_stop(root,status,reason,architecture,tests,blocking,repeated,monotonic()-started,len(errors),map_status)
    except OSError:
        audit=False
    if not audit:
        notices.append("Baliza: could not record local evidence.")
    if not (errors or notices or reason or repeated) and tests["status"]=="aprovado":
        channel=dict(event,session_id=fingerprint("validation",event.get("session_id")))
        suggestions=[r for r in rows if r.get("category")=="validation"]
        fresh=edit_changes(root,baseline,channel,suggestions)
        if fresh:
            notices.append(describe(fresh[:1],1,MAX_BYTES-len(msg.encode())-1))
    retry=" The issue remains unresolved." if repeated and (bad_tests or errors or reason) else ""
    if errors:
        budget=MAX_BYTES-len(retry.encode())-sum(len(n.encode())+1 for n in notices)
        msg=describe(errors,MAX_HINTS-len(notices),budget)
    if notices:
        msg="\n".join(filter(None,[msg,*notices]))
    if blocking:
        return {"decision":"block","reason":msg}
    return {"systemMessage":clipped(msg+retry,MAX_BYTES)} if msg else {}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--base",required=True)
    p.add_argument("--event",choices=sorted(EVENTS),required=True)
    p.add_argument("--portable",action="store_true")
    p.add_argument("--preference-context",choices=("offer","reminder"))
    p.add_argument("--map-only",action="store_true")
    cfg=p.parse_args()
    root=cfg.root.resolve()
    raw=sys.stdin.buffer.read(512*1024+1)
    try:
        event=json.loads(raw) if len(raw)<=512*1024 else None
        out={}
        if isinstance(event,dict):
            if cfg.map_only:
                if (cfg.event==event.get("hook_event_name")=="Stop" and SAFE_SHA.fullmatch(cfg.base)
                        and isinstance(event.get("cwd"),str) and Path(event["cwd"]).is_absolute()
                        and Path(event["cwd"]).resolve(strict=True).is_relative_to(root)):
                    refresh_map(root,0)
            else:
                out=event_result(root,cfg.base,cfg.event,event,portable=cfg.portable,
                                 preference_context=cfg.preference_context)
    except (OSError,ValueError,KeyError,TypeError):
        out={}
    print(json.dumps(out,ensure_ascii=True))

if __name__=="__main__":
    main()
