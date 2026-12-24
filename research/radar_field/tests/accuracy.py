import json,math,numpy as np,datetime as dt,sys
sys.path.insert(0,'/home/user/WeatherWatcher/pipeline');import radarvideo as V;from sync import soon,rd;from score_precip import match
st=json.load(open('real/st.json'));X=np.array([(V.gx(s['lon'])-V.X0)/V.W1 for s in st]);Y=np.array([(V.gy(s['lat'])-V.Y0)/V.H1 for s in st]);ok=(X>.01)&(X<.99)&(Y>.01)&(Y<.99);dw=lambda s:(lambda t:t*t*(3-2*t))(np.clip((s-.012)/.938,0,1))
T=[0,15,30,45,60,90,120,150,180,210,240,270,300,330,360];R={t:np.zeros(9) for t in T};B={t:np.zeros((5,2)) for t in T}
for d,days in(('202607082005',('20260708','20260709')),('202608082005',('20260808','20260809')),('202608222205',('20260822','20260823'))):
    L,G,H=soon(d);t0=dt.datetime.fromisoformat(L['issue'][:19]).replace(tzinfo=dt.timezone.utc).timestamp();W=[dict(np.load(f'sy/wx/{q}.npz')) for q in days];obs={k:np.concatenate([w[k] for w in W]) for k in('st','t','precip')};M=match(obs,len(st),np.array([t0+60*t for t in T]).astype(np.int64));iy,ix=np.clip((Y*1142).astype(int),0,1141),np.clip((X*1750).astype(int),0,1749);cov=ok&(G[0,2][iy,ix]>0);gy,gx=np.clip((Y*1040).astype(int),0,1039),np.clip((X*1592).astype(int),0,1591);now=rd(d,'n',0,1592,1040)[gy,gx,1]
    for i,t in enumerate(T):
        s=rd(d,'n',t,1592,1040)[gy,gx,1];h=(M[i]>=0)&cov;y=np.zeros(len(st),bool);y[h]=obs['precip'][M[i][h]]==1;u=min(t/30,1);ev=.47+.46*u*u*(3-2*u);a=(s>=ev)[h];n=(now>=.47)[h];q=dw(s)[h];z=y[h];R[t]+=[(a&z).sum(),(a&~z).sum(),(~a&z).sum(),(n&z).sum(),(n&~z).sum(),(~n&z).sum(),q[z].sum(),q[~z].sum(),h.sum()]
        k=np.digitize(s[h],(.02,.25,.6,.93));
        for j in range(5): B[t][j]+=[(k==j).sum(),(z&(k==j)).sum()]
g=lambda ts:sum(R[t] for t in ts)
print('ahead | reports, raining | caught, false share, CSI, drawn/real when the map says rain | the last picture left still: CSI | faint color as a part: drawn/real');
for n,ts in(('now',[0]),('15-30',[15,30]),('45-60',[45,60]),('90-120',[90,120]),('2.5-4 h',[150,180,210,240]),('4.5-6 h',[270,300,330,360])):
    a,f,m,na,nf,nm,qh,qf,N=g(ts);b=sum(B[t] for t in ts);print(f'{n:8s}| {int(N)}, {int(a+m)} | {a/(a+m):.2f} {f/(a+f):.2f} {a/(a+f+m):.2f} {(a+f)/(a+m):.2f} | {na/(na+nf+nm):.2f} | {(qh+qf)/(a+m):.2f} | how often it rained: not drawn {100*b[0,1]/max(b[0,0],1):.1f}%, faint {100*b[1,1]/max(b[1,0],1):.0f}%, half {100*b[2,1]/max(b[2,0],1):.0f}%, strong {100*b[3,1]/max(b[3,0],1):.0f}%, full {100*b[4,1]/max(b[4,0],1):.0f}%')
