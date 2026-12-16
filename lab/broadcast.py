"""Run just the local display, staging browser and encoder. No agent credentials."""
import os
import subprocess
import sys
from contextlib import ExitStack
from setup_run import RUN, LAB


def main():
    if not (RUN/'setup.json').exists() or (RUN/'STOP').exists() or (RUN/'film').exists():
        raise RuntimeError('Expected a fresh run')
    env = {k:v for k,v in os.environ.items() if 'OPENAI' not in k.upper() and 'API_KEY' not in k.upper()}
    env['PAWLINE_DOCKER']='1'
    jobs=[]
    with ExitStack() as stack:
        for name,script in [('capture','show'),('browser','preview'),('encode','film')]:
            out,err=(stack.enter_context((RUN/(name+ext)).open('xb')) for ext in ('.out','.err'))
            proc=subprocess.Popen([sys.executable,'-B','-u',str(LAB/(script+'.py'))],
                    stdin=subprocess.DEVNULL,stdout=out,stderr=err,env=env,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            print(name,proc.pid,flush=True)
            jobs.append(proc)
        return max(p.wait() for p in jobs)


if __name__=='__main__':
    sys.exit(main())
