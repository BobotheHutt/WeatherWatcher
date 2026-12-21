"""The current hour at the place: its chance of 0.01 in or more when the radar part draws it wet (now or a later step of the hour) or dry,
(REDESIGN step 5b). Stored files only (t10.py run files, t9 fields, t3 hourly amounts, t10 NBM files). Rates and the fit on development dates;
Brier score on held-out dates against the NBM 1-hour chance of the hour (the run t10.py uses), 95% intervals by resampling dates."""
import glob, os, datetime as dt, numpy as np, t3, t9, t10
ids=[s['id'] for s in t3.stations()]; pos={s:i for i,s in enumerate(ids)}
rows={'dev':[],'held':[]}
for fn in sorted(glob.glob(f'{t3.DATA}/t10/run_*.npz')):
    at=os.path.basename(fn)[4:-4]; t0=dt.datetime.strptime(at[:12],'%Y%m%d%H%M'); part='dev' if t0.date() in t3.DEV else 'held'
    p=f'{t9.DATA}/t9/fields/{part}/{at}.npz'
    if not os.path.exists(p): continue
    r=np.load(fn); A=np.load(f'{t3.OUT}/amt_{t0:%Y%m%d}.npz'); ta=dt.datetime.fromisoformat(str(A['t0'])); amt=A['amt']
    h0=t0.replace(minute=0); j=round((h0+dt.timedelta(hours=1)-ta).total_seconds()/3600)
    if not (0<=j<amt.shape[0]): continue
    run=t10.run_at(t0); zz=np.load(f'{t10.OUT}/nbm_{run:%Y%m%d%H}.npz'); W={(int(a),int(b)):v for (a,b),v in zip(zz['win'],zz['v'])}
    a=int(round((h0-run).total_seconds()/3600))
    if (a,a+1) not in W: continue
    z=np.load(p); sel=np.array([pos[str(s)] for s in z['sid']]); y=amt[j][sel]; nb=W[(a,a+1)][sel]
    g=np.isfinite(y)&r['okst']&np.isfinite(nb)
    wet=(r['now']|r['rest'])
    rows[part].append(np.column_stack([np.full(g.sum(),t0.date().toordinal()),nb[g],wet[g],(y[g]>=0.01)]))
D=np.concatenate(rows['dev']); Hd=np.concatenate(rows['held'])
rw=D[D[:,2]==1,3].mean(); rd=D[D[:,2]==0,3].mean()
w=t3.fit(np.column_stack([t3.logit(D[:,1]),D[:,2]]),D[:,3])
y=Hd[:,3]; _,di=np.unique(Hd[:,0],return_inverse=True)
nbm=Hd[:,1]; rate=np.where(Hd[:,2]==1,rw,rd); fit=t3.predict(w,np.column_stack([t3.logit(Hd[:,1]),Hd[:,2]]))
print('dev rows',len(D),'held rows',len(Hd),'rate wet',round(rw,4),'dry',round(rd,4),'fit coef',np.round(w,4))
for n,p in (('nbm',nbm),('rate',rate),('fit',fit)): print(n,'brier',round(np.mean((p-y)**2),5))
print('rate-nbm',t3.boot(di,rate,nbm,y)); print('fit-nbm',t3.boot(di,fit,nbm,y)); print('fit-rate',t3.boot(di,fit,rate,y))
for lab,m in (('wet',Hd[:,2]==1),('dry',Hd[:,2]==0)):
    print(lab,'n',m.sum(),'base',round(y[m].mean(),4),'nbm',round(np.mean((nbm[m]-y[m])**2),5),'rate',round(np.mean((rate[m]-y[m])**2),5),'fit',round(np.mean((fit[m]-y[m])**2),5))
