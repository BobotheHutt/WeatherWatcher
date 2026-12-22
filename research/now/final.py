"""python final.py VAR K N OUT : the frozen form for temp; variants of the noise for dpt and wind; hidden station and visible station"""
import sys,pickle; from lib import *; from kr import krig
var,K,N,O=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),sys.argv[4]; one=len(sys.argv)>5
P=dict(a=2.5,La=30,b=2.3,Lb=150,Lz=800,Lt=600,n=1.5)
S=lambda c,Lc,n,**k:dict(c=c,Lc=Lc,n=n,**k)
VV={'temp':{'':{},'A':S(1.3,3,.2),'B':S(1.3,6,.2),'C':S(1.4,4,.1,Lt=300),'D':S(2.,4,.1)},'dpt':{'':{},'A':S(1.3,3,.2),'C':S(1.4,4,.1,Lt=300),'D':S(2.5,4,.1)},'wind':{'':{},'A':S(4,4,2),'B':S(5,4,1),'C':S(5,4,1,Lt=300)}}[var]
if one: VV={sys.argv[5] if sys.argv[5]!='-' else '':VV[sys.argv[5] if sys.argv[5]!='-' else '']}
out=[]
for f in sorted(glob.glob('c/*.npz'))[K::N]:
    c=Case(f,var=var); full=np.vstack([c.main,c.hf]); D=dist(c.lat,c.lon,c.lat,c.lon); np.fill_diagonal(D,1e9); dE=np.abs(c.el[:,None]-c.el[None]); idx=np.arange(len(c.ids))
    fn=lambda i,t:.2*c.h(i,t)+.8*c.n(i,t)
    for q in ((20,50) if K%2 else (10,35)):
        m=c.main[(c.main[:,1]>q)&(c.main[:,1]<=q+5)]; i=m[:,0].astype(int); t=m[:,1]; T=m[:,2]; ok=np.abs(T-c.h(i,t))<=c.QC; i,t,T=i[ok],t[ok],T[ok]
        if len(i)<20: continue
        r=dict(day=np.array([c.day]*len(i)),lon=c.lon[i],hour=np.full(len(i),c.hour),T=T)
        for nm,rep in(('main',c.main),('full',full)):
            v,tv=c.latest(q-5,rep); good=np.isfinite(v)[None]&(D[i]<=30)&(dE[i]<=300); d=np.where(good,D[i],1e9); e=v[d.argmin(1)]-T; e[d.min(1)>1e8]=np.nan; r['near_'+nm]=e
            if nm=='main': r['dn']=d.min(1); V,TV=v,tv
            r['own_last_'+nm]=v[i]-T
        r['HRRR']=c.h(i,t)-T; r['NBM']=c.n(i,t)-T
        t0=np.where(np.isfinite(TV),TV,0); er=V-fn(idx,t0); er[np.abs(er)>c.QC]=np.nan; g=np.where(np.isfinite(er))[0]; bs=fn(i,t); kk=24
        for tag in('hidden','visible'):
            DD=D[np.ix_(i,g)].copy()
            if tag=='visible': DD[DD>1e8]=0
            o=g[np.argpartition(DD,kk,1)[:,:kk]]; dd=D[i[:,None],o].copy(); dd[dd>1e8]=0; dt=np.abs(t[:,None]-t0[o]); Dn=D[o[:,:,None],o[:,None,:]].copy(); Dn[:,range(kk),range(kk)]=0
            for vn,dv in VV.items():
                r[f'new_{tag}{vn}']=bs+krig(dd,Dn,dE[i[:,None],o],dE[o[:,:,None],o[:,None,:]],dt,np.abs(t0[o][:,:,None]-t0[o][:,None,:]),er[o],{**P,**dv})-T
        out.append(r)
pickle.dump(out,open(f'{O}_{var}_{K}.pkl','wb'))
