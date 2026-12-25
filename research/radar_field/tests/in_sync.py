import json,zlib,glob,numpy as np,datetime as dt
def soon(d):
    if d=='winter': L=json.load(open('sy/winter/soon.json'));b=open('sy/winter/soon.bin','rb').read()
    else: L=json.load(open(f'sum/{d}/files/radar/soon/latest.json'));b=open(glob.glob(f'sum/{d}/files/radar/v3/*/soon.bin')[0],'rb').read()
    ts,tx,ty=L['tile'],L['tiles_x'],L['tiles_y'];off=np.frombuffer(b[:4*(tx*ty+1)],'<u4');G=np.zeros((25,6,ty*ts,tx*ts),np.uint8);H=np.full((5,ty*ts,tx*ts),255,np.uint8)
    for k in range(tx*ty): r=np.frombuffer(zlib.decompress(b[off[k]:off[k+1]]),np.uint8);s=(slice(k//tx*ts,(k//tx+1)*ts),slice(k%tx*ts,(k%tx+1)*ts));n=25*6*ts*ts;G[(slice(None),slice(None))+s]=r[:n].reshape(25,6,ts,ts);H[(slice(None),)+s]=r[n:n+5*ts*ts].reshape(5,ts,ts)
    return L,G[:,:,:1142,:1750],H[:,:1142,:1750]
rd=lambda d,p,t,w,h:np.fromfile(f'sy/{d}/{p}{t}.bin',np.uint8).reshape(h,w,4)[::-1].astype(np.float32)/255
lev=lambda z,s:np.where(s,1+(z>=20)+(z>=30.),1+(z>=30)+(z>=40.)).astype(int)
D=['202607082005','202608082005','202608222205','winter']
if __name__=='__main__':
    ix=((np.arange(1750)+.5)*1592/1750).astype(int);iy=((np.arange(1142)+.5)*1040/1142).astype(int)
    for d in D:
        L,G,H=soon(d);I=json.load(open(f'sy/{d}/data/index.json'));assert I['issued'][:16]==L['issue'][:16],(I['issued'],L['issue']);t0=dt.datetime.fromisoformat(L['issue'][:19]);h1=60-t0.minute-t0.second/60;at=np.load(f'sy/{d}/data/truth.npz')['at'];print('==',d,L['issue'])
        for t in(0,15,30,60,90,120):
            P=rd(d,'n',t,1592,1040)[np.ix_(iy,ix)];g=G[t//5];cov=(g[2]>0)&(g[2]!=255);cov[:20]=cov[-20:]=0;o=P[...,1];u=min(t/30,1);ev=.47+.46*u*u*(3-2*u);wet=g[2]>=11;near=g[3]>=11;m=o>=ev;e=(wet|m)&cov
            s=f'{t:4d} min: rain or dry the same at {((m==wet)&cov).sum()/cov.sum():.4f} of all spots, {((m==wet)&e).sum()/e.sum():.3f} of the rainy ones | map rain, words none within 10 km: {(m&~near&cov).sum()/max((m&cov).sum(),1):.4f} | words rain, map dry: {((o<.1)&wet&cov).sum()/max((wet&cov).sum(),1):.4f} | "possible" with none within 10 km {((o>=.1)&(o<ev)&~near&(g[3]<=5)&cov).sum()/max((~near&(g[3]<=5)&cov).sum(),1):.4f}'
            if t<=90:
                F=rd(d,'f',t,1000,800);y=((np.arange(1142)+.5)*4160/1142-at[1]).astype(int);x=((np.arange(1750)+.5)*6371/1750-at[0]).astype(int);yy=np.where((y>=0)&(y<800))[0];xx=np.where((x>=0)&(x<1000))[0];Q=F[np.ix_(y[yy],x[xx])];k=np.ix_(yy,xx);w=(Q[...,1]>=ev)&wet[k]&cov[k];z=Q[...,0]*75;pd=g[0][k].astype(float)-1;a,b=lev(z,Q[...,2]>.5),lev(pd,g[4][k]>=128);sn=(Q[...,2]>.5)==(g[4][k]>=128);hv=w&(b==3)
                s+=f' | strength word the same {(a==b)[w].mean():.3f}, two steps apart {(np.abs(a-b)==2)[w].mean():.4f}, heavy said and map heavy {(a==3)[hv].mean() if hv.any() else float("nan"):.2f} ({hv.sum()}), rain or snow the same {sn[w].mean():.3f}'
            print(s)
        for t in(150,180,210,240,270,300):
            k=int((t-h1)//60)
            if not 0<=k<5 or not L['hours'][k]['fit']: continue
            P=rd(d,'n',t,1592,1040)[np.ix_(iy,ix)];c=H[k];ok=c!=255;ok[:20]=ok[-20:]=0;o=P[...,1];dr=(o>=.5)&ok;li=(c>=60)&ok;print(f'{t:4d} min against the hour\'s chance: drawn clearly where it is under 10%: {(c[dr]<10).mean():.3f}, under 20%: {(c[dr]<20).mean():.3f}; nothing drawn where it is 60% or more: {(o[li]<.1).mean() if li.any() else float("nan"):.3f}')
