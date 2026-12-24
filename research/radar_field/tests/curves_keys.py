"""Idea: keep no pictures of moments at all. In a frame that moves with the storms, every spot of a storm has a life curve; a few shared curves and how much of each every spot follows may hold the whole loop.
How many are needed, against the prototype's 34 pictures? Truth: today's keys, every 6 minutes"""
import sys,os,json,time,datetime as dt,multiprocessing as mp,numpy as np,cv2
sys.path[:0]=['/home/user/WeatherWatcher/pipeline','/home/user/WeatherWatcher/research/radar_field'];import radarvideo as V,pack,growth
def key(t): t,z,o,_=pack.key(t);d=lambda a:cv2.resize(a,(pack.LW,pack.LH),interpolation=cv2.INTER_AREA);return t,d(z),d(o)
if __name__=='__main__':
    at=sys.argv[1];V.DATA=f'file:///tmp/claude-0/s/052308624619/scratchpad/sum/{at}/files/';cv2.setNumThreads(1);t1=time.time();p=json.loads(V.http(V.DATA+'manifest/latest.json'))['parts']['radar'];m=json.loads(V.http(V.DATA+p['meta']));t0=dt.datetime.fromisoformat(m['issued'][:19]);R=V.Run(V.DATA,p['base'],m);V.RUN=R;R.scan();R.growing(growth.Growth(t0))
    T=[t for t in range(-60,361,6)]
    with mp.get_context('fork').Pool(3) as q: K={a[0]:a[1:] for a in q.imap_unordered(key,T,chunksize=2)}
    np.savez(f'cur_{at}.npz',T=T,Z=np.stack([K[t][0] for t in T]),O=np.stack([K[t][1] for t in T]),MT=[t for t in R.TT if t<=360],MO=np.stack([R.MO[t] for t in R.TT if t<=360]));print(at,'keys',round(time.time()-t1),'s')
