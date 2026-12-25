"""The cover beyond the store (pipeline/cloudwide.py): the store's outer 300 km hidden and remade, the step at the edge, and against the satellite (docs/HANDOFF.md, 2026-12-25)"""
import sys,json,io,time,datetime as dt,numpy as np,cv2,concurrent.futures as cf,urllib.request as u; sys.path.insert(0,'/home/user/WeatherWatcher/pipeline'); import cloudwide as W; from PIL import Image
from scipy.ndimage import distance_transform_edt as edt
get=lambda k:u.urlopen(u.Request('https://data.weatherwatcher.net/'+k,headers={'User-Agent':'weatherwatcher'}),timeout=60).read()
root=json.loads(get('manifest/latest.json'))['parts']['store']['path'];M=json.loads(get(root+'/meta.json'))['map']
def rd(n): a=np.asarray(Image.open(io.BytesIO(get(M['cover']+n+'.webp'))).convert('RGBA'));return np.where(a[...,3]<128,255,(a[...,0].astype(int)+1)>>1).astype(np.uint8)
with cf.ThreadPoolExecutor(8) as ex:G=np.stack(list(ex.map(rd,M['names'])))
H=[dt.datetime.strptime(n,'%Y%m%d%H') for n in M['names']]; t=time.time(); e,size=W.make(G,H,M['grid'],'wide.webp'); print(e,round(size/1e3),'kB',round(time.time()-t),'s'); json.dump({'map':M,'wide':e},open('wide.json','w'))
F,lat,lon,r=W.model(H,dt.datetime.utcnow()); km=float((np.radians(78/W.W)*6378.137*np.cos(np.radians(lat))).mean()); R=[]
for k in range(0,len(H),5):          # the store's outer 300 km hidden: the model as it is, and moved to meet what is left
    n,s=W.store_mean(G[k],M['grid'],lat,lon); m=s>.95; d=edt(m)*km; keep=d>300; ring=m&~keep; j=W.join(F[k],n,keep.astype(np.float32),km); x=[np.abs(F[k]-n)[ring].mean(),np.abs(j-n)[ring].mean()]; near=ring&(d>200); x+=[np.abs(F[k]-n)[near].mean(),np.abs(j-n)[near].mean()]
    jj=W.join(F[k],n,s,km); a=m&(edt(m)<=1.5); b=~m&(edt(~m)<=1.5); f=lambda q:np.abs(cv2.blur(np.where(b,q,0).astype(np.float32),(5,5))/np.maximum(cv2.blur(b.astype(np.float32),(5,5)),1e-3)-n)[a].mean(); x+=[f(F[k]),f(jj)]; R.append(x)
R=np.mean(R,0); print('hidden ring of 300 km, error in points: model as it is %.1f, moved %.1f | its inner 100 km: %.1f, %.1f | step at the edge: %.1f, %.1f'%tuple(R))
sat=json.loads(get('manifest/latest.json'))['parts']['sat'];fr=sat['frames'][-1]; im=cv2.imdecode(np.frombuffer(get(sat['base']+fr['name']+'-n.webp'),np.uint8),0); op=cv2.resize(im[:im.shape[0]//2].astype(np.float32)/2.55,(F.shape[2],F.shape[1]),interpolation=cv2.INTER_AREA); T=dt.datetime.fromisoformat(fr['time'][:16]); k=min(range(len(H)),key=lambda i:abs(H[i]-T)); n,s=W.store_mean(G[k],M['grid'],lat,lon); q=lambda a:cv2.blur(a,(5,5))
j=W.join(F[k],n,s,km); 
for nm,v,z in (('NBM inside, against the satellite',n,s>.95),('GFS as it is, outside',F[k],s<.05),('GFS moved, outside',j,s<.05)): print(f'{nm:36} mean cover {v[z].mean():.0f}% (satellite {op[z].mean():.0f}%), error {np.abs(q(v)-q(op))[z].mean():.0f} points, correlation {np.corrcoef(q(v)[z],q(op)[z])[0,1]:.2f}')
cv2.imwrite('wide.png',np.vstack([np.hstack([np.where(s>.5,n,0),F[k]]),np.hstack([j,op])])*2.5)
