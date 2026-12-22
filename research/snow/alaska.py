import final as F, json
F.LE=(4,9,18,30); F.S=[dict(lon=x['geometry']['coordinates'][0]) for x in json.load(open('ak.json'))['features']]
import numpy as np; F.lon=np.array([s['lon'] for s in F.S]); A,d,N=F.load('ak'); y,w,n=A[:,13],A[:,17],A[:,0]; f=F.sg(F.design(d,'full'),np.array(json.load(open('coef.json'))['full'])); o=d['pop']/100; e=(1-w)*o+w*f
D=np.array([((e-y)**2-(o-y)**2)[n==i].sum() for i in range(N)]); c=np.array([(n==i).sum() for i in range(N)]); W=np.random.default_rng(1).integers(0,N,(2000,N)); b=D[W].sum(1)/c[W].sum(1)
print('Alaska',N,'dates',len(y),'rows falling %.3f'%y.mean(),'today %.4f new %.4f'%(((o-y)**2).mean(),((e-y)**2).mean()),np.round(np.quantile(b,[.025,.975]),4))
for nm,v in(('today',o),('new',e)): print(nm,' '.join(f'{int(a*100)}-{int(g*100)}%:{100*y[q].mean():.0f}({q.sum()})' for a,g in((0,.05),(.05,.1),(.1,.2),(.2,.3),(.3,.5),(.5,.7),(.7,1.01)) if (q:=(v>=a)&(v<g)&(w>=.5)).sum()>20))
