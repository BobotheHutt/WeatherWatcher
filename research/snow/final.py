"""python final.py dev | held: the snow chance. Shown = (1 - w) x NBM + w x fit, w the NBM's snow share. dev: cross-validated, writes coef.json. held: scored with coef.json"""
import sys,os,glob,json,numpy as np
from concurrent.futures import ThreadPoolExecutor
LE=(2,4,6,9,12,18,24,30); K=('pop','qpf','sn','psn','tmp','sky','rh','pts','ptr','pti','ptz'); INP=K[:7]
S=json.load(open(os.environ.get('WW_STATIONS','../data/stations.json'))); lon=np.array([s['lon'] for s in S])
lg=lambda x:np.log(np.clip(x,.005,.995)/(1-np.clip(x,.005,.995)))
def share(d): t=d['pts']+d['ptr']+d['pti']+d['ptz']; return np.where(t>0,d['pts']/np.maximum(t,1e-6),np.clip((274.5-d['tmp'])/2.5,0,1))
def design(d,m):
    pp,ps=lg(d['pop']/100),lg(d['psn']/100); q=np.log(np.clip(d['qpf'],.002,None)/.002); s=np.log(np.clip(d['sn'],2e-5,None)/2e-5); rh=(d['rh']-80)/10; sk=(d['sky']-70)/20; tc=(d['tmp']-268)/5
    X={'chance':[pp],'snow':[pp,ps],'snow+air':[pp,ps,q,s,rh,sk],'full':[pp,ps,q,s,rh,sk,rh**2,tc,tc**2]}[m]; return np.column_stack([np.ones(len(pp))]+X).astype(float)
def lr(X,y,w):
    c=np.zeros(X.shape[1])
    for _ in range(12): m=1/(1+np.exp(-X@c)); c+=np.linalg.solve((X*(w*m*(1-m))[:,None]).T@X+1e-2*np.eye(len(c)),X.T@(w*(y-m)))
    return c
sg=lambda X,c:1/(1+np.exp(-X@c))
def load(part):
    def one(a):
        n,f=a; z=dict(np.load(f)); R=[]
        for r in(0,12):
            for L in LE:
                h=r+L-1
                if h>=44: continue
                g={k:z[f'{k}_{r}_{L}'] for k in K}; ok=(z['hours'][h]>0)&(z['pmom'][h]>=0)&np.all([np.isfinite(g[k]) for k in K],0)
                w=share(g); ok&=w>.02; R.append(np.column_stack([np.full(ok.sum(),n),np.full(ok.sum(),L)]+[g[k][ok] for k in K]+[z['pmom'][h][ok],z['pany'][h][ok],z['amt'][h][ok],lon[ok],w[ok]]))
        return np.vstack(R)
    F=sorted(glob.glob(part+'/*.npz'))
    with ThreadPoolExecutor(4) as p: A=np.vstack(list(p.map(one,enumerate(F))))
    return A,{k:A[:,i+2] for i,k in enumerate(K)},len(F)
if __name__=='__main__':
    part=sys.argv[1]; A,d,N=load(part); n=A[:,0]; y,anyp,amt,lo,w=A[:,13],A[:,14],A[:,15],A[:,16],A[:,17]; old=d['pop']/100
    rng=np.random.default_rng(3); W=rng.integers(0,N,(2000,N)); print(part,N,'dates',len(A),'rows with a snow share; falling at the report %.4f'%y.mean())
    def cmp(e,k,t='',yy=y):
        b,b0=(e-yy)**2,(old-yy)**2; ds=np.array([(b-b0)[k&(n==i)].sum() for i in range(N)]); c=np.array([(k&(n==i)).sum() for i in range(N)]); s=ds[W].sum(1)/np.maximum(c[W].sum(1),1)
        print(f'  {t:28s} n {k.sum():7d} Brier today {b0[k].mean():.4f} new {b[k].mean():.4f}  diff {(b-b0)[k].mean():+.4f} [{np.quantile(s,.025):+.4f}, {np.quantile(s,.975):+.4f}]')
    al=np.ones(len(y),bool); C={}
    for m in(('chance','snow','snow+air','full') if part=='dev' else ('full',)):
        X=design(d,m)
        if part=='dev':
            f=np.zeros(len(y))
            for g in range(5): te=n%5==g; f[te]=sg(X[te],lr(X[~te],y[~te],w[~te]))
            C[m]=list(lr(X,y,w))
        else: f=sg(X,np.array(json.load(open('coef.json'))['full']))
        e=(1-w)*old+w*f; cmp(e,al,m)
    if part=='dev': json.dump(C,open('coef.json','w'))
    for t,k in(('mostly snow (share 0.5+)',w>=.5),('mixed (0.02 to 0.5)',w<.5),('West of 104 W',lo<-104),('East',lo>=-104),('leads 2 to 6 h',A[:,1]<=6),('9 to 12 h',(A[:,1]>6)&(A[:,1]<=12)),('18 to 30 h',A[:,1]>12)): cmp(e,k,t)
    sn=w>=.5; print('mostly snow: stated -> falling at the report (share of hours measuring 0.01)')
    for a,b in((0,2),(2,5),(5,10),(10,20),(20,30),(30,50),(50,70),(70,101)):
        o=f'  {a:3d}-{b:3d}%'
        for nm,v in(('today',old),('new',e)):
            q=sn&(v*100>=a)&(v*100<b); o+=f' | {nm} n {q.sum():6d} stated {100*v[q].mean():4.1f} falling {100*y[q].mean():4.1f} (any {100*anyp[q].mean():4.1f}, 0.01: {100*np.nanmean(amt[q]>=.01):4.1f})'
        print(o)
    for nm,v in(('today',old),('new',e)):
        for th in(.2,.3,.5): q=sn&(v>=th); print(f'  {nm} {int(th*100)}%+ : of hours with it falling, {100*y[q].sum()/y[sn].sum():.0f}% shown; when shown, falling {100*y[q].mean():.0f}%')
