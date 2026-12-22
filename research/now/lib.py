import numpy as np,glob,os
QC={'temp':20.,'dpt':20.,'wind':25.}; COL={'temp':2,'dpt':3,'wind':4}
def lin(a,t,t0): # a: (k,n) at times t0 (min); value at t for station idx handled by caller
    return a
class Case:
    def __init__(s,f,hf=True,var='temp'):
        z=np.load(f); s.day=os.path.basename(f)[:8]; s.hour=int(os.path.basename(f)[8:10]); s.ids=z['ids']; s.lat=z['lat'];s.lon=z['lon'];s.el=np.where(np.isfinite(z['elev']),z['elev'],0)
        s.H=z['h_'+var].astype(float); s.N=z['n_'+var].astype(float); s.R=z['r_temp'].astype(float)
        r=z['rep'][:,[0,1,COL[var]]]; s.main=r[np.isfinite(r[:,2])]
        s.hf=np.zeros((0,3))
        p=f.replace('c/','hf/').replace('h/','hhf/') if f.startswith('h/') else f.replace('c/','hf/')
        if hf and os.path.exists(p):
            q=np.load(p); pos={i:k for k,i in enumerate(s.ids)}; k=np.array([pos.get(i,pos.get(i[1:] if len(i)==4 and i[0]=='K' else i,-1)) for i in q['id']]); x=q['x'][:,[0,COL[var]-1]]; ok=(k>=0)&np.isfinite(x[:,1]); s.hf=np.column_stack([k[ok],x[ok]])
        s.QC=QC[var]
    def h(s,i,t): # HRRR valid at T-60,T,T+60
        t=np.asarray(t,float); a=np.clip((t+60)/60,0,2); j=np.minimum(a.astype(int),1); w=a-j; i=np.asarray(i,int); return s.H[j,i]*(1-w)+s.H[j+1,i]*w
    def n(s,i,t): # NBM valid T, T+60; before T by the HRRR's change
        t=np.asarray(t,float); i=np.asarray(i,int); w=np.clip(t/60,0,1); v=s.N[0,i]*(1-w)+s.N[1,i]*w; return np.where(t<0,v+s.h(i,t)-s.h(i,0*t),v)
    def rtma(s,i,t,q): # the newest analysis published by run time q (24 min after its time), moved on by the HRRR
        k=int(np.floor((q-24+30)/15)); k=max(0,min(4,k)); ts=-30+15*k; i=np.asarray(i,int); return s.R[k,i]+s.h(i,t)-s.h(i,np.full(np.shape(i),ts))
    def latest(s,q,rep,maxage=90): # newest report of each station with time<=q
        r=rep[(rep[:,1]<=q)&(rep[:,1]>q-maxage)]; o=np.argsort(r[:,1],kind='stable'); r=r[o]; v=np.full(len(s.ids),np.nan);t=v.copy(); k=r[:,0].astype(int); v[k]=r[:,2]; t[k]=r[:,1]; return v,t
def dist(la,lo,lb,ob):
    a=np.radians(la)[:,None];b=np.radians(lb)[None]; x=(np.radians(lo)[:,None]-np.radians(ob)[None])*np.cos((a+b)/2); return 6371*np.hypot(a-b,x)
