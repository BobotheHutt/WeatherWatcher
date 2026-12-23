"""python rain.py dev|held: days with no snow share (and with): our day chance against the highest official one, by 0.01 in measured, in the cold half of the year"""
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


"""days (06 to 06 UTC) with no snow share: our day chance against the highest official chance, by 0.01 in measured, as research/pop_day.py"""
r=[]
for g,D in zip(G,DT):
    q=np.load(f'ndfd/{D}.npz'); O={int(E):q['v'][i]/100 for i,E in enumerate(q['E'])}
    for s in range(12,121):
        if (g['R0']+s)%24!=6: continue
        x1,x2=g['p12'].get(s+12),g['p12'].get(s+24); six=[g['p6'].get(s+6*k) for k in(1,2,3,4)]; of=[O.get(E) for E in(s+6,s+18,s+30)]
        if x1 is None or x2 is None or any(v is None for v in six) or any(v is None for v in of): continue
        ld=round(s/24); z=.1123*lg(x1)+.0397*lg(x2)+.42*lg(np.max(six,0))+.315*lg(1-(1-x1)*(1-x2))+.0427*ld-.2883; w=np.nanmax(g['w'][s:s+24],0); am=g['amt'][s:s+24]; ours=np.maximum(1/(1+np.exp(-z)),g['pm'][s:s+24].max(0)); o=np.max(of,0)
        k=((g['fall'][s:s+24]>=0).sum(0)>=22)&np.isfinite(ours)&np.isfinite(o); r.append(np.column_stack([np.full(k.sum(),g['n']),o[k],ours[k],(np.nansum(np.nan_to_num(am),0)>=.01)[k],w[k],np.full(k.sum(),ld)]))
A=np.vstack(r); n=A[:,0].astype(int)
for t,k in(('no snow',A[:,4]<=.02),('some snow',A[:,4]>.02),('no snow, days 1-2',(A[:,4]<=.02)&(A[:,5]<=2)),('no snow, days 3-5',(A[:,4]<=.02)&(A[:,5]>2))): cmp(t+' (official / ours)',n[k],A[k,1],A[k,2],A[k,3])
