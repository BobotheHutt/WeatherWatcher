"""python official.py dev|held: 12-hour periods where it is snow: the official NWS chance, the live site's rule, the corrected hours and the day formula, on the same rows"""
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
with ThreadPoolExecutor(4) as p: G=list(p.map(load,enumerate(FL))); DT=[os.path.basename(f)[:10] for f in FL]
N=len(G); rng=np.random.default_rng(3); W=rng.integers(0,N,(2000,N)); print(part,N,'dates')
def cmp(t,n,old,new,y):
    b0,b=(old-y)**2,(new-y)**2; ds=np.bincount(n,b-b0,N); c=np.bincount(n,minlength=N); s=ds[W].sum(1)/np.maximum(c[W].sum(1),1); print(f'  {t:30s} n {len(y):7d} falling {y.mean():.3f} | Brier today {b0.mean():.4f} new {b.mean():.4f} [{np.quantile(s,.025):+.4f}, {np.quantile(s,.975):+.4f}]')
def rel(old,new,y):
    for nm,v in(('today',old),('new',new)): print('    '+nm+': '+' '.join(f'{int(a*100)}-{int(min(b,1)*100)}%:{100*y[q].mean():.0f}({q.sum()})' for a,b in((0,.05),(.05,.1),(.1,.2),(.2,.3),(.3,.5),(.5,.7),(.7,1.01)) if (q:=(v>=a)&(v<b)).sum()>50))

"""12-hour periods where it is snow: the official NWS chance, the live site's rule, the corrected hours, and the span formula, on the same rows"""
C=json.load(open('days.json')); BC=np.array(C['block']); SP=np.array([.1559,.5629,.4545,-.318,-.1094,.0195]); lon=np.array([s['lon'] for s in S]); r=[]
for g,D in zip(G,DT):
    if not os.path.exists(f'ndfd/{D}.npz'): continue
    q=np.load(f'ndfd/{D}.npz'); hh=g['pf'].copy()
    for h in g['bl']:
        E=h//6*6+6; hh[h]=sg(np.nan_to_num(g['B'][E]),BC) if E in g['B'] else np.nan
    cor=np.where(np.isfinite(hh),(1-g['w'])*g['pm']+g['w']*hh,g['pm'])
    for i,E in enumerate(q['E']):
        p=g['p12'].get(int(E)); off_=q['v'][i]/100
        if p is None: continue
        sl=slice(E-12,E); M,wt,pm,fl=cor[sl],g['w'][sl],g['pm'][sl],g['fall'][sl]; am=g['amt'][sl]; mx=M.max(0); sw=(wt*M).sum(0)/np.maximum(M.sum(0),1e-9)
        a,b,n=lg(mx),lg(1-np.prod(1-M,0)),np.log(12.); sp=sg(np.column_stack([np.ones(len(a)),a,b,np.full(len(a),n),n*a,n*b]),SP)
        k=((fl>=0).sum(0)>=11)&np.isfinite(mx)&np.isfinite(p)&np.isfinite(off_)&(sw>=.5); live=np.maximum(p,pm.max(0)); new=np.maximum(p,mx)
        r.append(np.column_stack([np.full(k.sum(),g['n']),np.full(k.sum(),E),off_[k],live[k],new[k],np.maximum((1-sw)*new+sw*sp,mx)[k],(fl==1).any(0)[k],(np.nansum(np.nan_to_num(am),0)>=.01)[k],lon[k]]))
A=np.vstack(r); n=A[:,0].astype(int); ds=np.unique(n); print(part,'12-hour periods, mostly snow; dates',len(ds)); W=np.random.default_rng(3).integers(0,len(ds),(3000,len(ds)))
def show(t,k,c,yn):
    y=A[k,c]; cn=np.array([(n[k]==d).sum() for d in ds]); print(f'{t}: {k.sum()} periods, {yn} in {100*y.mean():.0f}%')
    for nm,j in(('official NWS',2),('live site',3),('snow fix',4),('fix + day formula',5)):
        v=A[k,j]; e=(v-y)**2-(A[k,2]-y)**2; s=np.array([e[n[k]==d].sum() for d in ds]); u=s[W].sum(1)/np.maximum(cn[W].sum(1),1)
        rl=' '.join(f'{int(100*a)}-{int(min(b,1)*100)}:{100*y[z].mean():.0f}' if (z:=(v>=a)&(v<b)).sum()>50 else f'{int(100*a)}-{int(min(b,1)*100)}:-' for a,b in((0,.05),(.05,.15),(.15,.25),(.25,.55),(.55,.75),(.75,1.01)))
        print(f'   {nm:18s} error {np.mean((v-y)**2):.4f} vs official [{np.quantile(u,.025):+.4f}, {np.quantile(u,.975):+.4f}] mean {100*v.mean():.0f}% | said:happened {rl}')
al=n>=0; show('ALL, snow falling',al,6,'reported'); show('ALL, 0.01 in measured',al,7,'measured'); show('first 48 h, falling',A[:,1]<=48,6,'reported'); show('later, falling',A[:,1]>48,6,'reported'); show('West, falling',A[:,8]<-104,6,'reported'); show('East, falling',A[:,8]>=-104,6,'reported')
