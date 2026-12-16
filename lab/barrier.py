"""Freeze a checkpoint as soon as both participants have submitted a phase."""
import json,sys,time,os,subprocess
from pathlib import Path
from setup_run import RUN, LAB
def submitted(arm,phase):
    try:
        events=[json.loads(line) for line in (RUN/arm/'.trial/events.jsonl').read_text('utf8').splitlines()]
        done=[e for e in events if e['phase']==phase and e['event'] in ('start','edit','finish','testing','review')]
        return bool(done and done[-1]['event']=='finish')
    except (OSError,ValueError):return False
def main(phase):
    while not (RUN/'STOP').exists():
        if all(submitted(arm,phase) for arm in 'AB'):break
        time.sleep(1)
    else:return
    codes=[]
    children=[subprocess.Popen([sys.executable,'-B','-u',str(LAB/(name+'.py')),str(phase)])
              for name in ['checkpoint','ui_check']]
    for child in children:codes.append(child.wait())
    print('Checked phase',phase,'status',codes)
    if any(codes):sys.exit(1)
if __name__=='__main__':main(int(sys.argv[1]))
