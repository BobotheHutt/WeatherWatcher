"""python official_map_get.py: for each stored radar run, the official hourly weather words (NDFD wx, issued before it) and the HRRR's own precipitation at the stations -> wxoff/"""
import sys,os,json,glob,datetime as dt,numpy as np,pygrib,re; sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','pipeline')); sys.dont_write_bytecode=True
import store as ST, corrlib as C; from concurrent.futures import ProcessPoolExecutor as X
S=json.load(open(os.environ.get('WW_DATA','../data')+'/stations.json')); la=np.array([s['lat'] for s in S]); lo=np.array([s['lon'] for s in S])
PC={'slight_chance':.2,'isolated':.2,'chance':.4,'scattered':.4,'likely':.65,'numerous':.65,'patchy':.4}; PR=set(ST.KIND)
m_=lambda x:np.log(np.tan(np.pi/4+np.radians(x)/2))
def one(a):
    part,P=a; b=os.path.basename(P); o=f'wxoff/{b}.npz'
    if os.path.exists(o): return b,'have'
    try:
        t0=dt.datetime.fromisoformat(json.load(open(P+'/meta.json'))['issued'][:19]); T=t0-dt.timedelta(minutes=10); D=ST.DOMAINS['conus']
        ks=[k for d in(T.date()-dt.timedelta(days=1),T.date()) for k in ST.ndfd_keys('wx',D['area'],d) if k[1]<=T and k[0]=='98']; k=max(ks,key=lambda k:k[1]); raw=C.http(f'{ST.NDFD}/{k[2]}',timeout=600)
        p=f'wxoff/{os.getpid()}.grb'; open(p,'wb').write(raw); rs=ST.wx_raw(raw); H=[];V=[];idx=None
        for n,g in enumerate(pygrib.open(p)):
            v=g.validDate
            if not t0-dt.timedelta(hours=1)<=v<=t0+dt.timedelta(hours=7) or v.minute: continue
            if idx is None: y,x=g.latlons(); idx=C.nearest(y,x,la,lo)
            tab=[ST.entries(s) for s in ST.wx_table(rs[n])]; ch=np.array([max([PC.get(e['coverage'],.9) for e in t if e['weather'] in PR] or [0]) for t in tab]+[np.nan]); ix=np.ma.filled(np.ma.asarray(g.values),-1).ravel()[idx].astype(int); V.append(np.where((ix>=0)&(ix<len(tab)),ch[np.clip(ix,0,len(tab))],np.nan)); H.append((v-t0).total_seconds()/60)
        os.remove(p); z=np.load(P+'/extra.npz'); B=json.load(open(P+'/meta.json'))['bounds']; h,w=z['U'].shape[1:]; cx=np.clip(np.floor((lo-B['west'])/(B['east']-B['west'])*w).astype(int),0,w-1); cy=np.clip(np.floor((m_(B['north'])-m_(la))/(m_(B['north'])-m_(B['south']))*h).astype(int),0,h-1)
        U=z['U'][:,cy,cx].astype(float); np.savez_compressed(o,H=np.array(H),V=np.array(V),mins=z['mins'],U=np.where(U>0,(U-1)/100,np.nan)); return b,k[1].strftime('%H:%M'),f'{t0:%H:%M}',np.round(H).tolist(),round(float(np.nanmean(np.array(V)>0)),3),len(raw)//1e6
    except Exception as e: return b,'FAIL',repr(e)[:200]
if __name__=='__main__':
    J=[(p,d) for p in('held','dev') for d in sorted(glob.glob(os.environ.get('WW_ACC','../acc')+f'/{p}/2???????????')) if os.path.exists(f'{p}/{os.path.basename(d)[:8]}.npz') and os.path.exists(os.environ.get('WW_ACC','../acc')+f'/prep/{p}/{os.path.basename(d)}.npz')]; print(len(J))
    with X(5) as p:
        for r in p.map(one,J): print(*r,flush=True)
