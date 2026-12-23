"""the 1 km reflectivity of the same run, from 60 minutes back to 105 ahead, 60 frames a second of half a minute each, as 4 x 3 overlapping areas -> d<col><row>.mp4. The drawn state and the type
come from the main video (they are 4.4 km data), so an area holds the reflectivity alone. python detail.py [fetch | areas as 12 ...]"""
import json,sys,io,os,time,subprocess,datetime as dt,concurrent.futures as cf,urllib.request,numpy as np,cv2,imageio_ffmpeg; from PIL import Image
D='https://data.weatherwatcher.net/'; m=json.load(open('run/meta.json')); f=m['fine']; t0=dt.datetime.fromisoformat(m['issued'][:19]); cv2.setNumThreads(1); WORLD=32768; gx=lambda l:(l+180)/360*WORLD; gy=lambda a:(1-np.log(np.tan(np.pi/4+np.radians(a)/2))/np.pi)/2*WORLD
X0,Y0,X1,Y1=gx(-130.),gy(55.),gx(-60.),gy(20.); BW,BH=2048,1664; CX=[int(round(X0+i*(X1-X0-BW)/3))//2*2 for i in range(4)]; CY=[int(round(Y0+j*(Y1-Y0-BH)/2))//2*2 for j in range(3)]; TX,TY=int(X0//512),int(Y0//512); NX,NY=int((X1-1e-6)//512)-TX+1,int((Y1-1e-6)//512)-TY+1
def fetch():
    fs=[s['file'] for s in f['scans']]+[f['forecast']['file']]
    def one(p):
        q='run/'+p; os.makedirs(os.path.dirname(q),exist_ok=True)
        if not os.path.exists(q): open(q,'wb').write(urllib.request.urlopen(urllib.request.Request(D+p,headers={'User-Agent':'curl/8'}),timeout=90).read())
        return os.path.getsize(q)
    with cf.ThreadPoolExecutor(6) as ex: s=list(ex.map(one,fs)); print(len(fs),'files %.0f MB'%(sum(s)/1e6))
def load():
    K=[]
    def put(b,tiles):
        M=np.zeros((NY*512,NX*512),np.uint8)
        for k,(o,n) in tiles.items(): x,y=map(int,k.split('/')); a=np.array(Image.open(io.BytesIO(b[o:o+n])))[...,0]; M[(y-TY)*512:(y-TY+1)*512,(x-TX)*512:(x-TX+1)*512]=a[16:-16,16:-16]
        return M
    fl=lambda b,ix:np.array(Image.open(io.BytesIO(b[ix['flow'][0]:sum(ix['flow'])]))).astype(np.float32)[...,:2]/2-64
    J=[]
    for s in f['scans']: b=open('run/'+s['file'],'rb').read(); ix=json.loads(b[8:8+int(b[:8])]); J.append(((dt.datetime.fromisoformat(s['time'][:19])-t0).total_seconds()/60,b,ix['tiles'],fl(b,ix)))
    b=open('run/'+f['forecast']['file'],'rb').read(); ix=json.loads(b[8:8+int(b[:8])]); F=fl(b,ix)
    for L in f['forecast']['leads_all']: J.append((float(L),b,ix['frames'][str(L)],F))
    with cf.ThreadPoolExecutor(4) as ex: Q=list(ex.map(lambda j:put(j[1],j[2]),J))
    return sorted([(j[0],q,j[3]) for j,q in zip(J,Q)],key=lambda k:k[0])
def area(K,c,r,out,ext=('mp4',),crf='25'):
    T=[k[0] for k in K]; x0,y0=CX[c]-TX*512,CY[r]-TY*512; P=48; H,W=NY*512,NX*512; a0,b0,a1,b1=max(0,y0-P),max(0,x0-P),min(H,y0+BH+P),min(W,x0+BW+P); G=[k[1][a0:a1,b0:b1] for k in K]; px,py=np.meshgrid(np.arange(BW,dtype=np.float32),np.arange(BH,dtype=np.float32)); FL={}
    def flow(i):
        k=id(K[i][2])
        if k not in FL: h,w=K[i][2].shape[:2]; sx,sy=w/(X1-X0),h/(Y1-Y0); FL[k]=cv2.remap(K[i][2],((px+CX[c]-X0)*sx-.5).astype(np.float32),((py+CY[r]-Y0)*sy-.5).astype(np.float32),cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
        return FL[k]
    for i in range(len(K)): flow(i)
    def fr(t):
        i=int(np.clip(np.searchsorted(T,t,side='right')-1,0,len(T)-2)); a=float(np.clip((t-T[i])/(T[i+1]-T[i]),0,1)); w=[(1-a)**3/6,(3*a**3-6*a*a+4)/6,(-3*a**3+3*a*a+3*a+1)/6,a**3/6]; v=flow(i+1); z=0
        for q,j in zip(w,(max(0,i-1),i,i+1,min(len(T)-1,i+2))): d=np.float32((T[j]-t)/10); z=z+np.float32(q)*cv2.remap(G[j],px+(x0-b0)+d*v[...,0],py+(y0-a0)+d*v[...,1],cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=0).astype(np.float32)
        return np.rint(16+219*np.clip(np.maximum(5+(z-1)*.5,9)/75,0,1)).astype(np.uint8).tobytes()
    ff=imageio_ffmpeg.get_ffmpeg_exe(); A=[ff,'-y','-loglevel','error','-f','rawvideo','-pix_fmt','yuv420p','-color_range','tv','-s',f'{BW}x{BH}','-r','60','-i','-']; tag=['-pix_fmt','yuv420p','-color_range','tv','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709']
    if 'mp4' in ext: A+=['-c:v','libx264','-preset','veryfast','-threads','2','-sc_threshold','0','-crf',crf,'-g','9999','-bf','2','-movflags','+faststart',*tag,out+'.mp4']
    if 'webm' in ext: A+=['-c:v','libvpx-vp9','-deadline','realtime','-cpu-used','8','-row-mt','1','-crf','36','-b:v','0','-g','9999',*tag,out+'.webm']
    p=subprocess.Popen(A,stdin=subprocess.PIPE); half=bytes([128])*(BW*BH//2); ts=np.arange(-60,105.01,.5)
    with cf.ThreadPoolExecutor(2) as ex:
        for i in range(0,len(ts),8):
            for y in ex.map(fr,ts[i:i+8]): p.stdin.write(y); p.stdin.write(half)
    p.stdin.close(); p.wait()
if __name__=='__main__':
    if 'fetch' in sys.argv: fetch(); sys.exit()
    t=time.time(); K=load(); print('loaded',len(K),'%.0f s'%(time.time()-t),flush=True); todo=[a for a in sys.argv[1:] if a.isdigit()] or [f'{c}{r}' for c in range(4) for r in range(3)]
    def go(a): s=time.time(); e=('mp4','webm') if 'webm' in sys.argv else ('mp4',); area(K,int(a[0]),int(a[1]),'d'+a,e); print(a,[f"{os.path.getsize('d'+a+'.'+x)/1e6:.1f} MB" for x in e],'%.0f s'%(time.time()-s),flush=True)
    with cf.ThreadPoolExecutor(2) as ex: list(ex.map(go,todo))
    json.dump({'first':-60,'last':105,'step':.5,'fps':60,'w':BW,'h':BH,'x':[c/WORLD for c in CX],'y':[c/WORLD for c in CY],'sw':BW/WORLD,'sh':BH/WORLD},open('detail.json','w')); print('DONE',flush=True)
