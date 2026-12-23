import sys,os; os.environ['SC']='1.5'; import app as A,json,glob,numpy as np; sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','..','pipeline')); import growth as GR,cv2,datetime as dt
al=sorted({os.path.basename(f)[:10] for f in glob.glob('c/*.npy')}); dv=[d for d in al if d[8:]!='15']; get=A.fits(dv); o={}
for L in (1,2): k1,k0,_=get(L); o[str(L)]={'all':[round(float(v),5) for v in k1],'mean':[round(float(v),5) for v in k0]}
json.dump({'name':'growth-20261223','note':'pipeline/growth.py; the 8th and 22nd of each month, January 2025 to December 2026, 6 issue times a day; checked once on the 15ths of 2025','lead':o},open(GR.COEF,'w'),indent=1); print(o)
# the same inputs give the same answer in the module and in the test
d,H='2026-06-08',17; M=np.load(f'm/{d}.npy')[:,1]; R=np.load(f'h/{d}_{H:02d}.npy')[:,1]; C=np.load(f'c/{d}_{H:02d}.npy')[:,1]; g=GR.Growth.__new__(GR.Growth); g.a=[M[H],M[H-1],M[H-2]]; g.h=[R[0],R[1],R[2]]; g.k=json.load(open(GR.COEF))['lead']
for L in (1,2): x,c=A.full_feats(M,R,C,H,L,0.); k1,k0,_=get(L); print('same as tested:',float(np.abs(g.add(C[L],L)-(x[:,A.COL]@k1-x[:,[0,8]]@k0).reshape(35,70)).max()))
a,h=GR.fetch(dt.datetime(2026,6,8,17)); print('downloads the same: radar',[float(np.abs(a[k]-M[H-k]).max()) for k in range(3)],'model',[float(np.abs(h[k]-R[k]).max()) for k in range(3)])
