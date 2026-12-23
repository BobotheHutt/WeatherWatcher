import sys,glob,os,math,numpy as np,cv2; from multiprocessing import Pool; sys.dont_write_bytecode=True; sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','pipeline')); import field as FD
cv2.setNumThreads(1); S=os.environ['ONEFIELD']; C=FD.config(); TS=(130,160,180,240,300,360); near=lambda a,rr:[cv2.dilate(a,np.ones((2*r+1,2*r+1),np.uint8)) if r else a for r in rr]; B=(0,.02,.05,.1,.2,.3,.5,.7,1.01)
def go(f):
    z=np.load(f); r=os.path.basename(f)[:-4]; o={}
    for T in TS:
        V,F,A,dR,N,Sn=[z[f'{k}{T}'].astype(np.float32)/m for k,m in(('V',100),('F',1),('A',100),('dR',1),('N',100),('S',100))]; ob=z[f'o{T}']; ok=z[f'c{T}']&(ob<255); y=(ob==1)&ok
        ft=near(V,(0,2,6,12))+near(F/10,(0,2,6,12))+near(A,(0,2,6,12))+[dR/10,near(dR/10,(6,))[0]]; P=FD.chance(C,T,ft,N,Sn); w=float(np.clip((150-T)/30,0,1)); so=w*FD.smooth(.45,.55,V)+(1-w)*FD.solidity(C,P,Sn); so=np.where(ok,so,0); P=np.where(ok,P,0)
        h=np.digitize(P[ok],B)-1; R=np.load(S+f'/v3/ob/{r}_{T}.npy').astype(int); R[R==255]=0
        o[T]=[y.sum(),(so>.5).sum(),((so>.5)&y).sum(),so.sum(),P.sum(),((F>=10)&ok).sum(),np.bincount(h,minlength=8),np.bincount(h,y[ok],minlength=8),((R>=40)&ok).sum(),((R>=40)&ok&(so>.5)).sum(),((R>=40)&ok&(so>.1)).sum(),(so>.1).sum(),((so>.1)&y).sum()]
    return r,o
if __name__=='__main__':
    with Pool(3) as p: D=dict(p.imap_unordered(go,sorted(glob.glob(S+'/acc/prep/dev/*.npz'))))
    sea=lambda r:'summer (May-Sep)' if 5<=int(r[4:6])<=9 else 'rest of year'
    for s in ('summer (May-Sep)','rest of year'):
        rs=[r for r in D if sea(r)==s]; print(s,len(rs),'forecasts')
        for T in TS:
            q=[sum(D[r][T][k] for r in rs) for k in range(13)]; print(f'  {T/60:.1f} h: mostly solid area / real rain area {q[1]/q[0]:.2f} | faint or more {q[11]/q[0]:.2f} | color laid down {q[3]/q[0]:.2f} | sum of chances {q[4]/q[0]:.2f} | HRRR rain area {q[5]/q[0]:.2f} | of real strong storms: under solid {q[9]/max(q[8],1):.2f}, under any color {q[10]/max(q[8],1):.2f}')
        n=sum(D[r][T][6] for r in rs for T in TS[2:]); y=sum(D[r][T][7] for r in rs for T in TS[2:]); print('  chance said -> rain really there:',' '.join(f'{B[k]:.2f}-{min(B[k+1],1):.2f}: {y[k]/max(n[k],1):.2f}' for k in range(8)))
