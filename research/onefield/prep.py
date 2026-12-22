# per run: station rows (inputs, now, report truth) and grids at the scored leads -> prep/<part>/<run>.npz
import sys,os,glob,time,datetime as dt,numpy as np,cv2; SC=__import__('os').environ['ONEFIELD']
import json; sys.path.insert(0,SC+'/acc'); sys.path.append('./research'); import t3,t9; from fld import *
from scipy.ndimage import maximum_filter
TS=(120,130,145,160,180,210,240,270,300,330,360); RAD=(0,2,6,12); q8=lambda x,k:np.clip(np.rint(x*k),0,255).astype(np.uint8)
def go(P,out):
    R=Run(P); d=R.t0.date(); st=[s for s in t3.stations()]; b=R.m['bounds']; lat=np.array([s['lat'] for s in st]); lon=np.array([s['lon'] for s in st])
    cx=np.floor((lon-b['west'])/(b['east']-b['west'])*R.W).astype(int); yN,yS=t3.merc_y(b['north']),t3.merc_y(b['south']); cy=np.floor((yN-np.array([t3.merc_y(a) for a in lat]))/(yN-yS)*R.H).astype(int)
    ok=(cx>=0)&(cy>=0)&(cx<R.W)&(cy<R.H); cx,cy=cx.clip(0,R.W-1),cy.clip(0,R.H-1); t9.STEPS=TS; Y=t9.truth_steps(d,R.t0,[s['id'] for s in st]); M=np.load(SC+'/data/mr.npz'); G={}; S=[]
    for i,T in enumerate(TS):
        n,cn,dn=R.now(T); I=R.inputs(T)
        nd=lambda x:[maximum_filter(x,2*r+1) if r else x for r in RAD]; col=[f[cy,cx] for X,k in((I['V'],1),(I['F'],.1),(I['A'],1),(I['dR'],.1)) for f in nd((X*k).astype(np.float32))]
        fl=t9.mrms_flag(R.t0+dt.timedelta(minutes=T)); o=np.full((R.H,R.W),255,np.uint8)
        if fl is not None:
            mi,mj=M['mi'],M['mj']; f2=fl[mi.clip(0,3499),mj.clip(0,6999)]; o=np.where(M['ins']&(f2>-3),(f2>0).astype(np.uint8),255)
        ch=R.chance(T); S.append(np.column_stack([np.full(len(st),T),Y[i],n[cy,cx],I['N'][cy,cx],ch[cy,cx],I['cov'][cy,cx]&cn[cy,cx]&ok,o[cy,cx],dn[cy,cx],*col,I['S'][cy,cx]]).astype(np.float32))
        G[f'n{T}']=q8(n,100); G[f'o{T}']=o; G[f'c{T}']=I['cov']&cn; G[f'd{T}']=q8(np.maximum(dn,0),1); G[f'h{T}']=ch
        for k,m in(('V',100),('F',1),('A',100),('dR',1),('N',100),('S',100)): G[f'{k}{T}']=q8(I[k],m)
    np.savez_compressed(out+'.t.npz',st=np.stack(S),date=str(d),**G); os.replace(out+'.t.npz',out)
if __name__=='__main__':
    part=sys.argv[1]; n,k=int(sys.argv[2]),int(sys.argv[3]); os.makedirs(f'{SC}/acc/prep/{part}',exist_ok=True)
    if not os.path.exists(SC+'/data/mr.npz'):
        import sys as _s; _s.path.append('./pipeline'); R=Run(sorted(glob.glob(f'{SC}/acc/{part}/2???????????'))[0]); la,lo=t9.regional_latlon(R.m); mi=np.round((54.995-la)/.01).astype(np.int32); mj=np.round((lo+129.995)/.01).astype(np.int32); np.savez(SC+'/data/mr.npz',mi=mi,mj=mj,ins=(mi>=0)&(mi<3500)&(mj>=0)&(mj<7000))
    for P in sorted(glob.glob(f'{SC}/acc/{part}/2???????????'))[k::n]:
        o=f'{SC}/acc/prep/{part}/{os.path.basename(P)}.npz'
        if P.endswith('.tmp') or os.path.exists(o) or not os.path.exists(P+'/extra.npz'): continue
        t=time.time()
        try: go(P,o); print(os.path.basename(P),round(time.time()-t),flush=True)
        except Exception as e: import traceback; print(P,traceback.format_exc()[-500:],flush=True)
