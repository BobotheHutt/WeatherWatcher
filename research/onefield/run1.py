# one past issue time through the real pipeline (research/t3.py one, ramp on), keeping what both maps draw from
import sys,os,json,shutil,math,datetime as dt,numpy as np
R='.'; sys.path[:0]=[R+'/pipeline',R+'/research']
import nowcast as N,longrange as G,transition,present; assert '/pipeline/' in N.__file__
import t3; sys.path.insert(0,R+'/pipeline')
at,dst=sys.argv[1:3]; tmp=dst+'.tmp'; shutil.rmtree(tmp,ignore_errors=True); os.makedirs(tmp)
keep={}
import PIL.Image as PI,cv2,concurrent.futures as cf; cv2.setNumThreads(1)
_sv=PI.Image.save
def sv(self,fp,format=None,**k): k.pop('optimize',None); k['compress_level']=1; return _sv(self,fp,format,**k)      # the same pixels, less compression
PI.Image.save=sv; G.snow_pack=lambda *a:b''
SCR=os.environ['WW_DATA']+'/'
if os.path.exists(SCR+'tm.npz'): G._maps=tuple(np.load(SCR+'tm.npz')[k] for k in ('a','b','c'))
def nbm(t0):                                    # the archived NBM run of that time (research/t3.py nbm_chance: the hour 95 minutes before)
    import corrlib as C,transition as X
    run=(t0-dt.timedelta(minutes=95)).replace(minute=0,second=0,microsecond=0); fhs=list(range(1,11))
    with cf.ThreadPoolExecutor(5) as ex: ms=list(ex.map(lambda f:X.nbm_message(run,f),fhs))
    fn=SCR+'nb.npy'
    if not os.path.exists(fn):
        from scipy.spatial import cKDTree
        la,lo=X.regional_latlon(); gla,glo=ms[0].latlons(); glo=np.where(glo>180,glo-360,glo); np.save(fn+'.%d.npy'%os.getpid(),cKDTree(C.xyz(gla.ravel(),glo.ravel())).query(C.xyz(la.ravel(),lo.ravel()))[1].reshape(la.shape)); os.replace(fn+'.%d.npy'%os.getpid(),fn)
    nb=np.load(fn); pl=[]
    for g in ms:
        v=np.ma.filled(np.ma.asarray(g.values,np.float64),np.nan).ravel()[nb]; pl.append(np.where(np.isfinite(v),np.clip(np.rint(np.nan_to_num(v)),0,100),255).astype(np.uint8))
    return {'run':run.isoformat()+'Z','hour_ends':[(run+dt.timedelta(hours=f)).isoformat()+'Z' for f in fhs]},np.stack(pl)
transition.nbm_chance=nbm
_o,_v,_p=G.offset,G.value_map,G.pick_run
def off(a,b): keep['fl']=_o(a,b); return keep['fl']
def vm(*a): keep['lut']=_v(*a); return keep['lut']
def pk(t0,vh): r=_p(t0,vh); keep['run']=r; keep['t0']=t0; return r
G.offset,G.value_map,G.pick_run=off,vm,pk; G.RAMP=True
try: t3.one(at,tmp)
except SystemExit: pass
if not os.path.exists(tmp+'/out/meta.json'): sys.exit('no meta')
import transition as X
if not os.path.exists(SCR+'tm.npz'): np.savez(SCR+'tm.%d.npz'%os.getpid(),**dict(zip('abc',G._maps))); os.replace(SCR+'tm.%d.npz'%os.getpid(),SCR+'tm.npz')
meta=json.load(open(tmp+'/out/meta.json')); t0=keep['t0']; run,fhs=keep['run']; maps=N.mercator_maps(); ex={}; mins=[]
import cv2
def rm(z,c):
    q=1+np.rint(cv2.remap(z.astype(np.float32),maps[0],maps[1],cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)).astype(np.uint8); q[cv2.remap(c,maps[0],maps[1],cv2.INTER_NEAREST,borderMode=cv2.BORDER_CONSTANT,borderValue=0)==0]=0; return q
h=(t0+dt.timedelta(minutes=120)).replace(minute=0,second=0,microsecond=0); F=[];A=[];U=[]
while (h-t0).total_seconds()/60<=365:
    fh=int((h-run).total_seconds()//3600); L=(h-t0).total_seconds()/3600; H=G.refc(run,fh); ins=(H!=G.OUTSIDE)
    f=keep['lut'][np.rint(np.clip(G.move(np.where(ins,H,0).astype(np.float32),keep['fl'],math.exp(-L/G.TAU)),0,95)).astype(int)]
    a=G.categories(run,fh)[0]; a=np.nan_to_num(np.asarray(a,np.float32)); am=G.move(a,keep['fl'],math.exp(-L/G.TAU))
    c=ins.astype(np.uint8); F.append(N.to_mercator(f,c,maps)); 
    for l,z in((A,am),(U,a)): l.append(rm(np.clip(z,0,1)*100,c))
    mins.append(L*60); h+=dt.timedelta(hours=1)
nm,pl=X.LAST_NBM or X.nbm_chance(t0)
np.savez_compressed(tmp+'/extra.npz',mins=np.array(mins),F=np.stack(F),A=np.stack(A),U=np.stack(U),nbm=pl,ends=np.array([(dt.datetime.fromisoformat(e.rstrip('Z'))-t0).total_seconds()/60 for e in nm['hour_ends']]))
L=meta['long']; P=meta['precip']; d=tmp+'/detail/'; k=tmp+'/k'; os.makedirs(k); names=[f['name'] for f in L['frames']]+([L['ramp_skipped']['name']] if L.get('ramp_skipped') else [])
for n in names: shutil.copy(d+L['base']+'regional/'+n+'.png',k+'/reg_'+n+'.png')
for n in ['fc']+[f['flow'] for f in L['frames'] if f.get('flow')]: shutil.copy(d+L['base']+'flow/'+n+'.png',k+'/flow_'+n+'.png')
for n in P['frames']:
    if n[0]=='m' or n in('o0','f100','f105','f110','f115','f120'): shutil.copy(d+P['base']+'regional/'+n+'.png',k+'/pre_'+n+'.png')
import glob; shutil.copy(glob.glob(d+'radar/v3/*/soon.bin')[0],k+'/soon.bin'); shutil.copy(tmp+'/out/meta.json',k); shutil.move(tmp+'/extra.npz',k); shutil.rmtree(dst,ignore_errors=True); shutil.move(k,dst); shutil.rmtree(tmp)
print(at,'ok',mins[0],len(mins),pl.shape)
