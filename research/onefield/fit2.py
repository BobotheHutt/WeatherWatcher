import sys,json,numpy as np,concurrent.futures as cf; SC=__import__('os').environ['ONEFIELD']; sys.path.insert(0,SC+'/acc'); from fit import *
D=table('dev').astype(np.float64); T,y=D[:,1],D[:,2]; ds=np.unique(D[:,0])
def f(q): te=np.isin(D[:,0],ds[q::4]) if q<4 else np.zeros(len(D),bool); return fit(design(T[~te],D[~te]),y[~te])
if __name__=='__main__':
    with cf.ProcessPoolExecutor(4) as ex: C=list(ex.map(f,[4,0,1,2,3]))
    CV={}; p=np.zeros(len(D))
    for q in range(4):
        te=np.isin(D[:,0],ds[q::4]); p[te]=pr(design(T[te],D[te]),C[q+1])
        for d in ds[q::4]: CV[str(int(d))]=[list(map(float,C[q+1][0])),float(C[q+1][1])]
    json.dump(CV,open(SC+'/acc/coef_cv.json','w')); json.dump({'c':list(map(float,C[0][0])),'b':float(C[0][1]),'n':len(D)},open(SC+'/acc/coef.json','w'))
    h=np.where(D[:,5]==255,D[:,4],D[:,5]/100); sn=D[:,25]>=.5; print(len(D),len(ds),'dates')
    for t in np.unique(T): k=T==t; print(int(t),*['%s %.2f'%(n,1e3*np.mean((x[k]-y[k])**2)) for n,x in(('one',p),('NBM',D[:,4]),('hour',h))])
    for nm,m in(('rain',~sn),('snow',sn)): print(nm,[(a,round(float(y[m&(p>=a)&(p<b)].mean()),2),int((m&(p>=a)&(p<b)).sum())) for a,b in zip([0,.05,.1,.2,.3,.5,.7],[.05,.1,.2,.3,.5,.7,1.01])])
