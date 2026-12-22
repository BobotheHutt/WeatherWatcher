"""python rest.py dev|held: the rest of today where it is snow (worker/timeline.js restOfToday and summarize as they are), with today's hours and with the corrected ones"""
import sys,glob,json,os,datetime as dt,numpy as np
from concurrent.futures import ThreadPoolExecutor
import final as F
part=sys.argv[1]; H1C=np.array(json.load(open('coef.json'))['full']); S=json.load(open(os.environ.get('WW_DATA','../data')+'/stations.json')); off=np.rint(np.array([s['lon'] for s in S])/15).astype(int); lg,sg=F.lg,F.sg
FL=sorted(glob.glob(f'days/{part}/*.npz')); f6=lambda p:np.floor(100*sg(np.column_stack([np.ones(p.size),lg(p.ravel())]),np.array([-1.7989,.8574]))+.5).reshape(p.shape)/100
def rhum(t,td): e=lambda x:np.exp(17.625*(x-273.15)/(x-273.15+243.04)); return np.clip(100*e(td)/e(t),1,100)
def blockdes(P,Q,SN,T,RH,SK,L): d=dict(pop=P*100,psn=P*100,qpf=Q/6,sn=SN/6,tmp=T,rh=RH,sky=SK); X=F.design(d,'full'); return np.column_stack([np.delete(X,2,1),(L-96)/48.,(L-96)/48.*X[:,1]])
def load(a):
    n,f=a; z=dict(np.load(f)); ns=len(S); fall=z['fall'][:144]; amt=z['amt'][:144]; R0=int(os.path.basename(f)[8:10]); st=np.zeros((4,144,ns),np.float32)+np.nan   # nbm chance, share, fall fit inputs kept by hour
    pm=np.full((144,ns),np.nan); w=pm.copy(); pf=pm.copy(); bl=[]
    sh=lambda L:np.where((t:=z[f'pts_{L}']+z[f'ptr_{L}']+z[f'pti_{L}']+z[f'ptz_{L}'])>0,z[f'pts_{L}']/np.maximum(t,1e-6),np.clip((274.5-z[f'tmp_{L}'])/2.5,0,1))
    for L in range(1,49):
        if f'pop1_{L}' not in z or f'psn1_{L}' not in z or f'pts_{L}' not in z: continue
        d=dict(pop=z[f'pop1_{L}'],qpf=z[f'qpf1_{L}'],sn=z[f'sn1_{L}'],psn=z[f'psn1_{L}'],tmp=z[f'tmp_{L}'],sky=z[f'sky_{L}'],rh=rhum(z[f'tmp_{L}'],z[f'td_{L}']))
        pm[L-1]=d['pop']/100; w[L-1]=sh(L); pf[L-1]=sg(F.design(d,'full'),H1C)
    B={}
    for E in range(6,145,6):
        if f'pop6_{E}' not in z or f'tmp_{E-3}' not in z: continue
        m=lambda k:(z[f'{k}_{E-3}']+z[f'{k}_{E}'])/2; t=m('tmp'); B[E]=blockdes(z[f'pop6_{E}']/100,z[f'qpf6_{E}'],z[f'sn6_{E}'],t,rhum(t,m('td')),m('sky'),np.full(ns,E-3.)); p6=f6(z[f'pop6_{E}']/100)
        for h in range(E-6,E):
            if np.isnan(pm[h]).all(): pm[h]=p6; w[h]=sh(E if h>=E-3 else E-3); bl.append(h)
    return dict(n=n,R0=R0,pm=pm,w=w,pf=pf,B=B,bl=bl,fall=fall,amt=amt,p6={E:z[f'pop6_{E}']/100 for E in range(6,145,6) if f'pop6_{E}' in z},p12={E:z[f'pop12_{E}']/100 for E in range(12,145,6) if f'pop12_{E}' in z})
with ThreadPoolExecutor(4) as p: G=list(p.map(load,enumerate(FL))); DT=[os.path.basename(f)[:10] for f in FL]
N=len(G); rng=np.random.default_rng(3); W=rng.integers(0,N,(2000,N)); print(part,N,'dates')
def cmp(t,n,old,new,y):
    b0,b=(old-y)**2,(new-y)**2; ds=np.bincount(n,b-b0,N); c=np.bincount(n,minlength=N); s=ds[W].sum(1)/np.maximum(c[W].sum(1),1); print(f'  {t:30s} n {len(y):7d} falling {y.mean():.3f} | Brier today {b0.mean():.4f} new {b.mean():.4f} [{np.quantile(s,.025):+.4f}, {np.quantile(s,.975):+.4f}]')
def rel(old,new,y):
    for nm,v in(('today',old),('new',new)): print('    '+nm+': '+' '.join(f'{int(a*100)}-{int(min(b,1)*100)}%:{100*y[q].mean():.0f}({q.sum()})' for a,b in((0,.05),(.05,.1),(.1,.2),(.2,.3),(.3,.5),(.5,.7),(.7,1.01)) if (q:=(v>=a)&(v<b)).sum()>50))

