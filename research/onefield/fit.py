# the one field's chance of precipitation at a moment: logistic on station reports, weights changing smoothly with the lead; cross-validated by date
import numpy as np,glob,sys,json; from scipy.optimize import minimize
SC=__import__('os').environ['ONEFIELD']
def table(part):
    R=[]
    for f in sorted(glob.glob(f'{SC}/acc/prep/{part}/2*.npz')):
        z=np.load(f); S=z['st'].reshape(-1,25); d=int(str(z['date']).replace('-','')); k=(S[:,5]>0)&np.isfinite(S[:,1]); R.append(np.column_stack([np.full(k.sum(),d),S[k]]))
    return np.concatenate(R)
# columns: 0 date 1 T 2 report 3 now 4 NBM 5 hour chance 6 cover 7 flag 8 dn 9-12 V 13-16 F/10 17-20 A 21-24 dR/10
lg=lambda p:np.log(np.clip(p,.005,.995)/(1-np.clip(p,.005,.995)))
SETS={'plain':list(range(9,21))+[21,23],'all':list(range(9,21))+[21,23],'noNBM':list(range(9,21))+[21,23]}
def design(T,V,name='all'):                             # T: minutes; V: columns 0.. as the table
    u=((T-120)/180.)[:,None]; B=np.column_stack([V[:,SETS[name]]]+([] if name=='noNBM' else [lg(V[:,4])])+[np.ones(len(V))]); B=B if name!='all' else np.column_stack([B,B*V[:,25:26]]); return np.column_stack([B,B*u,B*u*u])
def fit(X,y,l2=3.):
    m,s=X.mean(0),X.std(0)+1e-9; m[-1]=0; Z=(X-m)/s; Z=np.column_stack([Z,np.ones(len(Z))]); r=np.ones(Z.shape[1])*l2; r[-1]=0
    def f(w): 
        z=Z@w; p=1/(1+np.exp(-z)); return np.sum(np.logaddexp(0,z)-y*z)+.5*np.sum(r*w*w),Z.T@(p-y)+r*w
    w=minimize(f,np.zeros(Z.shape[1]),jac=True,method='L-BFGS-B',options={'maxiter':250}).x; c=w[:-1]/s; return c,w[-1]-np.sum(c*m)
pr=lambda X,c:1/(1+np.exp(-(X@c[0]+c[1])))
if __name__=='__main__':
    D=table('dev'); T=D[:,1]; y=D[:,2]; ds=np.unique(D[:,0]); print(len(D),'rows',len(ds),'dates; wet share %.4f'%y.mean()); P={}
    for n in SETS:
        X=design(T,D,n); p=np.zeros(len(D))
        for q in range(4):
            te=np.isin(D[:,0],ds[q::4]); p[te]=pr(X[te],fit(X[~te],y[~te]))
        P[n]=p
    P['NBM']=D[:,4]; P['hour chance']=np.where(D[:,5]==255,D[:,4],D[:,5]/100)
    for t in np.unique(T):
        k=T==t; print(int(t),'Brier x1000 | clim %.2f |'%(1e3*y[k].mean()*(1-y[k].mean())),' '.join(f'{n} {1e3*np.mean((p[k]-y[k])**2):.2f}' for n,p in P.items()))
    p=P['all']; print('reliability (chance given: observed, n)',[(f'{a:.2f}',round(float(y[(p>=a)&(p<b)].mean()),3),int(((p>=a)&(p<b)).sum())) for a,b in zip([0,.02,.05,.1,.2,.3,.5,.7],[.02,.05,.1,.2,.3,.5,.7,1.01])])
    c=fit(design(T,D),y); json.dump({'c':list(map(float,c[0])),'b':float(c[1]),'n':len(D)},open(SC+'/acc/coef.json','w'))
    CV={}
    for q in range(4):
        te=np.isin(D[:,0],ds[q::4]); cc=fit(design(T[~te],D[~te]),y[~te])
        for d in ds[q::4]: CV[str(int(d))]=[list(map(float,cc[0])),float(cc[1])]
    json.dump(CV,open(SC+'/acc/coef_cv.json','w'))
