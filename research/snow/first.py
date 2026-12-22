"""python first.py dev|held: the issue's hour (what is left of it) and H+1 where it is snow, from the stored radar runs: today's rule, the snow fit, and combinations, against the reports"""
import sys,os,glob,json,zlib,datetime as dt,numpy as np
sys.path.insert(0,'.'); import final as F
part=sys.argv[1]; c=np.array(json.load(open('coef.json'))['full']); R=[]; S=json.load(open('../data/stations.json')); la=np.array([s['lat'] for s in S]); lo=np.array([s['lon'] for s in S]); m_=lambda x:np.log(np.tan(np.pi/4+np.radians(x)/2))
for D in sorted(glob.glob(f'../acc/{part}/2???????????')):
    b=os.path.basename(D); g=f'{part}/{b[:8]}.npz'
    if not os.path.exists(g) or not os.path.exists(D+'/soon.bin'): continue
    M=json.load(open(D+'/meta.json')); B=M['bounds']; W,H=1750,1143; raw=open(D+'/soon.bin','rb').read(); tx,ty=-(-W//32),-(-H//32); off=np.frombuffer(raw[:4*(tx*ty+1)],'<u4')
    x=np.floor((lo-B['west'])/(B['east']-B['west'])*W).astype(int); y=np.floor((m_(B['north'])-m_(la))/(m_(B['north'])-m_(B['south']))*H).astype(int); ok=(x>=0)&(y>=0)&(x<W)&(y<H)
    red=np.zeros((25,len(S)),np.uint8); near=red.copy(); hr=np.full((5,len(S)),255,np.uint8)
    for q in np.unique((y//32*tx+x//32)[ok]):
        a=np.frombuffer(zlib.decompress(raw[off[q]:off[q+1]]),np.uint8); k=np.flatnonzero(ok&(y//32*tx+x//32==q)); st=a[:25*6*1024].reshape(25,6,32,32); h5=a[-5*1024:].reshape(5,32,32)
        red[:,k]=st[:,2,y[k]%32,x[k]%32]; near[:,k]=st[:,3,y[k]%32,x[k]%32]; hr[:,k]=h5[:,y[k]%32,x[k]%32]
    t0=dt.datetime.fromisoformat(M['issued'][:19]); z=np.load(g); mn=t0.minute+t0.second/60; mins=np.arange(25)*5; r0=12 if t0.hour>=14 else 0
    for kk in (0,1):
        s_=(mins<60-mn) if kk==0 else (mins>=60-mn)&(mins<120-mn)
        hh=t0.hour+kk; L=hh-r0+1; q=[v for v in F.LE if v<=L][-1:]+[v for v in F.LE if v>=L][:1]
        if hh>=44 or len(q)<2 or not s_.any(): continue
        a=0 if q[0]==q[1] else (L-q[0])/(q[1]-q[0]); d={k:z[f'{k}_{r0}_{q[0]}']*(1-a)+z[f'{k}_{r0}_{q[1]}']*a for k in F.K}
        w=F.share(d); fit=F.sg(F.design(d,'full'),c); cov=(red[s_]>0).all(0)&ok; wet=(red[s_]>=11).any(0); nr=(near[s_]>=11).any(0); lw=red[s_][-1]>=11
        yy=z['pmom'][hh]; k=cov&(yy>=0)&np.isfinite(fit)&(w>=.5)&(hr[0]<255)
        old=1/(1+np.exp(-(-2.3121+.6533*F.lg(d['pop']/100)+2.7148*wet))) if kk==0 else np.where(wet,.4526,hr[0]/100)
        R.append(np.column_stack([np.full(k.sum(),int(b[:8])),np.full(k.sum(),kk),yy[k],old[k],fit[k],wet[k],nr[k],lw[k]]))
A=np.vstack(R); print(part,'dates',{int(d):(int((A[:,0]==d).sum()),int(A[A[:,0]==d,2].sum())) for d in np.unique(A[:,0])}); np.save(f'first_{part}.npy',A)
lg=F.lg
def des(A): f=lg(A[:,4]); return np.column_stack([np.ones(len(A)),f,A[:,5],A[:,6]*(1-A[:,5])])
CF={}
for kk in(0,1):
    a=A[A[:,1]==kk]; y=a[:,2]; V={'today':a[:,3],'snow fit':a[:,4],'mean of logits':1/(1+np.exp(-(lg(a[:,3])+lg(a[:,4]))/2))}
    if part=='dev':
        o=np.zeros(len(a)); ds=np.unique(a[:,0])
        for d in ds: te=a[:,0]==d; o[te]=F.sg(des(a[te]),F.lr(des(a[~te]),y[~te],np.ones((~te).sum())))
        CF[kk]=list(F.lr(des(a),y,np.ones(len(a)))); print('  coef',np.round(CF[kk],2))
    else: o=F.sg(des(a),np.array(json.load(open('first.json'))[str(kk)]))
    V['fit + radar']=o; print(['the issue hour','H+1'][kk],len(a),'rows, falling %.3f'%y.mean(),'| '+', '.join(f'{k} {np.mean((v-y)**2):.4f} (mean {v.mean():.2f})' for k,v in V.items()))
    for nm,k in(('radar wet',a[:,5]>0),('near',(a[:,5]==0)&(a[:,6]>0)),('dry',a[:,6]==0)): print(f'    {nm:9s} n {k.sum():5d} falling {y[k].mean():.2f} | today {a[k,3].mean():.2f} fit {a[k,4].mean():.2f} fit+radar {o[k].mean():.2f}')
if part=='dev': json.dump(CF,open('first.json','w'))
