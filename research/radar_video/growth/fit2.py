import glob,os,sys,datetime as dt,numpy as np; from scipy.ndimage import gaussian_filter as G
LE=(1,2,3,4,5,6); NM=['1','trend 1h','trend 2h','country trend','model growth','model country','model-ours now','model-ours then','size','sin','cos','sin2','cos2','summer sin','summer cos','summer']
SETS={'offset':[0,8],'trend':[0,1,2,3,8],'clock':[0,8,9,10,11,12,13,14,15],'model':[0,4,5,6,7,8],'trend+model':list(range(9)),'all':list(range(16))}
r0,q0=np.array([(r,q) for r in range(4,32,2) for q in range(4,66,2)]).T
def sm(a,s): return G(np.nan_to_num(a),s,mode='constant')*2*np.pi*s*s
def feats(A0,A1,A2,C,H0,HL,s,sol,ss,c=100.):     # 1 degree boxes of area: now, 1 h and 2 h ago, carried to L, model now and at L
    l=lambda a:np.log(sm(a,s)[r0,q0]+c); n=lambda a:np.log(np.nansum(a)+3*c); a0,a1,a2,cl,h0,hl=map(l,(A0,A1,A2,C,H0,HL)); o=np.ones(len(r0)); hr=2*np.pi*sol/24
    return np.column_stack([o,a0-a1,a0-a2,o*(n(A0)-n(A1)),hl-h0,o*(n(HL)-n(H0)),h0-a0,hl-cl,cl-7,np.sin(hr),np.cos(hr),np.sin(2*hr),np.cos(2*hr),ss*np.sin(hr),ss*np.cos(hr),o*ss])
def load(days,s,J=1):
    X={L:[] for L in LE}; Y,W,K,B={L:[] for L in LE},{L:[] for L in LE},{L:[] for L in LE},{L:[] for L in LE}
    for d in days:
        M=np.load(f'm/{d}.npy')[:,J]; ss=np.sin(2*np.pi*(dt.date.fromisoformat(d).timetuple().tm_yday-105)/365)
        for H in (2,5,8,11,14,17):
            try: R=np.load(f'h/{d}_{H:02d}.npy')[:,J]; Ca=np.load(f'c/{d}_{H:02d}.npy')[:,J]
            except FileNotFoundError: continue
            z=lambda a:np.isnan(a).all()
            if z(M[H]) or z(M[H-1]) or z(M[H-2]) or z(R[0]): continue
            for L in LE:
                if z(M[H+L]) or z(R[L]): continue
                x=feats(M[H],M[H-1],M[H-2],Ca[L],R[0],R[L],s,(H+(q0-129.5)/15)%24,ss); c=sm(Ca[L],s)[r0,q0]; t=sm(M[H+L],s)[r0,q0]; k=c>300
                if not k.any(): continue
                X[L].append(x[k]); Y[L].append((np.log(t+100)-np.log(c+100))[k]); W[L].append(np.sqrt(c[k])); K[L].append(np.full(k.sum(),d)); B[L].append(np.column_stack([np.full(k.sum(),H),r0[k],q0[k],t[k],c[k]]))
    return [{L:np.concatenate(Z[L]) for L in LE} for Z in (X,Y,W,K,B)]
def ridge(x,y,w,l=30.): w=w/w.mean(); A=(x*w[:,None]).T@x+l*np.eye(x.shape[1]); A[0,0]-=l; return np.linalg.solve(A,(x*w[:,None]).T@y)
if __name__=='__main__':
    D=sorted({os.path.basename(f)[:10] for f in glob.glob('c/*.npy') if os.path.basename(f)[8:10]!='15'}); rng=np.random.default_rng(0)
    for s in (1.5,3.):
        X,Y,W,K,B=load(D,s); print('region',s,'deg;',len(D),'days')
        for L in LE:
            x,y,w,k=X[L],Y[L],W[L],K[L]; mo=np.array([a[:7] for a in k]); e0=np.average(y*y,weights=w); o=f' {L} h n {len(y)} mean {np.average(y,weights=w):+.2f} typical x{np.exp(np.sqrt(e0)):.2f} |'
            for n,c in SETS.items():
                p=np.zeros(len(y))
                for m in np.unique(mo): t=mo!=m; p[~t]=x[~t][:,c]@ridge(x[t][:,c],y[t],w[t])
                o+=f' {n} {1-np.average((y-p)**2,weights=w)/e0:+.3f}'
                if n=='all': u=np.unique(k); g=np.array([(w*(y*y-(y-p)**2))[k==d].sum() for d in u]); q=np.array([(w*y*y)[k==d].sum() for d in u]); i=rng.integers(0,len(u),(2000,len(u))); lo,hi=np.percentile(g[i].sum(1)/q[i].sum(1),[2.5,97.5]); o+=f' ({lo:+.2f} to {hi:+.2f}), called right when over x1.5: {np.mean(np.sign(p)==np.sign(y),where=abs(y)>.4):.2f}'
            print(o)
