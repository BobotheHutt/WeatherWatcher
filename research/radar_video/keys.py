"""radar video 3: key pictures and motion. python keys.py -> n.h264/.vp9 (the country) and a<col><row>.* (12 areas at 1 km), one key every 3 minutes, each file its frames end to end with sizes in keys.json; motion.png,
the storms' motion every 12 minutes on a coarse grid. The page makes every picture in between on the graphics chip. A key is not one scan: it is the scans around its time, each moved along the storms'
motion to that time and blended (about 8 minutes of them), which takes out the shaking between scans"""
import json,sys,os,time,subprocess,concurrent.futures as cf,datetime as dt,numpy as np,cv2,imageio_ffmpeg; from PIL import Image; import detail as D
DT=3; m=D.m; P,L,F=m['precip'],m['long'],m['long']['field']; t0=D.t0; rd=lambda p:np.array(Image.open('run/'+p)).astype(np.float32); X0,Y0,X1,Y1=D.X0,D.Y0,D.X1,D.Y1; ox,oy=X0-D.TX*512,Y0-D.TY*512; W1,H1=int(X1-X0),int(Y1-Y0); W,H=1750,1143; sc=W/(X1-X0)
ss=lambda x,a,c:(lambda q:q*q*(3-2*q))(np.clip((x-a)/(c-a),0,1)); TT=list(range(-60,int(F['frames'][-1]['minutes'])+1,DT))
# --- motion: of the scans, the radar forecast and the later frames, in 1 km pixels a minute on a grid of 219 x 143, averaged over time and space
GW,GH=219,143; K=D.load(); ST=np.array([k[0] for k in K]); sm=lambda f:cv2.GaussianBlur(cv2.resize(f,(GW,GH),interpolation=cv2.INTER_AREA),(0,0),2.5); mo=[(k[0],sm(k[2])/10) for k in K]
for i,f in enumerate(F['frames']):
    if f.get('flow'): mo.append((f['minutes'],sm((rd(L['base']+f"flow/{f['flow']}.png")[...,:2]-128)*.5)/10))
MT=np.array([x[0] for x in mo]); dens=np.array([np.exp(-.5*((MT-t)/8)**2).sum() for t in MT])
def motion(t): w=np.exp(-.5*((MT-t)/12)**2)/dens; w/=w.sum(); return sum(np.float32(a)*x[1] for a,x in zip(w,mo) if a>1e-4)
MO={t:motion(t) for t in TT}
# --- our estimate (what is drawn, snow, ice) at 4.4 km: 5-minute frames to 2 hours, then the finished field
our={0:P['base']+'regional/o0.png',**{int(n[1:]):P['base']+f'regional/{n}.png' for n in P['frames'] if n[0]=='f'}}
for e in P.get('past',[]):
    k=(dt.datetime.fromisoformat(e['time'][:19])-t0).total_seconds()/60
    if -66<=k<0: our[round(k,2)]=e['base']+'regional/o0.png'
OT=np.array(sorted(our)); O=[]
for k in sorted(our): a=rd(our[k]); v=np.clip((a[...,0]-1)/20,0,1); O.append(np.dstack([v,a[...,1]/255*v,a[...,2]/255*v]))
FT=np.array([f['minutes'] for f in F['frames']]); FF=[]
for f in F['frames']: a=rd(F['base']+f"regional/{f['name']}.png"); g=a[...,1]; s=a[...,2]/255; FF.append(np.dstack([s,np.where(g>=128,0,g/100)*s,np.where(g>=128,(g-128)/127,0)*s,np.maximum(a[...,0]-1,12)*s]))
gx,gy=np.meshgrid(np.arange(W,dtype=np.float32),np.arange(H,dtype=np.float32))
def along(Ts,A,t,v,s,mx=9):       # the pictures around t moved to t along v (cells a minute) and blended
    q=np.exp(-.5*((Ts-t)/s)**2); q=np.where(q>q.max()*.02,q,0); q/=q.sum(); o=0
    for i in np.nonzero(q)[0]: d=np.float32(Ts[i]-t); o=o+np.float32(q[i])*cv2.remap(A[i],gx+d*v[...,0],gy+d*v[...,1],cv2.INTER_LINEAR)
    return o
