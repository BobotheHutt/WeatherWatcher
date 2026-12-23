"""one radar run -> one data video. A frame is half a minute of weather, 60 a second (the live map's speed). Each frame holds four gray pictures: reflectivity and how solid it is drawn
(full size, one above the other), the share of snow and of ice (half size, at the right). Gray survives every browser's color conversion"""
import json,sys,time,subprocess,datetime as dt,concurrent.futures as cf,numpy as np,cv2,imageio_ffmpeg; from PIL import Image
m=json.load(open('run/meta.json')); P,L,F=m['precip'],m['long'],m['long']['field']; t0=dt.datetime.fromisoformat(m['issued'][:19]); b=m['bounds']; rd=lambda p:np.array(Image.open('run/'+p)).astype(np.float32); cv2.setNumThreads(1)
reg={f['minutes']:m['_base']+f"now/regional/{f['name']}.png" for f in m['frames']}; reg.update({f['minutes']:L['base']+f"regional/{f['name']}.png" for f in L['frames'] if 90<f['minutes']<=120})
our={0:P['base']+'regional/o0.png',**{int(n[1:]):P['base']+f'regional/{n}.png' for n in P['frames'] if n[0]=='f'}}
for e in P.get('past',[]):
    k=(dt.datetime.fromisoformat(e['time'].rstrip('Z')[:19])-t0).total_seconds()/60
    if -66<=k<0: our[round(k,2)]=e['base']+'regional/o0.png'
OT=sorted(our); O={k:rd(p) for k,p in our.items()}; K=[]
def ours(t):
    i=int(np.clip(np.searchsorted(OT,t,side='right')-1,0,len(OT)-2)); a=float(np.clip((t-OT[i])/(OT[i+1]-OT[i]),0,1)); return (1-a)*O[OT[i]]+a*O[OT[i+1]]
for t in sorted(reg):
    if t>120: continue
    a=rd(reg[t]); a=a if a.ndim==2 else a[...,0]; o=ours(t); K.append((t,np.dstack([np.maximum(a-1,0),np.clip((o[...,0]-1)/20,0,1),o[...,1]/255,o[...,2]/255]),None,'near'))
for f in F['frames']:
    a=rd(F['base']+f"regional/{f['name']}.png"); g=a[...,1]; s=a[...,2]/255; K.append((f['minutes'],np.dstack([np.maximum(a[...,0]-1,12)*s,s,np.where(g>=128,0,g/100)*s,np.where(g>=128,(g-128)/127,0)*s]),f.get('flow'),'far'))
T=[k[0] for k in K]; H,W=K[0][1].shape[:2]; H2=H//2*2; sx=W/(32768*(b['east']-b['west'])/360); FL={}
def flow(n):
    if n not in FL: FL[n]=cv2.resize((rd(L['base']+f'flow/{n}.png')[...,:2]-128)*.5*sx,(W,H),interpolation=cv2.INTER_LINEAR)
    return FL[n]
for n in {'fc',*[k[2] for k in K if k[2]]}: flow(n)
gx,gy=np.meshgrid(np.arange(W,dtype=np.float32),np.arange(H,dtype=np.float32)); ss=lambda x,a,c:(lambda q:q*q*(3-2*q))(np.clip((x-a)/(c-a),0,1))
prem=lambda k:k[1] if k[3]=='far' else (lambda A,e:np.dstack([np.maximum(A[...,0],12)*e,e,A[...,2]*e,A[...,3]*e]))(k[1],ss(k[1][...,1],.45,.55)); PM={i:prem(k) for i,k in enumerate(K)}
def frame(t):
    t=float(t)
    i=int(np.clip(np.searchsorted(T,t,side='right')-1,0,len(T)-2)); a=float(np.clip((t-T[i])/(T[i+1]-T[i]),0,1)); w=[(1-a)**3/6,(3*a**3-6*a*a+4)/6,(-3*a**3+3*a*a+3*a+1)/6,a**3/6]; ix=[max(0,i-1),i,i+1,min(len(T)-1,i+2)]
    # the motion passes smoothly from one stretch to the next, and the way the frames are joined from the radar's part to the later one between 100 and 114 minutes: a switch
    # in one frame showed as a small jump at 2 hours
    seg=lambda j:FL['fc'] if K[int(np.clip(j,1,len(K)-1))][3]=='near' else FL.get(K[int(np.clip(j,1,len(K)-1))][2],FL['fc']); fa,fb,fc=seg(i),seg(i+1),seg(i+2); fl=fb if fa is fb and fb is fc else np.float32(1-a)*(fa+fb)/2+np.float32(a)*(fb+fc)/2
    k=float(ss(np.float32(t),100,114)); parts=[join(t,ix,w,fl,near) for near in ((True,) if k<=0 else (False,) if k>=1 else (True,False))]; P4=parts[0] if len(parts)==1 else [np.float32(1-k)*x+np.float32(k)*y for x,y in zip(*parts)]
    return pack(*P4)