"""rest of today where it is snow: worker/timeline.js restOfToday and summarize, unchanged, reading today's hours and the corrected ones"""
import zlib; BC=np.array(json.load(open('days.json'))['block']); la=np.array([s['lat'] for s in S]); lo=np.array([s['lon'] for s in S]); m_=lambda x:np.log(np.tan(np.pi/4+np.radians(x)/2)); D=[.8391,.7997,.1919,.456,.4479,-2.5324,-.2992]; WH=.4526; ns=len(S); r=[]
for P in sorted(glob.glob(os.environ.get('WW_ACC','../acc')+f'/{part}/2???????????')):
    b=os.path.basename(P); gi=[i for i,d in enumerate(DT) if d[:8]==b[:8]]
    if not gi or not os.path.exists(P+'/soon.bin'): continue
    g=G[gi[0]]; t0=dt.datetime.strptime(b[:12],'%Y%m%d%H%M'); h0=t0.hour-g['R0']
    if h0<1: continue
    hh=g['pf'].copy()
    for h in g['bl']:
        E=h//6*6+6; hh[h]=sg(np.nan_to_num(g['B'][E]),BC) if E in g['B'] else np.nan
    pm,w=g['pm'],g['w']; cor=np.where(np.isfinite(hh),(1-w)*pm+w*hh,pm)
    M=json.load(open(P+'/meta.json')); B=M['bounds']; WW,H=1750,1143; raw=open(P+'/soon.bin','rb').read(); tx,ty=-(-WW//32),-(-H//32); off_=np.frombuffer(raw[:4*(tx*ty+1)],'<u4')
    x=np.floor((lo-B['west'])/(B['east']-B['west'])*WW).astype(int); y=np.floor((m_(B['north'])-m_(la))/(m_(B['north'])-m_(B['south']))*H).astype(int); ok=(x>=0)&(y>=0)&(x<WW)&(y<H); red=np.zeros((25,ns),np.uint8); hr=np.full((5,ns),255,np.uint8)
    for q in np.unique((y//32*tx+x//32)[ok]):
        a=np.frombuffer(zlib.decompress(raw[off_[q]:off_[q+1]]),np.uint8); k=np.flatnonzero(ok&(y//32*tx+x//32==q)); red[:,k]=a[:25*6*1024].reshape(25,6,32,32)[:,2,y[k]%32,x[k]%32]; hr[:,k]=a[-5*1024:].reshape(5,32,32)[:,y[k]%32,x[k]%32]
    mins=np.arange(25)*5; mn=t0.minute; wet=lambda a,e:(red[(mins>=a)&(mins<e)]>=11).any(0) if ((mins>=a)&(mins<e)).any() else np.zeros(ns,bool)
    now=red[0]>=11; w0=wet(0,60-mn); rest=wet(5,60-mn); w1=wet(60-mn,120-mn); c=np.where(hr<255,hr/100.,np.nan); I=lambda p:1/(1+np.exp(-p)); BN=[.4373]
    for o in np.unique(off):
        j=np.flatnonzero((off==o)&ok&(red[0]>0)); loc=(t0.hour+o)%24; end=h0+24-loc
        if not len(j) or end>144: continue
        a,e=[int(np.rint((v+g['R0'])/6)*6)-g['R0'] for v in(h0,end)]; n=e-a; six=[g['p6'].get(a+6*q+6) for q in range(max(n,0)//6)]
        if n in(6,12): per=(g['p6'] if n==6 else g['p12']).get(e)
        elif n in(18,24):
            x1=g['p12'].get(a+12); x2=(g['p6'] if n==18 else g['p12']).get(e)
            per=None if x1 is None or x2 is None or any(v is None for v in six) else I(.1123*lg(x1)+.0397*lg(x2)+.42*lg(np.max(six,0))+.315*lg(1-(1-x1)*(1-x2))-.2883)
        else: per=None
        if per is None: continue
        per=per[j]; res=[]
        for new in(0,1):
            Q=cor if new else pm; p0=I(-2.3121+.6533*lg(Q[h0][j])+2.7148*w0[j]); ch=[]
            for k in range(5):
                u=c[k][j]
                if new: u=I(lg(u)+.4373*(lg(cor[h0+1][j])-lg(pm[h0+1][j]))) if k==0 else (1-w[h0+1+k][j])*u+w[h0+1+k][j]*np.where(np.isfinite(hh[h0+1+k][j]),hh[h0+1+k][j],0)
                ch.append(np.where((k==0)&w1[j],WH,u))
            use=[k for k in range(5) if h0+1+k<end]; nh=end-h0; comb=1-np.prod([1-np.where(np.isfinite(ch[k]),ch[k],0) for k in use],0) if use else np.zeros(len(j)); sh=sum(np.isfinite(ch[k])*1. for k in use)/max(nh,1) if use else np.zeros(len(j))
            base=np.maximum(per,np.nanmax(Q[h0:end][:,j],0)); lb=lg(base); v=I(D[0]+D[1]*lb+D[2]*lg(comb)+D[3]*now[j]+D[4]*rest[j]+D[5]*sh+D[6]*sh*lb)
            hrs=[p0]+[np.nan_to_num(ch[k]) for k in use]+[Q[t][j] for t in range(h0+6,end)]; res.append(np.maximum(v,np.nanmax(hrs,0)))
        fl=g['fall'][h0+1:end][:,j] if mn>=50 else g['fall'][h0:end][:,j]; sw=np.nanmean(w[h0:end][:,j],0)
        k=((fl>=0).sum(0)>=max(len(fl)-1,1))&np.isfinite(res[0])&np.isfinite(res[1])&(sw>=.5); r.append(np.column_stack([np.full(k.sum(),gi[0]),res[0][k],res[1][k],(fl==1).any(0)[k],now[j][k],np.full(k.sum(),end-h0)]))
A=np.vstack(r); n=A[:,0].astype(int); print('REST OF TODAY, mostly snow, dates',len(np.unique(n)))
for t,k in(('all',n>=0),('snow on radar now',A[:,4]>0),('not now',A[:,4]==0),('6 h left or less',A[:,5]<=6)): cmp(t,n[k],A[k,1],A[k,2],A[k,3]); rel(A[k,1],A[k,2],A[k,3])
