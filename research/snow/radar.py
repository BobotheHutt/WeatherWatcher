"""python radar2.py dev|held: hours 2 to 5 of the radar runs where it is snow: today's hour chance, the NBM snow fit, and their logit mixes"""
import sys,os,json,datetime as dt,numpy as np
A0=os.environ.get('WW_ACC','../acc'); sys.path.insert(0,A0); import fit as F; sys.path.insert(0,'.')
import importlib.util as u; sp=u.spec_from_file_location('fin','final.py'); fin=u.module_from_spec(sp); sp.loader.exec_module(fin)
import glob; part=sys.argv[1]; c=np.array(json.load(open('coef.json'))['full']); R=[]
for f in sorted(glob.glob(f'{A0}/prep/{part}/2*.npz')):
    b=os.path.basename(f)[:12]; g=f'{part}/{b[:8]}.npz'
    if not os.path.exists(g): continue
    t0=dt.datetime.strptime(b,'%Y%m%d%H%M'); z=np.load(g); st=np.load(f)['st']
    r0=12 if t0.hour>=14 else 0; h0=t0.hour+t0.minute/60-r0     # the newest 00 or 12 UTC run at least 2 hours old
    if h0<1: continue
    for r in st:
        T=r[0,0]
        if not 145<=T<=330: continue
        L=h0+T/60+.5; q=[x for x in fin.LE if x<=L][-1:]+[x for x in fin.LE if x>=L][:1]
        if len(q)<2: continue
        a=0 if q[0]==q[1] else (L-q[0])/(q[1]-q[0]); d={k:z[f'{k}_{r0}_{q[0]}']*(1-a)+z[f'{k}_{r0}_{q[1]}']*a for k in fin.K}
        w=fin.share(d); ff=fin.sg(fin.design(d,'full'),c); k=(r[:,5]>0)&np.isfinite(r[:,1])&(r[:,4]<255)&np.isfinite(ff)&(r[:,24]>=.5)
        R.append(np.column_stack([np.full(k.sum(),int(b[:8])),np.full(k.sum(),T),r[k,1],r[k,4]/100,ff[k],r[k,3],r[k,24]]))
A=np.vstack(R); y=A[:,2]; h,f=A[:,3],A[:,4]; mix=lambda a:1/(1+np.exp(-(a*fin.lg(h)+(1-a)*fin.lg(f))))
print(part,len(A),'rows; reports of it falling by date',{int(d):(int((A[:,0]==d).sum()),int(y[A[:,0]==d].sum())) for d in np.unique(A[:,0])})
V={'today':h,'NBM 1-hour':A[:,5],'snow fit':f,'max(today, fit)':np.maximum(h,f),'mix 1/4 today':mix(.25)}
D=np.unique(A[:,0]); rng=np.random.default_rng(1); W=rng.integers(0,len(D),(2000,len(D))); n=np.array([(A[:,0]==d).sum() for d in D])
for k,v in V.items():
    s=np.array([((v-y)**2-(h-y)**2)[A[:,0]==d].sum() for d in D]); bs=s[W].sum(1)/n[W].sum(1); print(f'  {k:16s} Brier {np.mean((v-y)**2):.4f} minus today [{np.quantile(bs,.025):+.4f}, {np.quantile(bs,.975):+.4f}] mean stated {v.mean():.3f}, falling {y.mean():.3f}')
for a,b in((0,.05),(.05,.1),(.1,.2),(.2,.3),(.3,.5),(.5,.7),(.7,1.01)): print('  %2d-%3d%%'%(100*a,100*b),' | '.join('%s n %5d falling %4.1f'%(k,((v>=a)&(v<b)).sum(),100*y[(v>=a)&(v<b)].mean()) for k,v in(('today',h),('fit',f)) if ((v>=a)&(v<b)).sum()))
