"""python official_map.py dev|held (dev first): the map after 2 hours in snow, faded and as now, against the official hourly words, the HRRR and the NBM chance, on the same reports"""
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
    _o=np.load(f'wxoff/{b}.npz')
    for r in st:
        T=r[0,0]
        if not 145<=T<=330: continue
        L=h0+T/60+.5; q=[x for x in fin.LE if x<=L][-1:]+[x for x in fin.LE if x>=L][:1]
        if len(q)<2: continue
        a=0 if q[0]==q[1] else (L-q[0])/(q[1]-q[0]); d={k:z[f'{k}_{r0}_{q[0]}']*(1-a)+z[f'{k}_{r0}_{q[1]}']*a for k in fin.K}
        w=r[:,24]; ff=fin.sg(fin.design(d,'full'),c); k=(r[:,5]>0)&np.isfinite(r[:,1])&(r[:,4]<255)&np.isfinite(ff)&(w>.02); r_=r[k]
        if not k.any(): continue
        P=coefP(cc,T,[r_[:,j-1] for j in M.SETS['all']],r_[:,3],r_[:,24]); R.append(np.column_stack([np.full(k.sum(),int(b[:8])),np.full(k.sum(),T),r_[:,1],r_[:,6],ff[k],P,r_[:,24],_o['V'][np.flatnonzero(_o['H']<=T)[-1]][k],_o['U'][np.abs(_o['mins']-T).argmin()][k],r_[:,3]]))
A=np.vstack(R); lg=fin.lg; P,f,S,T=A[:,5],A[:,4],A[:,6],A[:,1]; Q=1/(1+np.exp(-(lg(P)+lg(f))/2)); N=(1-S)*P+S*Q
now=ramp(P,.1+(.02-.1)*S,.5+(.15-.5)*S); new=ramp(N,.1,.5); D=np.unique(A[:,0]); rng=np.random.default_rng(1); W=rng.integers(0,len(D),(3000,len(D)))

Of,Hr,Nb=A[:,7],A[:,8],A[:,9]; ok=(S>=.5)&np.isfinite(Of)&np.isfinite(Hr); LV=[0,.2,.4,.65,.9]; lev=np.abs(Of[:,None]-np.array(LV)).argmin(1); y=A[:,2]
if part=='dev': json.dump([float(y[ok&(lev==j)].mean()) for j in range(5)],open('off_adj.json','w'))
adj=np.array(json.load(open('off_adj.json'))); print(part,'official says none/slight/chance/likely/certain -> snow reported here:',[f'{100*y[ok&(lev==j)].mean():.0f}% ({(ok&(lev==j)).sum()})' for j in range(5)],'| from development:',np.round(adj,2)); Oa=adj[lev]
CH=[('our faded map',N),('our map now (own chance)',P),('official words',Of),('official, adjusted',Oa),('NOAA NBM 1-hour chance',Nb)]
DR=[('our faded map',new),('our map now',now),('official, drawn with our fade',ramp(Of,.1,.5)),('official, adjusted, our fade',ramp(Oa,.1,.5)),('HRRR model (yes/no)',(Hr>=.5)*1.),('NBM chance, our fade',ramp(Nb,.1,.5))]
def tab(t,k):
    n=A[k,0]; yy=y[k]; print(f'== {t}: {k.sum()} reports, snowing {100*yy.mean():.0f}%, {len(np.unique(n))} dates'); B=lambda x:np.array([x[n==d].sum() for d in D]); cn=B(np.ones(k.sum()))
    r0=B((N[k]-yy)**2)
    for nm,v in CH: e=B((v[k]-yy)**2); u=(e-r0)[W].sum(1)/cn[W].sum(1); print(f'  chance {nm:28s} error {e.sum()/cn.sum():.4f}  minus faded [{np.quantile(u,.025):+.4f}, {np.quantile(u,.975):+.4f}]')
    m0=B(np.minimum(new[k],yy)),B(np.maximum(new[k],yy))
    for nm,s_ in DR:
        s_=s_[k]; a,o,h,mx,q=B(s_),B(yy),B(s_*yy),B(np.maximum(s_,yy)),B((s_-yy)**2); mi=B(np.minimum(s_,yy)); u=mi[W].sum(1)/mx[W].sum(1)-m0[0][W].sum(1)/m0[1][W].sum(1); print(f'  drawn  {nm:30s} area {a.sum()/o.sum():.2f} found {h.sum()/o.sum():.2f} false {1-h.sum()/a.sum():.2f} overlap {h.sum()/mx.sum():.3f} minus faded [{np.quantile(u,.025):+.3f}, {np.quantile(u,.975):+.3f}] error {q.sum()/cn.sum():.3f}')
tab('2.5 to 5.5 h',ok); tab('to 3.5 h',ok&(T<=210)); tab('4 to 5.5 h',ok&(T>=240))
