"""python mapmix.py dev|held [mix a b]: the map's chance in snow: its own, the snow fit, and mixes; how each is then drawn; against reports at that moment. 145 to 330 minutes, snow at the place"""
import sys,os,glob,json,datetime as dt,numpy as np
A0='../acc'; sys.path.insert(0,A0); sys.path.insert(0,'.'); import fit as M; from grid import coefP,variants,ramp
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
        ff=fin.sg(fin.design(d,'full'),c); k=(r[:,5]>0)&np.isfinite(r[:,1])&(r[:,4]<255)&np.isfinite(ff)&(r[:,24]>=.5); r_=r[k]
        if not k.any(): continue
        P=coefP(cc,T,[r_[:,j-1] for j in M.SETS['all']],r_[:,3],r_[:,24]); R.append(np.column_stack([np.full(k.sum(),int(b[:8])),np.full(k.sum(),T),r_[:,1],r_[:,4]/100,ff[k],P,r_[:,24]]))
A=np.vstack(R); n,y,h,f,P=A[:,0],A[:,2],A[:,3],A[:,4],A[:,5]; D=np.unique(n); lg=fin.lg; mix=lambda a:1/(1+np.exp(-(a*lg(P)+(1-a)*lg(f))))
print(part,len(A),'rows',len(D),'dates, falling',{int(d):f'{int(y[n==d].sum())}/{int((n==d).sum())}' for d in D}); rng=np.random.default_rng(1); W=rng.integers(0,len(D),(2000,len(D))); cn=np.array([(n==d).sum() for d in D])
def ci(x): s=np.array([x[n==d].sum() for d in D]); q=s[W].sum(1)/cn[W].sum(1); return f'[{np.quantile(q,.025):+.4f}, {np.quantile(q,.975):+.4f}]'
V={'map now':P,'snow fit':f,**{f'mix {a}':mix(a) for a in(.25,.5,.75)}}
for k,v in V.items(): print(f'  {k:10s} Brier {np.mean((v-y)**2):.4f} minus map now {ci((v-y)**2-(P-y)**2)} mean {v.mean():.2f} of {y.mean():.2f}')
print('  drawn: solid from a to b | bias, detected, false, CSI (parts of solid) | drawn half+ with a chance under 10% | chance 50%+ with nothing drawn | correlation with the hour')
for k,v,a,b in[('map now',P,.02,.15)]+[(k,V[k],a,b) for k in('mix 0.25','mix 0.5','mix 0.75') for a,b in((.02,.15),(.05,.3),(.05,.4),(.1,.5))]:
    s=ramp(v,a,b); hit=(s*y).sum(); hh=h if k=='map now' else f; q=s>=.5; w=f>=.5
    print(f'  {k:9s} {a:.2f} {b:.2f} | {s.sum()/y.sum():.2f} {hit/y.sum():.2f} {1-hit/s.sum():.2f} {hit/np.maximum(s,y).sum():.3f} {ci(-(np.minimum(s,y)-np.minimum(ramp(P,.02,.15),y)))} | {100*(hh[q]<.1).mean():.0f}% | {100*(s[hh>=.5]<.1).mean() if (hh>=.5).any() else 0:.0f}% of {(hh>=.5).sum()} | {np.corrcoef(s,hh)[0,1]:.2f}')
