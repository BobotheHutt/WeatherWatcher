"""python official_get.py: the official 12-hour chances (NDFD, the newest files 3 hours after each run of days/) at the stations -> ndfd/"""
import sys,os,json,datetime as dt,numpy as np; sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','pipeline')); sys.dont_write_bytecode=True
import score_pop as P,glob; from concurrent.futures import ProcessPoolExecutor as X
S=json.load(open(os.environ.get('WW_DATA','../data')+'/stations.json')); la=np.array([s['lat'] for s in S]); lo=np.array([s['lon'] for s in S])
def one(f):
    b=os.path.basename(f)[:10]; o=f'ndfd/{b}.npz'
    if os.path.exists(o): return b,'have'
    r=dt.datetime.strptime(b,'%Y%m%d%H'); ends=[r+dt.timedelta(hours=E) for E in range(24,145,12)]
    try: v,u=P.official(r+dt.timedelta(hours=3),ends,la,lo); np.savez_compressed(o,v=v,E=np.arange(24,145,12)); return b,u,np.isfinite(v).mean(1).round(2).tolist()
    except Exception as e: return b,'FAIL',repr(e)[:150]
if __name__=='__main__':
    with X(6) as p:
        for r in p.map(one,sorted(glob.glob('days/held/*.npz'))+sorted(glob.glob('days/dev/*.npz'))): print(*r,flush=True)
