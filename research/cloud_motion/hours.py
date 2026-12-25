"""The forecast hours of the clouds between two hours: a straight line, curves through the hours, a smoothing curve (docs/HANDOFF.md, 2026-12-25)"""
import json,urllib.request as u,numpy as np,cv2,concurrent.futures as cf,sys
get=lambda k:u.urlopen(u.Request('https://data.weatherwatcher.net/'+k,headers={'User-Agent':'weatherwatcher'}),timeout=60).read()
SM=json.loads(get('manifest/latest.json'))['parts']['store'];root=SM['path'];M=json.loads(get(root+'/meta.json'))['map']
def rd(n):
    a=cv2.imdecode(np.frombuffer(get(M['cover']+n+'.webp'),np.uint8),cv2.IMREAD_UNCHANGED);return np.where(a[...,3]<128,0,(a[...,0].astype(int)+1)>>1).astype(np.float32)
with cf.ThreadPoolExecutor(8) as ex:H=list(ex.map(rd,M['names'][2:50]))
h,w=H[0].shape;X,Y=np.meshgrid(np.arange(w,dtype=np.float32),np.arange(h,dtype=np.float32))
def mot(a,b,ds,sg):
    D=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    A,B=[cv2.resize(cv2.GaussianBlur(q,(0,0),ds*.7),(w//ds,h//ds),interpolation=cv2.INTER_AREA) for q in(a,b)];A,B=[(q*2.5).clip(0,255).astype(np.uint8) for q in(A,B)];v=(D.calc(A,B,None)-D.calc(B,A,None))/2;v=cv2.GaussianBlur(v,(0,0),sg);return cv2.resize(v,(w,h),interpolation=cv2.INTER_LINEAR)*ds
def mv(a,b,v,f): r=lambda q,k:cv2.remap(q,X+k*v[...,0],Y+k*v[...,1],cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE);return (1-f)*r(a,-f)+f*r(b,1-f)
det=lambda x:float(np.sqrt(((x-cv2.GaussianBlur(x,(0,0),8))**2).mean()))

H=[q[::2,::2] for q in H]; ok=np.mean([q>0 for q in H],0)>.2; print('average cover',round(float(np.mean([q[ok].mean() for q in H])),1),'% | change from hour to hour, points:',' '.join(f'{np.abs(b-a)[ok].mean():.1f}' for a,b in zip(H,H[1:])))
def lin(p,a,b,n,f): return (1-f)*a+f*b
def cat(p,a,b,n,f):                       # a cubic through the hours' own values, its slope at an hour from the hours beside it
    m0,m1=(b-p)/2,(n-a)/2;return np.clip((2*f**3-3*f*f+1)*a+(f**3-2*f*f+f)*m0+(-2*f**3+3*f*f)*b+(f**3-f*f)*m1,0,100)
def mono(p,a,b,n,f):                      # the same, never beyond the two hours' values
    d0,d1,d2=a-p,b-a,n-b;s=lambda x,y:np.where(x*y>0,2*x*y/np.where(x+y==0,1,x+y),0);m0,m1=s(d0,d1),s(d1,d2);return (2*f**3-3*f*f+1)*a+(f**3-2*f*f+f)*m0+(-2*f**3+3*f*f)*b+(f**3-f*f)*m1
def spl(p,a,b,n,f): return ((1-f)**3*p+(3*f**3-6*f*f+4)*a+(-3*f**3+3*f*f+3*f+1)*b+f**3*n)/6
for name,g in (('straight line (now)',lin),('curve through the hours',cat),('curve, never beyond them',mono),('smoothing curve',spl)):
    e=[np.abs(g(H[i-3],H[i-1],H[i+1],H[i+3],.5)-H[i])[ok].mean() for i in range(3,45)]; kink=[];off=[];sp=[]
    for i in range(3,43):
        q=lambda t:g(H[i-1+int(t)],H[i+int(t)],H[i+1+int(t)],H[i+2+int(t)],t-int(t)); d=1/60;before,after=(q(.99999)-q(1-d))/d,(q(1+d)-q(1.00001))/d; kink.append(np.abs(after-before)[ok].mean());off.append(np.abs(q(1.)-H[i+1])[ok].mean()); v=[np.abs(q(t+.05)-q(t))[ok].mean()/.05 for t in np.arange(0,1,.1)]; sp.append(max(v)/min(v))
    print(f'{name:26} hidden hour error {np.mean(e):.2f} points | sudden change on the hour {np.mean(kink):.2f} points an hour | off from the hour\'s own value {np.mean(off):.2f} | speed varies x{np.mean(sp):.2f}')
