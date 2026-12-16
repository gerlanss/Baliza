"""Exercise source rendering, compressed replay and MP4 encoding on a read-only historical sample."""
import json,sqlite3,subprocess,zlib
from show import BASE,LAB,RUN,sync_playwright,browser,Side,render
from pathlib import Path
db=sqlite3.connect(':memory:')
db.execute('create table snapshots(t real,arm text,data blob)')
frame={'phase':1}
for a in 'AB':
    s=Side(a,BASE/'build'/'DeckFlow-090'/('DeckFlow-'+a))
    # Bound sample to the business logic and tests, never render earlier private telemetry.
    import show
    show.readtree=lambda root: {f:(root/f).read_text('utf8') for f in ['src/lib/payment-settlement.ts','src/lib/domain.ts','tests/payment-settlement.test.ts']}
    s.events=10**7
    frame[a]=s.tick(0,0,db)
    frame[a]['log']=[];frame[a]['status']='Historical sample'
assert db.execute("select count(*) from snapshots").fetchone()[0]==2
payload=zlib.compress(json.dumps(frame).encode())
out=RUN/'rehearsal.mp4'
with sync_playwright() as p:
    b,page=browser(p)
    with subprocess.Popen(['ffmpeg','-loglevel','error','-f','image2pipe','-framerate','2','-vcodec','mjpeg','-i','pipe:0','-pix_fmt','yuv420p','-c:v','libx264','-preset','veryfast','-crf','19','-y',str(out)],stdin=subprocess.PIPE) as proc:
        for i in range(12):proc.stdin.write(render(page,json.loads(zlib.decompress(payload)),i/2,'REHEARSAL'))
        proc.stdin.close()
        assert proc.wait()==0
    b.close()
subprocess.run(['ffprobe','-v','error','-show_entries','stream=width,height,nb_frames,duration',str(out)],check=True)
