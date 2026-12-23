import sys,os,glob,numpy as np,cv2; from multiprocessing import Pool; import sf; from sf import *
D=np.load('sf.npy',allow_pickle=True).item(); A=np.concatenate(list(D.values())); B=fit(A[:,[0,1,2]],A[:,8],A[:,9])
def adj(X,P,Sn): q=1/(1+np.exp(-(X[0]*B[0]+X[1]*B[1]+X[2]*B[2]+B[3]))); return (1-Sn)*q+Sn*P
def one(f):
    r=os.path.basename(f)[:-4]; o={}
    for T in (160,240):
        ok,y,P,Sn,X=inputs(f,T); y=y&ok; ch=np.load(f)[f'h{T}'].astype(np.float32); R=[]
        for p in (P,adj(X,P,Sn)):
            so=np.where(ok,FD.solidity(C,p,Sn),0); a=so>.5; u,v=cv2.blur(np.float32(so),(7,7)),cv2.blur(np.float32(y),(7,7)); R+=[((p-y)[ok]**2).sum(),ok.sum(),p[ok].sum(),y.sum(),(a&y).sum(),a.sum(),((u-v)**2).sum(),(u*u).sum()+(v*v).sum()]
        k=ok&(ch<255); R+=[(ch[k]/100).sum(),y[k].sum()]; o[T]=np.array(R,float)
    return r,o
if __name__=='__main__':
    part=sys.argv[1]; print('weights',B.round(4)); fs=sorted(glob.glob(S+f'/acc/prep/{part}/*.npz'))
    with Pool(3) as p: G=dict(p.imap_unordered(one,fs))
    rng=np.random.default_rng(0)
    for nm,k in (('summer',lambda r:5<=int(r[4:6])<=9),('rest',lambda r:not 5<=int(r[4:6])<=9)):
        ds=sorted({r[:8] for r in G if k(r)}); Q=np.array([sum(G[r][T] for r in G if r[:8]==d for T in (160,240)) for d in ds]); q=Q.sum(0); m=lambda q,i:(q[...,i]/q[...,i+1],q[...,i+4]/(q[...,i+5]+q[...,i+3]-q[...,i+4]),1-q[...,i+6]/q[...,i+7]); i=rng.integers(0,len(ds),(2000,len(ds))); b=Q[i].sum(1); df=[np.percentile(y-x,[2.5,97.5]) for x,y in zip(m(b,0),m(b,8))]
        print(part,nm,len(ds),'days | Brier %.5f -> %.5f [%+.5f %+.5f] | CSI %.3f -> %.3f [%+.3f %+.3f] | nearby (FSS) %.3f -> %.3f [%+.3f %+.3f]'%tuple(v for x,y,(l,h) in zip(m(q,0),m(q,8),df) for v in (x,y,l,h)),'| chances over rain %.2f -> %.2f | solid area over rain %.2f -> %.2f | Today hour chance over rain at the moment %.2f'%(q[2]/q[3],q[10]/q[3],q[5]/q[3],q[13]/q[3],q[16]/q[17]))
