"""python days.py dev|held: hours 31 to 48 with the hourly fit; hours in the NBM's 6-hour blocks (49 to 144) with a block fit; days and nights. dev writes days.json; held scores it"""
import sys,glob,json,os,datetime as dt,numpy as np
from concurrent.futures import ThreadPoolExecutor
import final as F
part=sys.argv[1]; H1C=np.array(json.load(open('coef.json'))['full']); S=json.load(open(os.environ.get('WW_DATA','../data')+'/stations.json')); off=np.rint(np.array([s['lon'] for s in S])/15).astype(int); lg,sg=F.lg,F.sg
FL=sorted(glob.glob(f'days/{part}/*.npz')); f6=lambda p:np.floor(100*sg(np.column_stack([np.ones(p.size),lg(p.ravel())]),np.array([-1.7989,.8574]))+.5).reshape(p.shape)/100
def rhum(t,td): e=lambda x:np.exp(17.625*(x-273.15)/(x-273.15+243.04)); return np.clip(100*e(td)/e(t),1,100)
def blockdes(P,Q,SN,T,RH,SK,L): d=dict(pop=P*100,psn=P*100,qpf=Q/6,sn=SN/6,tmp=T,rh=RH,sky=SK); X=F.design(d,'full'); return np.column_stack([np.delete(X,2,1),(L-96)/48.,(L-96)/48.*X[:,1]])
def load(a):
    n,f=a; z=dict(np.load(f)); ns=len(S); fall=z['fall'][:144]; amt=z['amt'][:144]; R0=int(os.path.basename(f)[8:10]); st=np.zeros((4,144,ns),np.float32)+np.nan   # nbm chance, share, fall fit inputs kept by hour
    pm=np.full((144,ns),np.nan); w=pm.copy(); pf=pm.copy(); bl=[]
    sh=lambda L:np.where((t:=z[f'pts_{L}']+z[f'ptr_{L}']+z[f'pti_{L}']+z[f'ptz_{L}'])>0,z[f'pts_{L}']/np.maximum(t,1e-6),np.clip((274.5-z[f'tmp_{L}'])/2.5,0,1))
    for L in range(1,49):
        if f'pop1_{L}' not in z or f'psn1_{L}' not in z or f'pts_{L}' not in z: continue
        d=dict(pop=z[f'pop1_{L}'],qpf=z[f'qpf1_{L}'],sn=z[f'sn1_{L}'],psn=z[f'psn1_{L}'],tmp=z[f'tmp_{L}'],sky=z[f'sky_{L}'],rh=rhum(z[f'tmp_{L}'],z[f'td_{L}']))
        pm[L-1]=d['pop']/100; w[L-1]=sh(L); pf[L-1]=sg(F.design(d,'full'),H1C)
    B={}
    for E in range(6,145,6):
        if f'pop6_{E}' not in z or f'tmp_{E-3}' not in z: continue
        m=lambda k:(z[f'{k}_{E-3}']+z[f'{k}_{E}'])/2; t=m('tmp'); B[E]=blockdes(z[f'pop6_{E}']/100,z[f'qpf6_{E}'],z[f'sn6_{E}'],t,rhum(t,m('td')),m('sky'),np.full(ns,E-3.)); p6=f6(z[f'pop6_{E}']/100)
        for h in range(E-6,E):
            if np.isnan(pm[h]).all(): pm[h]=p6; w[h]=sh(E if h>=E-3 else E-3); bl.append(h)
    return dict(n=n,R0=R0,pm=pm,w=w,pf=pf,B=B,bl=bl,fall=fall,amt=amt,p6={E:z[f'pop6_{E}']/100 for E in range(6,145,6) if f'pop6_{E}' in z},p12={E:z[f'pop12_{E}']/100 for E in range(12,145,6) if f'pop12_{E}' in z})
with ThreadPoolExecutor(4) as p: G=list(p.map(load,enumerate(FL)))
N=len(G); rng=np.random.default_rng(3); W=rng.integers(0,N,(2000,N)); print(part,N,'dates')
def cmp(t,n,old,new,y):
    b0,b=(old-y)**2,(new-y)**2; ds=np.bincount(n,b-b0,N); c=np.bincount(n,minlength=N); s=ds[W].sum(1)/np.maximum(c[W].sum(1),1); print(f'  {t:30s} n {len(y):7d} falling {y.mean():.3f} | Brier today {b0.mean():.4f} new {b.mean():.4f} [{np.quantile(s,.025):+.4f}, {np.quantile(s,.975):+.4f}]')
