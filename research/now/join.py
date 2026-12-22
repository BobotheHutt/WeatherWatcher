import sys,glob,json,pickle,datetime as d,numpy as np; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__))); from lib import dist; from kr import krig
K,var=int(sys.argv[1]),sys.argv[2]; P=dict(a=2.5,La=30,b=2.3,Lb=150,Lz=800,Lt=600,c=1.3,Lc=3,n=.2)
if var=='wind': P.update(c=4,Lc=4,n=2)
S=json.load(open('../data/stations.json')); pos={s['id']:i for i,s in enumerate(S)}; la=np.array([s['lat'] for s in S]);lo=np.array([s['lon'] for s in S]);el=np.array([s['elev'] or 0 for s in S]); D=dist(la,lo,la,lo); np.fill_diagonal(D,1e9); Z=np.abs(el[:,None]-el[None])
out=[]
for f in sorted(glob.glob('o*.npz'))[K::4]:
    k=f[1:11]; T=d.datetime.strptime(k,'%Y%m%d%H'); p=(T-d.timedelta(hours=1)).strftime('a%Y%m%d%H.npz')
    try: A=np.load('a'+k+'.npz'); B=np.load(p)
    except Exception: continue
    N,H,Cc=A['nbm_'+var],A['hrrr_'+var],A['corr_'+var]; b=.2*H+.8*N; b0=b[0]+B['hrrr_'+var][0]-H[0]; G=np.vstack([b0,b[:7]]); 
    z=np.load(f); ii=np.array([pos.get(i,-1) for i in z['id']]); x=z['x'][:,[0,{'temp':1,'dpt':2,'wind':3}[var]]]; ok=(ii>=0)&np.isfinite(x[:,1]); ii,tt,vv=ii[ok],x[ok,0],x[ok,1]
    fn=lambda i,t:(lambda a,j:G[j,i]*(1-(a-j))+G[j+1,i]*(a-j))(np.clip((t+60)/60,0,6.99),np.clip((t+60)/60,0,6.99).astype(int))
    hv=np.full((6,len(S)),np.nan); hd=np.full((6,len(S)),99.)
    for i,t,v in zip(ii,tt,vv):
        h=int(round(t/60))
        if 0<=h<6 and abs(t-60*h)<=12 and abs(t-60*h)<hd[h,i]: hd[h,i]=abs(t-60*h); hv[h,i]=v
    for q in (20,40,60,75):
        w=(tt<=q-5)&(tt>q-90); o=np.argsort(tt[w],kind='stable'); V=np.full(len(S),np.nan);Tv=np.zeros(len(S)); V[ii[w][o]]=vv[w][o]; Tv[ii[w][o]]=tt[w][o]
        idx=np.arange(len(S)); er=V-fn(idx,Tv); er[np.abs(er)>20]=np.nan; g=np.where(np.isfinite(er))[0]
        i=idx[np.isfinite(Cc[:,idx]).all(0)&np.isfinite(V)][q%3::3]; kk=24; DD=D[np.ix_(i,g)]; o=g[np.argpartition(DD,kk,1)[:,:kk]]; Dn=D[o[:,:,None],o[:,None,:]].copy(); Dn[:,range(kk),range(kk)]=0
        est=fn(i,np.full(len(i),q))+krig(D[i[:,None],o],Dn,Z[i[:,None],o],Z[o[:,:,None],o[:,None,:]],np.abs(q-Tv[o]),np.abs(Tv[o][:,:,None]-Tv[o][:,None,:]),er[o],P)
        near=np.where((D[i]<=30)&(Z[i]<=300)&np.isfinite(V)[None],D[i],1e9); nv=np.where(near.min(1)<1e8,V[near.argmin(1)],np.nan)
        # truth at q for q=60 only (the full hour); the forecast for the hours after
        h0=q//60; h1=h0+1; base1=G[h1+1,i]; bq=fn(i,np.full(len(i),float(q)))
        cur=Cc[h0-1,i] if h0>=1 else Cc[0,i]-(G[2,i]-G[1,i])
        out.append(dict(q=np.full(len(i),q),day=np.full(len(i),int(k[:8])),est=est,near=nv,cur=cur,shift=bq-base1,f=np.stack([Cc[h1-1+j,i] for j in range(4)]),y=np.stack([hv[h1+j,i] if h1+j<6 else np.full(len(i),np.nan) for j in range(4)]),now=hv[h0,i] if q==60 else np.full(len(i),np.nan)))
pickle.dump(out,open(f'j{K}{var}.pkl','wb'))