def join(t,ix,w,fl,near):
    z=0
    for q,j in zip(w,ix):
        d=np.float32((T[j]-t)/10); z=z+np.float32(q)*cv2.remap(K[j][1] if near else PM[j],gx+d*fl[...,0],gy+d*fl[...,1],cv2.INTER_CUBIC,borderMode=cv2.BORDER_CONSTANT,borderValue=0)
    if near: e=ss(z[...,1],.45,.55); dbz,sol,sn,ic=np.maximum(z[...,0],12),e,z[...,2],z[...,3]
    else: q=np.maximum(z[...,1],1e-3); dbz,sol,sn,ic=z[...,0]/q,z[...,1],z[...,2]/q,z[...,3]/q
    return dbz,sol,sn,ic
def pack(dbz,sol,sn,ic):
    # where nothing is drawn the intensity and type go on from the drawn edge (smooth), so compression has no hard step at it
    dr=(sol>.02).astype(np.float32); bl=cv2.blur(np.dstack([dbz*dr,sn*dr,ic*dr,dr]),(25,25)); n=np.maximum(bl[...,3],1e-3); u=dr[...,None]; f3=np.dstack([dbz,sn,ic])*u+(1-u)*np.where(bl[...,3:]>.004,bl[...,:3]/n[...,None],0)
    Y=np.zeros((2304,2640),np.float32); Y[:H2,:W]=f3[:H2,:,0]/75; Y[1152:1152+H2,:W]=sol[:H2]; h=lambda x:cv2.resize(x[:H2],(W//2,H2//2),interpolation=cv2.INTER_AREA); Y[:H2//2,1760:1760+W//2]=h(f3[...,1]); Y[576:576+H2//2,1760:1760+W//2]=h(f3[...,2])
    return np.rint(16+219*np.clip(Y,0,1)).astype(np.uint8).tobytes()
if __name__=='__main__':
    ts=list(np.arange(T[0]+.25,T[-1]+.01,.5)); n0=len(ts); ts+=[ts[-1]]*72; ff=imageio_ffmpeg.get_ffmpeg_exe(); c=time.time(); half=bytes([128])*(2640*2304//2)
    # one full picture at the start only: one every second made a small jump each second (3 to 6 times the change of the frames around it). Dragging the time bar then uses a
    # second, small video of a frame every 2 minutes, each a full picture
    tag=['-pix_fmt','yuv420p','-color_range','tv','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709']; pick=['-vf',"select='not(mod(n,4))',setpts=N/30/TB,scale=1320:1152:flags=area",'-r','30']
    h4=['-c:v','libx264','-preset','veryfast','-sc_threshold','0']; v9=['-c:v','libvpx-vp9','-deadline','realtime','-cpu-used','8','-row-mt','1','-tile-columns','2','-b:v','0']
    outs=[('radar.mp4',[*h4,'-crf','25','-g','9999','-bf','2','-movflags','+faststart']),('scrub.mp4',[*pick,*h4,'-crf','30','-g','1','-movflags','+faststart']),('radar.webm',[*v9,'-crf','36','-g','9999']),('scrub.webm',[*pick,*v9,'-crf','42','-g','1'])]
    A=[ff,'-y','-loglevel','error','-f','rawvideo','-pix_fmt','yuv420p','-color_range','tv','-s','2640x2304','-r','60','-i','-']
    for o,x in outs: A+=[*x,*tag,o]
    p=subprocess.Popen(A,stdin=subprocess.PIPE)
    with cf.ThreadPoolExecutor(3) as ex:
        for i in range(0,len(ts),12):
            for y in ex.map(frame,ts[i:i+12]): p.stdin.write(y); p.stdin.write(half)
    p.stdin.close(); p.wait(); json.dump({'issued':m['issued'],'first':ts[0],'last':T[-1],'step':.5,'fps':60,'scrub':{'step':2,'fps':30},'coords':[b['west'],b['north'],b['east'],b['south']],'w':W,'h':H2,'vw':2640,'vh':2304},open('radar.json','w')); import os; print(n0,'frames',T[0],'to',T[-1],'in %.0f s'%(time.time()-c),{o:round(os.path.getsize(o)/1e6,2) for o,_ in outs})