def rel(old,new,y):
    for nm,v in(('today',old),('new',new)): print('    '+nm+': '+' '.join(f'{int(a*100)}-{int(min(b,1)*100)}%:{100*y[q].mean():.0f}({q.sum()})' for a,b in((0,.05),(.05,.1),(.1,.2),(.2,.3),(.3,.5),(.5,.7),(.7,1.01)) if (q:=(v>=a)&(v<b)).sum()>50))
# hours 31 to 48, the hourly fit as it is
r=[]
for g in G:
    for h in range(30,48):
        if h in g['bl']: continue
        k=(g['fall'][h]>=0)&(g['w'][h]>.02)&np.isfinite(g['pf'][h]); r.append(np.column_stack([np.full(k.sum(),g['n']),g['pm'][h][k],g['w'][h][k],g['pf'][h][k],g['fall'][h][k]]))
A=np.vstack(r); new=(1-A[:,2])*A[:,1]+A[:,2]*A[:,3]; print('hours 31 to 48, hourly fit'); cmp('all with a snow share',A[:,0].astype(int),A[:,1],new,A[:,4]); q=A[:,2]>=.5; rel(A[q,1],new[q],A[q,4])
# hours in 6-hour blocks
r=[]
for g in G:
    for h in range(48,144):
        E=h//6*6+6
        if E not in g['B'] or h not in g['bl']: continue
        k=(g['fall'][h]>=0)&(g['w'][h]>.02)&np.isfinite(g['B'][E]).all(1); r.append(np.column_stack([np.full(k.sum(),g['n']),np.full(k.sum(),h),g['pm'][h][k],g['w'][h][k],g['fall'][h][k],g['B'][E][k]]))
A=np.vstack(r); n=A[:,0].astype(int); y=A[:,4]; X=A[:,5:]; w=A[:,3]
if part=='dev':
    f=np.zeros(len(y))
    for t in range(5): te=n%5==t; f[te]=sg(X[te],F.lr(X[~te],y[~te],w[~te]))
    C={'block':list(F.lr(X,y,w))}
