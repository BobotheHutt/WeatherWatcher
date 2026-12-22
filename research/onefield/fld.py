# one stored run: the map as the page draws it now ("now") and the inputs of the one field, at any minute T (120 to 300)
import json,math,zlib,datetime as dt,numpy as np,cv2,os
from PIL import Image
cv2.setNumThreads(1)
LUT_A=lambda d:np.where(d<10,0,np.where(d<20,170,np.where(d<30,195,215)))/255.
def sm(a,b,x): t=np.clip((x-a)/(b-a),0,1); return t*t*(3-2*t)
my=lambda la:(1-math.log(math.tan(math.pi/4+la*math.pi/360))/math.pi)/2
class Run:
    def __init__(s,P):
        s.P=P+'/'; m=s.m=json.load(open(s.P+'meta.json')); L=s.L=m['long']; b=m['bounds']; s.t0=dt.datetime.fromisoformat(m['issued'].rstrip('Z'))
        s.D={f['minutes']:f['name'] for f in L['frames'] if f['minutes']>=95}; s.K=sorted(s.D)
        s.reg={k:s.rd('reg_'+s.D[k]).astype(np.float32) for k in s.K}; H,W=s.H,s.W=s.reg[120].shape
        s.pre={int(n[1:]):s.rd('pre_'+n,'RGB')for n in m['precip']['frames'] if n[0]=='m' or n in('f110','f115','f120')}; s.snw={k:v[...,1].astype(np.float32)/255 for k,v in s.pre.items()}; s.pre={k:v[...,0].astype(np.float32) for k,v in s.pre.items()}; s.PT=sorted(s.pre)
        s.sx=W/(32768*(b['east']-b['west'])/360); s.sy=H/(32768*(my(b['south'])-my(b['north'])))
        s.gx,s.gy=np.meshgrid(np.arange(W,dtype=np.float32),np.arange(H,dtype=np.float32)); s.FL={}; s.MF={}
        z=np.load(s.P+'extra.npz'); s.hm=[float(x) for x in z['mins']]; s.F=z['F'].astype(np.float32); s.A=z['A'].astype(np.float32); s.nbm=z['nbm']; s.ends=z['ends']; s.HC=None
        s._px={120:(s.gx.copy(),s.gy.copy())}
    def rd(s,n,md='L'): return np.asarray(Image.open(s.P+n+'.png').convert(md))
    def flow(s,n):
        if n not in s.FL:
            a=cv2.resize(s.rd('flow_'+n,'RGB')[...,:2].astype(np.float32),(s.W,s.H),interpolation=cv2.INTER_LINEAR); s.FL[n]=np.dstack([(a[...,0]-128)*.5*s.sx,(a[...,1]-128)*.5*s.sy]).astype(np.float32)
        return s.FL[n]
    def at(s,F,v,o): return cv2.remap(F,s.gx+np.float32(o)*v[...,0],s.gy+np.float32(o)*v[...,1],cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
    def now(s,T):                                      # how solid the page draws each cell (1 = full color), as field.py before()
        K=s.K; n=len(K); i=0
        while i<n-2 and T>K[i+1]: i+=1
        q=[K[max(0,min(n-1,j))] for j in(i-1,i,i+1,i+2)]; a=np.clip((T-q[1])/(q[2]-q[1]),0,1); w=[(1-a)**3/6,(3*a**3-6*a*a+4)/6,(-3*a**3+3*a*a+3*a+1)/6,a**3/6]; v=s.flow(s.D[q[2]] if s.D[q[2]][0]=='m' else 'fc')
        cov=0;num=0
        for k,x in zip(q,w):
            z=s.at(s.reg[k],v,(k-T)/10); c=z>.5; cov=cov+x*c; num=num+x*c*z
        d=num/np.maximum(cov,.001)-1; PT=s.PT; i=0
        while i<len(PT)-1 and T>PT[i+1]: i+=1
        A,B=PT[i],PT[min(i+1,len(PT)-1)]; u=0 if A==B else min(1,(T-A)/(B-A)); pa,pb=s.pre[A],s.pre[B]; ca,cb=pa>0,pb>0; cw=(1-u)*ca+u*cb
        val=((1-u)*ca*pa+u*cb*pb-cw)/(20*np.maximum(cw,.01)); oy=np.where(cw<.01,0,sm(.45,.55,val)); oz=np.where(cw<.01,0,sm(.3,.7,cw)); e=oy*oz; al=np.maximum(LUT_A(d),e*170/255)*(1-oz*(1-oy))
        return np.clip(al*sm(.3,.7,cov)/(170/255),0,1),cov>.5,d
    def trace(s,T):
        if T not in s._px:
            x,y=s.trace(T-5); v=s.flow('fc'); r=lambda c:cv2.remap(v[...,c],x,y,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE); s._px[T]=(x-.5*r(0),y-.5*r(1))
        return s._px[T]
    def mflow(s,i):
        if i not in s.MF:
            g=lambda z:cv2.resize(np.clip(np.maximum(z-1,0)*4,0,255).astype(np.uint8),(s.W//2,s.H//2),interpolation=cv2.INTER_AREA)
            f=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(g(s.F[i]),g(s.F[i+1]),None); s.MF[i]=cv2.resize(cv2.GaussianBlur(f,(0,0),5)*2,(s.W,s.H))*np.float32(10/(s.hm[i+1]-s.hm[i]))
        return s.MF[i]
    def pair(s,T): i=max(0,min(len(s.hm)-2,int(np.searchsorted(s.hm,T,side='right'))-1)); return i,(T-s.hm[i])/(s.hm[i+1]-s.hm[i])
    def mv(s,X,T):                                     # hourly model field at T: both hours moved along the model's own motion; (value, covered)
        i,a=s.pair(T); v=s.mflow(i); za,zb=s.at(X[i],v,(s.hm[i]-T)/10),s.at(X[i+1],v,(s.hm[i+1]-T)/10); return np.maximum((1-a)*za+a*zb-1,0),(za>.5)&(zb>.5)
    def nb(s,T):                                       # the NBM 1-hour chance (0 to 1) moved between the middles of the hours
        md=s.ends-30; k=max(0,min(len(md)-2,int(np.searchsorted(md,T,side='right'))-1)); a=np.clip((T-md[k])/60,0,1); v=s.mflow(s.pair(T)[0]); f=[np.where(s.nbm[j]==255,0,s.nbm[j]).astype(np.float32) for j in(k,k+1)]
        return ((1-a)*s.at(f[0],v,(md[k]-T)/10)+a*s.at(f[1],v,(md[k+1]-T)/10))/100
    def share(s,T):                                    # share of snow (type) between the site's own type frames
        P=s.PT; i=max(0,min(len(P)-2,int(np.searchsorted(P,T,side='right'))-1)); a=np.clip((T-P[i])/(P[i+1]-P[i]),0,1); return (1-a)*s.snw[P[i]]+a*s.snw[P[i+1]]
    def inputs(s,T):
        x,y=s.trace(T); g=lambda F:cv2.remap(F,x,y,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=0); r120=s.reg[120]; pr=s.pre[120]
        V=np.maximum(g(pr)-1,0)/20; dR=np.maximum(g(r120)-1,0); cR=(g(pr)>.5); f,cF=s.mv(s.F,T); a,_=s.mv(s.A,T)
        return dict(V=V,dR=dR,F=f,A=a/100,N=s.nb(T),S=s.share(T),cov=cR&cF&(T<=s.hm[-1]+2))
    def chance(s,T):                                   # the hour chances the site shows (soon.bin), for the hour that holds T
        if s.HC is None:
            raw=open(s.P+'soon.bin','rb').read(); Q=32; tx,ty=-(-s.W//Q),-(-s.H//Q); nt=tx*ty; off=np.frombuffer(raw[:4*(nt+1)],'<u4'); HC=np.full((5,ty*Q,tx*Q),255,np.uint8)
            for k in range(nt):
                a=np.frombuffer(zlib.decompress(raw[off[k]:off[k+1]]),np.uint8); j,i=divmod(k,tx); HC[:,j*Q:(j+1)*Q,i*Q:(i+1)*Q]=a[-5*Q*Q:].reshape(5,Q,Q)
            s.HC=HC[:,:s.H,:s.W]
        h1=60-s.t0.minute-s.t0.second/60; k=int((T-h1)//60); return s.HC[k] if 0<=k<5 else np.full((s.H,s.W),255,np.uint8)
