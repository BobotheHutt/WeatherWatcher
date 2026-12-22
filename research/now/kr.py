import numpy as np
def cov(d,dz,dt,p): return (p['a']*np.exp(-d/p['La'])+p['b']*np.exp(-d/p['Lb'])+p.get('c',0)*np.exp(-d/p.get('Lc',3)))*np.exp(-dz/p['Lz'])*np.exp(-dt/p['Lt'])
def krig(D,Dn,dz,dzn,dt,dtn,e,p):
    # D (m,k) target-obs, Dn (m,k,k) obs-obs; e (m,k), nan = missing
    bad=~np.isfinite(e); c0=np.where(bad,0,cov(D,dz,dt,p)); C=cov(Dn,dzn,dtn,p); C[bad[:,:,None]|bad[:,None,:]]=0; k=D.shape[1]; C[:,range(k),range(k)]+=np.where(bad,1e6,p['n'])
    w=np.linalg.solve(C,c0[...,None])[...,0]; return (w*np.where(bad,0,e)).sum(1)