else: C=json.load(open('days.json')); f=sg(X,np.array(C['block']))
new=(1-w)*A[:,2]+w*f; print('hours 49 to 144, block fit')
for t,k in(('all with a snow share',n>=0),('49 to 72',A[:,1]<72),('73 to 96',(A[:,1]>=72)&(A[:,1]<96)),('97 to 144',A[:,1]>=96)): cmp(t,n[k],A[k,2],new[k],y[k])
q=w>=.5; rel(A[q,2],new[q],y[q]); BC=np.array(C['block'])
# days (24 h) and nights (12 h) by standard time: the shown hours, the period chance as the page has it (timeline.js popPeriod), against precipitation at any routine report
r=[]
for g in G:
    hh=np.where(np.isfinite(g['pf']),g['pf'],np.nan)
    for h in g['bl']:
        E=h//6*6+6; hh[h]=sg(np.nan_to_num(g['B'][E]),BC) if E in g['B'] else np.nan
    mix=(1-g['w'])*g['pm']+g['w']*hh
    for night in(0,1):
        ln=12 if night else 24
        for o in np.unique(off):
            j=np.flatnonzero(off==o); s0=((18 if night else 0)-o-g['R0'])%24
            for s in range(s0,144-ln+1,24):
                M,Wt,Pm=mix[s:s+ln,j],g['w'][s:s+ln,j],g['pm'][s:s+ln,j]; fl=g['fall'][s:s+ln,j]; am=np.nansum(np.nan_to_num(g['amt'][s:s+ln,j]),0)
                a=int(np.rint((s+g['R0'])/6)*6)-g['R0']; six=[g['p6'].get(a+6*q+6) for q in range(ln//6)]
                if any(v is None for v in six): continue
                if night: per=g['p12'].get(a+12)
                else:
                    x1,x2=g['p12'].get(a+12),g['p12'].get(a+24)
                    if x1 is None or x2 is None: continue
                    per=1/(1+np.exp(-(.1123*lg(x1[j])+.0397*lg(x2[j])+.42*lg(np.max([v[j] for v in six],0))+.315*lg(1-(1-x1[j])*(1-x2[j]))+.0427*(s//24)-.2883)))
                if per is None: continue
                per=per[j] if night else per; mx=np.max(M,0); old=np.maximum(per,np.max(Pm,0)); sw=np.sum(Wt*M,0)/np.maximum(np.sum(M,0),1e-9)
                k=((fl>=0).sum(0)>=ln-2)&np.isfinite(mx)&np.isfinite(per)&(sw>.02); y=(fl==1).any(0); cnt=(np.maximum(fl,0)).sum(0)
                r.append(np.column_stack([np.full(k.sum(),g['n']),np.full(k.sum(),night),np.full(k.sum(),s),old[k],per[k],mx[k],(1-np.prod(1-M,0))[k],sw[k],y[k],am[k]>=.01,cnt[k],np.mean(M,0)[k]]))
A=np.vstack(r); np.save(f'days_{part}.npy',A.astype(np.float32))
for night in(0,1):
    a=A[A[:,1]==night]; n=a[:,0].astype(int); y=a[:,8]; w=a[:,7]; X=np.column_stack([np.ones(len(a)),lg(a[:,4]),lg(a[:,5]),lg(a[:,6]),a[:,2]/72.])
    if part=='dev':
        f=np.zeros(len(y))
        for t in range(5): te=n%5==t; f[te]=sg(X[te],F.lr(X[~te],y[~te],w[~te]))
        C[['day','night'][night]]=list(F.lr(X,y,w))
    else: f=sg(X,np.array(C[['day','night'][night]]))
    new=np.maximum((1-w)*a[:,3]+w*f,a[:,5]); print(['days','nights'][night],'measured 0.01: %.3f'%a[:,9].mean())
    for t,k in(('all with a snow share',n>=0),('first 48 h',a[:,2]<30),('later',a[:,2]>=30)): cmp(t,n[k],a[k,3],new[k],y[k])
    cmp('mostly snow',n[w>=.5],a[w>=.5,3],new[w>=.5],y[w>=.5]); sp=C.get('span0'); cmp('  highest hour only',n[w>=.5],a[w>=.5,3],np.maximum(a[:,3],a[:,5])[w>=.5],y[w>=.5]); rel(a[w>=.5,3],new[w>=.5],y[w>=.5])
# one formula for any stretch of hours (the rest of today can be any length): the highest hour, the hours together, the length
r=[]
for g in G:
    hh=g['pf'].copy()
    for h in g['bl']:
        E=h//6*6+6; hh[h]=sg(np.nan_to_num(g['B'][E]),BC) if E in g['B'] else np.nan
    mix=(1-g['w'])*g['pm']+g['w']*hh
    for ln in(1,3,6,9,12,18,24):
        for s in range((g['n']*5)%7,144-ln+1,17):
            M,Wt,Pm=mix[s:s+ln],g['w'][s:s+ln],g['pm'][s:s+ln]; fl=g['fall'][s:s+ln]; mx=np.max(M,0); sw=np.sum(Wt*M,0)/np.maximum(np.sum(M,0),1e-9)
            k=((fl>=0).sum(0)>=ln-(ln>6))&np.isfinite(mx)&(sw>.02); r.append(np.column_stack([np.full(k.sum(),g['n']),np.full(k.sum(),ln),mx[k],(1-np.prod(1-M,0))[k],sw[k],(fl==1).any(0)[k],np.full(k.sum(),s),np.max(Pm,0)[k]]))
A=np.vstack(r); n=A[:,0].astype(int); y=A[:,5]; w=A[:,4]; ll=np.log(A[:,1]); a_,b_=lg(A[:,2]),lg(A[:,3]); X=np.column_stack([np.ones(len(A)),a_,b_,ll,ll*a_,ll*b_])
if part=='dev':
    f=np.zeros(len(y))
    for t in range(5): te=n%5==t; f[te]=sg(X[te],F.lr(X[~te],y[~te],w[~te]))
    C['span']=list(F.lr(X,y,w))
else: f=sg(X,np.array(C['span']))
print('any stretch of hours, mostly snow: against the highest hour alone (new chance)')
for ln in(1,3,6,9,12,18,24): k=(A[:,1]==ln)&(w>=.5); cmp(f'{ln} hours',n[k],A[k,2],np.maximum(f,A[:,2])[k],y[k])
k=(A[:,1]>=12)&(w>=.5); rel(A[k,7],np.maximum(f,A[:,2])[k],y[k])
D_=np.load(f'days_{part}.npy').astype(float); w=D_[:,7]; hrs=np.where(D_[:,1]>0,12,24); a_,b_,ll=lg(D_[:,5]),lg(D_[:,6]),np.log(hrs); f=sg(np.column_stack([np.ones(len(D_)),a_,b_,ll,ll*a_,ll*b_]),np.array(C['span'])); new=np.maximum((1-w)*D_[:,3]+w*f,D_[:,5])
for night in(0,1):
    print('AS BUILT:',['days','nights'][night])
    for t,k in(('all with a snow share',w>0),('first 48 h',D_[:,2]<30),('mostly snow',w>=.5)): k=k&(D_[:,1]==night); cmp(t,D_[k,0].astype(int),D_[k,3],new[k],D_[k,8])
    rel(D_[k,3],new[k],D_[k,8])
if part=='dev': json.dump(C,open('days.json','w')); print({k:np.round(v,3).tolist() for k,v in C.items()})
