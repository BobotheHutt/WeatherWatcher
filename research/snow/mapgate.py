"""python mapgate.py dev|held: per stored run, the faded snow map against the hours, as pipeline/fieldcheck.py judges them"""
import sys,os,glob,json,datetime as dt,numpy as np
A0=os.environ.get('WW_ACC','../acc')+''; sys.path.insert(0,A0); sys.path.insert(0,'.'); import fit as M; from grid import coefP,variants,ramp
import importlib.util as u; sp=u.spec_from_file_location('fin','final.py'); fin=u.module_from_spec(sp); sp.loader.exec_module(fin)
part=sys.argv[1]; c=np.array(json.load(open('coef.json'))['full']); C=json.load(open(A0+'/coef.json')); C=[C['c'],C['b']]; CV=json.load(open(A0+'/coef_cv.json')); R=[]
for f in sorted(glob.glob(f'{A0}/prep/{part}/2*.npz')):
    b=os.path.basename(f)[:12]; g=f'{part}/{b[:8]}.npz'
    if not os.path.exists(g): continue
    t0=dt.datetime.strptime(b,'%Y%m%d%H%M'); z=np.load(g); st=np.load(f)['st']; r0=12 if t0.hour>=14 else 0; h0=t0.hour+t0.minute/60-r0
    if h0<.5: h0=max(h0,.5)
    cc=CV.get(b[:8],C) if part=='dev' else C          # the winter dates are in neither fit of the map
    for r in st:
        T=r[0,0]
        if not 145<=T<=330: continue
        L=h0+T/60+.5; q=[x for x in fin.LE if x<=L][-1:]+[x for x in fin.LE if x>=L][:1]
        if len(q)<2: continue
        a=0 if q[0]==q[1] else (L-q[0])/(q[1]-q[0]); d={k:z[f'{k}_{r0}_{q[0]}']*(1-a)+z[f'{k}_{r0}_{q[1]}']*a for k in fin.K}
        w=r[:,24]; ff=fin.sg(fin.design(d,'full'),c); k=(r[:,5]>0)&np.isfinite(r[:,1])&(r[:,4]<255)&np.isfinite(ff)&(w>.02); r_=r[k]
        if not k.any(): continue
        P=coefP(cc,T,[r_[:,j-1] for j in M.SETS['all']],r_[:,3],r_[:,24]); R.append(np.column_stack([np.full(k.sum(),int(b[:8])),np.full(k.sum(),T),r_[:,1],r_[:,6],ff[k],P,r_[:,24],r_[:,4]/100,np.full(k.sum(),int(b))]))
A=np.vstack(R); lg=fin.lg; P,f,S,T=A[:,5],A[:,4],A[:,6],A[:,1]; Q=1/(1+np.exp(-(lg(P)+lg(f))/2)); N=(1-S)*P+S*Q
now=ramp(P,.1+(.02-.1)*S,.5+(.15-.5)*S); new=ramp(N,.1,.5); D=np.unique(A[:,0]); rng=np.random.default_rng(1); W=rng.integers(0,len(D),(3000,len(D)))

h=(1-S)*A[:,7]+S*f; k=S>=.5; print(part,'per run, snow: n, half solid+, chance 60+, correlation, 60%+ with nothing drawn, half solid+ under 10%'); R=[]
for r in np.unique(A[:,8]):
    z=k&(A[:,8]==r); a,b=new[z],h[z]; hi,dr=b>=.6,a>=.5
    if (hi|dr).sum()<50: continue
    R.append((np.corrcoef(a,b)[0,1],(a[hi]<.1).mean() if hi.sum()>=50 else np.nan,(b[dr]<.1).mean() if dr.sum()>=50 else np.nan)); print('  ',int(r),z.sum(),dr.sum(),hi.sum(),'%.2f %.2f %.2f'%R[-1])
R=np.array(R); print('  range: corr min %.2f, missing max %.2f, extra max %.2f'%(R[:,0].min(),np.nanmax(R[:,1]),np.nanmax(R[:,2])))
