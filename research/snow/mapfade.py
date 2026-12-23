"""python mapfade.py dev|held: the map after 2 hours in snow, as drawn now (solid from 2 to 15%) and with the corrected snow chance on rain's scale (10 to 50%)"""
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
        P=coefP(cc,T,[r_[:,j-1] for j in M.SETS['all']],r_[:,3],r_[:,24]); R.append(np.column_stack([np.full(k.sum(),int(b[:8])),np.full(k.sum(),T),r_[:,1],r_[:,6],ff[k],P,r_[:,24]]))
A=np.vstack(R); lg=fin.lg; P,f,S,T=A[:,5],A[:,4],A[:,6],A[:,1]; Q=1/(1+np.exp(-(lg(P)+lg(f))/2)); N=(1-S)*P+S*Q
now=ramp(P,.1+(.02-.1)*S,.5+(.15-.5)*S); new=ramp(N,.1,.5); D=np.unique(A[:,0]); rng=np.random.default_rng(1); W=rng.integers(0,len(D),(3000,len(D)))
def show(t,k,c):
    k=k&(A[:,c]<2); y=A[k,c]; n=A[k,0]; a,b=now[k],new[k]; m=lambda s:np.array([[s[n==d].sum(),y[n==d].sum(),(s*y)[n==d].sum(),np.maximum(s,y)[n==d].sum(),((s-y)**2)[n==d].sum(),(n==d).sum()] for d in D]); Ma,Mb=m(a),m(b)
    st=lambda M:(M[...,0]/M[...,1],M[...,2]/M[...,1],1-M[...,2]/M[...,0],M[...,2]/M[...,3],M[...,4]/M[...,5]); pa,pb=st(Ma.sum(0)),st(Mb.sum(0)); Ba,Bb=st(Ma[W].sum(1)),st(Mb[W].sum(1)); print(f'{t}: {k.sum()} reports, snowing {int(y.sum())}, {len(np.unique(n))} dates')
    for nm,x,z,u,v in zip(('area drawn / observed','found','false','overlap (CSI)','squared error'),pa,pb,Ba,Bb): print(f'   {nm:22s} now {x:.3f} new {z:.3f}  difference [{np.nanquantile(v-u,.025):+.3f}, {np.nanquantile(v-u,.975):+.3f}]')
    on=y==1; print(f'   real snow: not drawn at all now {100*(a[on]<=.02).mean():.0f}% new {100*(b[on]<=.02).mean():.0f}% | faint (under a third) {100*((a[on]>.02)&(a[on]<1/3)).mean():.0f}% {100*((b[on]>.02)&(b[on]<1/3)).mean():.0f}% | near full {100*(a[on]>2/3).mean():.0f}% {100*(b[on]>2/3).mean():.0f}%')
q=S>=.5; print(part); show('STATIONS, mostly snow, 2.5 to 5.5 h',q,2); show('RADAR FLAG at the stations, mostly snow',q,3); show('stations, mixed',~q,2); show('stations, 145 to 210 min',q&(T<=210),2); show('stations, 240 to 330 min',q&(T>210),2)
yy=A[:,2]; print('  overlap by date now/new:',' '.join(f"{int(d)}:{(now*yy)[z].sum()/np.maximum(now,yy)[z].sum():.2f}/{(new*yy)[z].sum()/np.maximum(new,yy)[z].sum():.2f}" for d in D if (z:=q&(A[:,0]==d)).any() and yy[z].sum()>30))
hr=(1-S)*P+S*f; 