def coarse(t):
    v=cv2.resize(MO[t],(W,H),interpolation=cv2.INTER_CUBIC)*np.float32(sc); k=float(ss(np.float32(t),105,135)); n=f=None
    if k<1: a=along(OT,O,min(t,120),v,4.); e=ss(a[...,0],.42,.58); q=np.maximum(a[...,0],.02); n=(e,a[...,1]/q,a[...,2]/q)
    if k>0: a=along(FT,FF,max(t,130),v,7. if t<190 else 9.); q=np.maximum(a[...,0],.01); f=(a[...,0],a[...,1]/q,a[...,2]/q,a[...,3]/q)
    if n is None: return f[0],f[1],f[2],f[3],1.
    if f is None: return n[0],n[1],n[2],None,0.
    so=(1-k)*n[0]+k*f[0]; q=np.maximum(so,.01); mix=lambda a,b:((1-k)*n[0]*a+k*f[0]*b)/q; return so,mix(n[1],f[1]),mix(n[2],f[2]),f[3],k
BIG=[k[1] for k in K]
def fine(t):                      # 1 km reflectivity over the whole country
    v=cv2.resize(MO[t],(W1//4,H1//4),interpolation=cv2.INTER_CUBIC); s=1.3 if abs(t)<1.5 else 2. if t<0 else 3.2; q=np.exp(-.5*((ST-t)/s)**2); q=np.where(q>q.max()*.03,q,0); q/=q.sum(); o=np.zeros((H1,W1),np.float32); B=512
    for y in range(0,H1,B):
        h=min(B,H1-y); yy,xx=np.mgrid[y:y+h,0:W1].astype(np.float32); vv=cv2.remap(v,xx/4-.375,yy/4-.375,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
        for i in np.nonzero(q)[0]:
            d=np.float32(ST[i]-t); lo=max(0,int(oy)+y-140); src=BIG[i][lo:int(oy)+y+h+140]; o[y:y+h]+=np.float32(q[i])*cv2.remap(src,xx+np.float32(ox)+d*vv[...,0],yy+np.float32(oy)-lo+d*vv[...,1],cv2.INTER_LINEAR)
    return np.maximum(5+(o-1)*.5,0)
ex=lambda a,dr,k=25:(lambda b:np.where(dr>0,a,np.where(b[...,1]>.004,b[...,0]/np.maximum(b[...,1],1e-3),0)))(cv2.blur(np.dstack([a*dr,dr]).astype(np.float32),(k,k)))
u8=lambda x:np.rint(16+219*np.clip(x,0,1)).astype(np.uint8)
def key(t):
    so,sn,ic,fd,k=coarse(t); dr=(so>.02).astype(np.float32); sn,ic=ex(sn,dr),ex(ic,dr); r=lambda x,w,h,i=cv2.INTER_AREA:cv2.resize(x.astype(np.float32),(w,h),interpolation=i)
    kf=float(ss(np.float32(t),85,118)); z=None
    if kf<1: z=np.maximum(fine(t),10)
    if kf>0: g=r(np.maximum(ex(fd,dr) if fd is not None else np.full((H,W),12,np.float32),10),W1,H1,cv2.INTER_CUBIC); z=g if z is None else np.float32(1-kf)*z+np.float32(kf)*g
    N=np.full((2304,2640),16,np.uint8); N[:1142,:1750]=u8(r(z,1750,1142)/75); N[1152:2294,:1750]=u8(so[:1142]); N[:571,1760:2635]=u8(r(sn,875,571)); N[576:1147,1760:2635]=u8(r(ic,875,571)); R={'n':N.tobytes()}
    for c in range(4):
        for q in range(3):
            x,y=int(D.CX[c]-X0),int(D.CY[q]-Y0); x,y=max(0,min(W1-2048,x)),max(0,min(H1-1664,y)); A=np.full((1664,3072),16,np.uint8); A[:,:2048]=u8(z[y:y+1664,x:x+2048]/75)
            def cut(a,w,h): s=2048/w; gxx,gyy=np.meshgrid(((np.arange(w)+.5)*s+x)*sc-.5,((np.arange(h)+.5)*s+y)*sc-.5); return cv2.remap(a.astype(np.float32),gxx.astype(np.float32),gyy.astype(np.float32),cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE)
            A[:832,2048:]=u8(cut(so,1024,832)); A[832:1248,2048:2560]=u8(cut(sn,512,416)); A[832:1248,2560:]=u8(cut(ic,512,416)); R[f'a{c}{q}']=A.tobytes()
    return R
def split264(b):
    i=[]; p=b.find(b'\x00\x00\x00\x01\x09')
    while p>=0: i.append(p); p=b.find(b'\x00\x00\x00\x01\x09',p+5)
    return [b[a:c] for a,c in zip(i,i[1:]+[len(b)])]
if __name__=='__main__':
    cv2.setNumThreads(1); c=time.time(); ff=imageio_ffmpeg.get_ffmpeg_exe(); G=12; names=['n']+[f'a{a}{b}' for a in range(4) for b in range(3)]; size={n:(2640,2304) if n=='n' else (3072,1664) for n in names}; tag=['-pix_fmt','yuv420p','-color_range','tv','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709']; vp='vp9' in sys.argv; PR={}
    for n in names:
        w,h=size[n]; A=[ff,'-y','-loglevel','error','-f','rawvideo','-pix_fmt','yuv420p','-color_range','tv','-s',f'{w}x{h}','-r','30','-i','-','-c:v','libx264','-preset','veryfast','-threads','1','-crf','21','-bf','0','-g',str(G),'-keyint_min',str(G),'-sc_threshold','0','-x264-params','aud=1:ipratio=1.05:repeat-headers=1',*tag,'-f','h264',n+'.264']
        if vp and n in('n','a21'): A+=['-c:v','libvpx-vp9','-deadline','realtime','-cpu-used','8','-threads','2','-crf','30','-b:v','0','-g',str(G),'-keyint_min',str(G),'-auto-alt-ref','0','-lag-in-frames','0',*tag,'-f','ivf',n+'.ivf']
        PR[n]=subprocess.Popen(A,stdin=subprocess.PIPE)
    half={n:bytes([128])*(size[n][0]*size[n][1]//2) for n in names}; wr=cf.ThreadPoolExecutor(4)
    with cf.ThreadPoolExecutor(3) as ex_:
        for i in range(0,len(TT),6):
            for R in ex_.map(key,TT[i:i+6]): list(wr.map(lambda n:(PR[n].stdin.write(R[n]),PR[n].stdin.write(half[n])),names))
    for p in PR.values(): p.stdin.close()
    for p in PR.values(): p.wait()
    J={'issued':m['issued'],'first':TT[0],'step':DT,'n':len(TT),'gop':G,'coords':[-130,55,-60,20],'files':{},'vp9':{},'areas':{'x':[max(0,min(W1-2048,int(x-X0)))/W1 for x in D.CX],'y':[max(0,min(H1-1664,int(y-Y0)))/H1 for y in D.CY],'w':2048/W1,'h':1664/H1}}
    for n in names:
        f=split264(open(n+'.264','rb').read()); assert len(f)==len(TT),(n,len(f)); J['files'][n]=[len(x) for x in f]
        if vp and n in('n','a21'):
            b=open(n+'.ivf','rb').read(); p=32; o=[]
            while p<len(b): z=int.from_bytes(b[p:p+4],'little'); o.append(b[p+12:p+12+z]); p+=12+z
            assert len(o)==len(TT); open(n+'.vp9','wb').write(b''.join(o)); J['vp9'][n]=[len(x) for x in o]
    # the motion every 12 minutes, 6 across: red and green = 128 + 40 x pixels of 1 km a minute
    ts=TT[::4]; R=(len(ts)+5)//6; A=np.full((R*GH,6*GW,3),128,np.uint8)
    for i,t in enumerate(ts): A[i//6*GH:i//6*GH+GH,i%6*GW:i%6*GW+GW,:2]=np.clip(np.rint(128+40*MO[t]),0,255)
    Image.fromarray(A).save('motion.png',optimize=True); J['motion']={'every':4,'cols':6,'n':len(ts),'gw':GW,'gh':GH,'scale':40,'px':[W1,H1]}; json.dump(J,open('keys.json','w'),separators=(',',':'))
    print(len(TT),'keys in %.0f s'%(time.time()-c),{n:round(os.path.getsize(n+'.264')/1e6,2) for n in names},'motion %.0f KB'%(os.path.getsize('motion.png')/1e3),flush=True)
