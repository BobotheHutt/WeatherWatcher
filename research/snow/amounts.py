"""python amounts.py dev|held: the hour's amount in snow hours 2 to 5: scaled as today, by the corrected chances, and the NBM's own, against the hourly amounts reported"""
import sys,os,glob,json,datetime as dt,numpy as np
A0=os.environ.get('WW_ACC','../acc')+''; sys.path.insert(0,A0); sys.path.insert(0,'.'); from grid import coefP,variants; import fit as M
import importlib.util as u; sp=u.spec_from_file_location('fin','final.py'); fin=u.module_from_spec(sp); sp.loader.exec_module(fin)
part=sys.argv[1]; c=np.array(json.load(open('coef.json'))['full']); lg=fin.lg; sig=lambda z:1/(1+np.exp(-z)); R=[]; seen=set(); BN=[.7997,.8403,.8757,.9103]
C=json.load(open(A0+'/coef.json')); C=[C['c'],C['b']]; CV=json.load(open(A0+'/coef_cv.json'))
for f in sorted(glob.glob(f'{A0}/prep/{part}/2*.npz')):
    b=os.path.basename(f)[:12]; g=f'{part}/{b[:8]}.npz'
    if not os.path.exists(g): continue
    t0=dt.datetime.strptime(b,'%Y%m%d%H%M'); z=np.load(g); st=np.load(f)['st']; r0=12 if t0.hour>=14 else 0; h0=max(t0.hour+t0.minute/60-r0,.5); cc=CV.get(b[:8],C) if part=='dev' else C
    for r in st:
        T=r[0,0]
        if not 145<=T<=330: continue
        L=h0+T/60+.5; q=[x for x in fin.LE if x<=L][-1:]+[x for x in fin.LE if x>=L][:1]
        if len(q)<2: continue
        a=0 if q[0]==q[1] else (L-q[0])/(q[1]-q[0]); d={k:z[f'{k}_{r0}_{q[0]}']*(1-a)+z[f'{k}_{r0}_{q[1]}']*a for k in fin.K}
        w=fin.share(d); ff=fin.sg(fin.design(d,'full'),c); k=(r[:,5]>0)&np.isfinite(r[:,1])&(r[:,4]<255)&np.isfinite(ff)&(w>.02)&np.isfinite(d['qpf']); e=r[k]
        if not len(e): continue
        kk=int((t0.minute+T)//60)-1; n0=e[:,3]; w=w[k]; ff=ff[k]; nc=(1-w)*n0+w*ff; h=e[:,4]/100; hr=t0.hour+int((t0.minute+T)//60)
        if hr>=z['amt'].shape[0] or (int(b[:12]),kk) in seen: continue
        seen.add((int(b[:12]),kk)); am=z['amt'][hr][k]; q=d['qpf'][k]/25.4; ok=np.isfinite(am)&(am>=0)&(w>=.5)&(n0>=.01)&(z['pmom'][hr][k]>=0)
        new=(1-w)*h+w*ff; R.append(np.column_stack([np.full(len(e),int(b[:8])),am,q*h/np.maximum(n0,.01),q*new/np.maximum(nc,.01),q])[ok])
A=np.vstack(R); print(part,len(A),'snow hours 2 to 5 with a measured amount, dates',len(np.unique(A[:,0])),'| total measured %.1f in'%A[:,1].sum())
D=np.unique(A[:,0]); rng=np.random.default_rng(1); W=rng.integers(0,len(D),(2000,len(D))); n=np.array([(A[:,0]==x).sum() for x in D])
for nm,j in(('today',2),('new',3),('NBM as it is',4)): e=np.abs(A[:,j]-A[:,1]); e0=np.abs(A[:,2]-A[:,1]); s=np.array([(e-e0)[A[:,0]==x].sum() for x in D])[W].sum(1)/n[W].sum(1); print(f'  {nm:13s} total {A[:,j].sum():.1f} in, mean error {1000*e.mean():.3f} thousandths [{1000*np.quantile(s,.025):+.3f}, {1000*np.quantile(s,.975):+.3f}], squared {1e6*np.mean((A[:,j]-A[:,1])**2):.1f}, correlation {np.corrcoef(A[:,j],A[:,1])[0,1]:.3f}')
