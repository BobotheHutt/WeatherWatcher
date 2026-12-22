import pickle,glob,numpy as np
for var in('temp','dpt'):
    R=sum((pickle.load(open(f,'rb')) for f in glob.glob(f'j?{var}.pkl')),[]); A={k:np.concatenate([r[k] for r in R],-1) for k in R[0]}
    m=np.isfinite(A['now']); print(var,'on the hour, model data an hour old: est %.2f nearest %.2f our published hour %.2f'%tuple(np.nanmean(np.abs(A[k][m&np.isfinite(A['near'])]-A['now'][m&np.isfinite(A['near'])])) for k in('est','near','cur')))
    for q in(20,40,60,75):
        w=A['q']==q; f=A['f'][:,w];y=A['y'][:,w]; dn=(A['near']-A['cur'])[w]; dl=(A['est']-A['cur'])[w]; de=A['est'][w]-(f[0]+A['shift'][w]); ok=np.isfinite(dn)
        for j in range(4):
            g=ok&np.isfinite(y[j])&np.isfinite(f[j]); fd=max(0,1-(j+1)/4) if j<3 else 0
            if not g.any(): continue
            r=y[j]-f[j]; ws=(r[g]@de[g])/(de[g]@de[g]); e=lambda a:np.mean(np.abs(a[g]))
            print('  +%d min, hour %d: no join %.3f | today %.3f | est same rule %.3f | est, model-timed, w=.75/.5/.25 %.3f | w fit %.2f -> %.3f'%(q,j+1,e(r),e(r-fd*dn),e(r-fd*dl),e(r-fd*de),ws,e(r-ws*de)))
