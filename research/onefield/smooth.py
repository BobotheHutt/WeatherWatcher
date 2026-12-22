# frame to frame change of the drawn color, 120 to 300 minutes every 5 (the site's frame step): now against the one field
import sys,os,glob,json,numpy as np; SC=__import__('os').environ['ONEFIELD']; sys.path.insert(0,SC+'/acc')
from fld import *; from grid import coefP,ramp,W,sm,RAMPS; from scipy.ndimage import maximum_filter
part,P,rn,end=sys.argv[1],sys.argv[2],sys.argv[3],int(sys.argv[4]); CV=json.load(open(SC+'/acc/coef_cv.json')); C=json.load(open(SC+'/acc/coef.json')); R=Run(f'{SC}/acc/{part}/{P}'); c=CV.get(P[:8],[C['c'],C['b']]) if part=='dev' else [C['c'],C['b']]
def one(T):
    I=R.inputs(T); X=slice(None,None,2); g=lambda x,rr:[(maximum_filter(x[X,X],r+1) if r else x[X,X]) for r in rr]; n,cv,_=R.now(T)
    ft=g(I['V'],(0,2,6,12))+g(I['F']/10,(0,2,6,12))+g(I['A'],(0,2,6,12))+[I['dR'][X,X]/10,g(I['dR']/10,(6,))[0]]; p=coefP(c,T,ft,I['N'][X,X],I['S'][X,X]); w=W(T,end); s=w*sm(.45,.55,I['V'][X,X])+(1-w)*ramp(p,*RAMPS[rn]); return n[X,X],s,(I['cov']&cv)[X,X]
f=[one(T) for T in range(120,301,5)]; ok=np.all([x[2] for x in f],0); r=[]
for j in (0,1): a=[x[j][ok] for x in f]; r.append([a[0].sum()]+[np.abs(a[i]-a[i-1]).sum()/max(.5*(a[i].sum()+a[i-1].sum()),1) for i in range(1,len(a))]+[x.sum() for x in a])
t=R.now(120)[0][::2,::2][ok]; np.save(f'{SC}/acc/sm_{part}_{P}.npy',np.array(r)); print(P,'largest change now %.2f one %.2f | mean now %.3f one %.3f | area 5h/2h now %.2f one %.2f'%(max(r[0][1:37]),max(r[1][1:37]),np.mean(r[0][1:37]),np.mean(r[1][1:37]),r[0][-1]/max(r[0][37],1),r[1][-1]/max(r[1][37],1)),flush=True)
