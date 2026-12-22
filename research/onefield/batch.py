import sys,os,time,subprocess,datetime as dt,concurrent.futures as cf
SC=__import__('os').environ['ONEFIELD']; sys.path.insert(0,'./research'); import t3
part=sys.argv[1]; D=([dt.date(2026,12,8)]+t3.DEV[::-1]) if part=='dev' else [dt.date(2026,12,15)]+t3.HELD[::-1]
per=[t3.issues(d)[i%2::2] for i,d in enumerate(D)]; jobs=[f'{p[(k+i)%6]:%Y%m%d%H%M}' for k in range(int(sys.argv[2])) for i,p in enumerate(per)]
def go(at):
    dst=f'{SC}/acc/{part}/{at}'; w=f'{SC}/data/t3/wx_{at[:8]}.csv.gz'
    if os.path.exists(dst+'/extra.npz'): return at,'cached',0
    t=time.time(); 
    for a in range(2):
        try: r=subprocess.run([sys.executable,'-W','ignore',SC+'/acc/run1.py',at,dst],capture_output=True,text=True,timeout=600)
        except subprocess.TimeoutExpired: continue
        if os.path.exists(dst+'/extra.npz'): return at,'ok',round(time.time()-t)
    return at,'FAIL '+(r.stdout+r.stderr)[-300:].replace('\n',' | '),round(time.time()-t)
os.makedirs(f'{SC}/acc/{part}',exist_ok=True)
import threading
L=threading.Lock()
def work():
    while True:
        with L:
            r=[j for j in jobs if os.path.exists(f'{SC}/data/t3/wx_{j[:8]}.csv.gz')]
            j=r[0] if r else None
            if j: jobs.remove(j)
        if j: print(*go(j),flush=True)
        elif jobs: time.sleep(4)
        else: return
th=[threading.Thread(target=work) for _ in range(4)]; [t.start() for t in th]; [t.join() for t in th]
print('DONE',flush=True)
