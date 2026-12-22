"""python inp.py dev|held: snow hours when the corrected NBM chance is put into the formulas in use (a), or replaces their result by the snow share (b)"""
import sys,os,glob,json,datetime as dt,numpy as np
A0=os.environ.get('WW_ACC','../acc')+''; sys.path.insert(0,A0); sys.path.insert(0,'.'); from grid import coefP,variants; import fit as M
import importlib.util as u; sp=u.spec_from_file_location('fin','final.py'); fin=u.module_from_spec(sp); sp.loader.exec_module(fin)
part=sys.argv[1]; c=np.array(json.load(open('coef.json'))['full']); lg=fin.lg; sig=lambda z:1/(1+np.exp(-z)); R=[]; BN=[.7997,.8403,.8757,.9103]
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
        w=fin.share(d); ff=fin.sg(fin.design(d,'full'),c); k=(r[:,5]>0)&np.isfinite(r[:,1])&(r[:,4]<255)&np.isfinite(ff)&(w>.02); e=r[k]
        if not len(e): continue
        kk=int((t0.minute+T)//60)-1; bn=BN[min(max(kk-1,0),3)]; n0=e[:,3]; w=w[k]; ff=ff[k]; nc=(1-w)*n0+w*ff; h=e[:,4]/100
        P=coefP(cc,T,[e[:,j-1] for j in M.SETS['all']],e[:,3],e[:,24]); sol=variants(T,e[:,2],e[:,8],e[:,20]*10,e[:,12]*10,e[:,7],e[:,4],e[:,3],P,None,e[:,24])['live']
        R.append(np.column_stack([np.full(len(e),int(b[:8])),np.full(len(e),2+(T>210)),e[:,1],h,sig(lg(h)+bn*(lg(nc)-lg(n0))),(1-w)*h+w*ff,w,sol,e[:,24]]))
A=np.vstack(R); B=np.load(f'f2_{part}.npy'); X=[]
for kk in(0,1):
    a=B[B[:,1]==kk]; old,ff,wet,n0,w=a[:,3],a[:,4],a[:,5]>0,a[:,8],a[:,9]; nc=(1-w)*n0+w*ff; m=sig(lg(old)+(.6533 if kk==0 else .4373)*(lg(nc)-lg(n0))); m=np.where(wet&(kk==1),old,m)
    X.append(np.column_stack([a[:,0],np.full(len(a),kk),a[:,2],old,m,(1-w)*old+w*ff,w,wet,w]))
A=np.vstack([A]+X); rng=np.random.default_rng(1)
def show(t,k,V):
    a=A[k]; D=np.unique(a[:,0]); n=np.array([(a[:,0]==d).sum() for d in D]); W=rng.integers(0,len(D),(2000,len(D))); y=a[:,2]
    print(f'{t}: {len(a)} rows, {len(D)} dates, snowing {int(y.sum())} ({y.mean():.2f})')
    for nm,v in V: 
        s=np.array([((v[k]-y)**2-(a[:,3]-y)**2)[a[:,0]==d].sum() for d in D]); q=s[W].sum(1)/n[W].sum(1); lo=[f'{100*y[(v[k]>=p)&(v[k]<r)].mean():.0f}' if ((v[k]>=p)&(v[k]<r)).sum()>20 else '-' for p,r in((0,.05),(.05,.1),(.1,.2),(.2,.3),(.3,.5),(.5,.7),(.7,1.01))]
        print(f'   {nm:22s} Brier {np.mean((v[k]-y)**2):.4f} [{np.quantile(q,.025):+.4f}, {np.quantile(q,.975):+.4f}] mean {v[k].mean():.2f} | snowing when it says 0-5,5-10,10-20,20-30,30-50,50-70,70+: '+' '.join(lo))
V=[('today',A[:,3]),('a corrected input',A[:,4]),('b replaced',A[:,5]),('mean of logits',sig((lg(A[:,3])+lg(A[:,5]))/2))]; s=A[:,6]>=.5; L=A[:,1]
show('hours 2 to 5, mostly snow',(L>=2)&s,V); show('  mixed (share under 0.5)',(L>=2)&~s,V)
show('hour now, dry on radar',(L==0)&s&(A[:,7]==0),V); show('hour now, wet on radar',(L==0)&s&(A[:,7]>0),V); show('next hour, dry on radar',(L==1)&s&(A[:,7]==0),V); show('next hour, wet on radar',(L==1)&s&(A[:,7]>0),V)
k=(L>=2)&(A[:,8]>=.5); z=A[k]; q=z[:,7]>=.5; print('map draws snow half solid+:',q.sum(),'snowing %.0f%%'%(100*z[q,2].mean()),'| hour under 10%: '+', '.join(f'{nm} {100*(v[k][q]<.1).mean():.0f}%' for nm,v in V),'| nothing drawn but 60%+: '+', '.join(f'{nm} {int(((v[k]>=.6)&(z[:,7]<.1)).sum())}' for nm,v in V))
