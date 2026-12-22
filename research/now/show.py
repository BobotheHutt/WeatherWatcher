import pickle,glob,numpy as np,sys
R=sum((pickle.load(open(f,'rb')) for f in sorted(glob.glob(sys.argv[1]))),[]); ks=[k for k in R[0] if k not in('day','lon','hour','T','dn')]
A={k:np.concatenate([r.get(k,np.full(len(r['T']),np.nan)) for r in R]) for k in ks+['day','lon','dn']}; m=np.isfinite(A['near_main']); W=A['lon']<-104; U,di=np.unique(A['day'],return_inverse=True); rng=np.random.default_rng(1)
print('rows',len(m),'with station',m.sum(),'days',len(U)); print('%-18s  all: MAE bias >3 >5 | West MAE >5 | near<8 | no station'%'')
for k in ks:
    x=A[k]; f=lambda mm,g:g(np.abs(x[mm&np.isfinite(x)])) if (mm&np.isfinite(x)).any() else np.nan
    d=np.where(m,np.abs(x)-np.abs(A['near_main']),0); d=np.nan_to_num(d); s=np.bincount(di,d); n=np.bincount(di,m); q=rng.integers(0,len(U),(1000,len(U))); ci=np.percentile(s[q].sum(1)/n[q].sum(1),[2.5,97.5])
    print('%-18s %.3f %+.2f %4.1f%% %4.1f%% | %.2f %4.1f%% | %.2f | %.2f   vs nearest [%.2f,%.2f]'%(k,f(m,np.mean),np.nanmean(x[m]),f(m,lambda a:100*(a>3).mean()),f(m,lambda a:100*(a>5).mean()),f(m&W,np.mean),f(m&W,lambda a:100*(a>5).mean()),f(m&(A['dn']<8),np.mean),f(~m,np.mean),*ci))
