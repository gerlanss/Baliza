"""Time-based sampling of captured JPEG frames. No generated code or interpolation."""
import argparse,bisect,json,subprocess,sys,time
if __package__:
    from .setup_run import RUN
else:
    from setup_run import RUN

def frames():
    paths=sorted((RUN/'film').glob('*.jpg'))
    if not paths:raise ValueError('Nothing recorded yet.')
    return [int(p.stem) for p in paths],paths
def samples(times,paths,start,end,step=500):
    for t in range(start,end,step):
        i=max(0,bisect.bisect_right(times,t)-1)
        yield paths[i]
def encode(path,stream,fps=2):
    """Stream a finite sampled sequence to an atomic output."""
    tmp=path.with_suffix('.partial.mp4')
    cmd=['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y','-f','image2pipe',
         '-framerate',str(fps),'-vcodec','mjpeg','-i','pipe:0','-an','-c:v','libx264','-threads','5',
         '-pix_fmt','yuv420p','-preset','veryfast','-crf','17','-tune','stillimage',
         '-g',str(max(12,int(fps)*3)),'-movflags','+faststart',str(tmp)]
    count=0
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
    try:
        for p in stream:
            jpg=p.read_bytes()
            if jpg[:2]!=b'\xff\xd8' or jpg[-2:]!=b'\xff\xd9':raise ValueError(str(p))
            proc.stdin.write(jpg)
            count+=1
    finally:
        proc.stdin.close()
        code=proc.wait()
    if code:raise RuntimeError('Failure in encoder.')
    tmp.replace(path)
    print(path.name,count,round(count/fps,2),'s',path.stat().st_size,'bytes',flush=True)
def summarize(t):
    gaps=[y-x for x,y in zip(t,t[1:])]
    (RUN/'sampling.json').write_text(json.dumps(dict(frames=len(t),duration_ms=t[-1],fps=2,
        largest_gap_ms=max(gaps,default=0),gaps_over_2s=sum(g>2000 for g in gaps))))

def record():
    current=0
    while not any((RUN/'film').glob('*.jpg')):
        if (RUN/'STOP').is_file():
            raise RuntimeError("Recording stopped before the start gate.")
        time.sleep(.25)
    while True:
        # Delay two seconds for write completion and select the latest preceding observation.
        finished=(RUN/'STOP').is_file()
        if finished:
            time.sleep(1)
        t,paths=frames()
        limit=t[-1]+500 if finished else t[-1]-2000
        while current<limit:
            yield paths[max(0,bisect.bisect_right(t,current)-1)]
            current+=500
        if finished:
            summarize(t)
            break
        time.sleep(2)
if __name__=='__main__':
    mode=sys.argv[1] if len(sys.argv)>1 else 'record'
    if mode=='record':
        encode(RUN/'Pawline-Real-Time.mp4',record())
    else:
        t,paths=frames()
        if mode=='quick':
            encode(RUN/'Pawline-12x.mp4',samples(t,paths,0,t[-1]+500),24)
        elif mode=='clip':
            end=t[-1]-1000
            start=max(0,end-int(sys.argv[2])*1000)
            encode(RUN/('Pawline-Preview-'+str(end//1000)+'.mp4'),samples(t,paths,start,end),2)
        elif mode=='rebuild':
            encode(RUN/'Pawline-Real-Time.mp4',samples(t,paths,0,t[-1]+500))
            summarize(t)
        else:sys.exit(2)
