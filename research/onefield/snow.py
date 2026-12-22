# how solid each version draws where a station reports precipitation, by kind, 160 to 300 minutes ahead (dates kept apart)
import sys,csv,io,gzip,glob,json,datetime as dt,numpy as np; SC=__import__('os').environ['ONEFIELD']; sys.path.insert(0,SC+'/acc'); sys.path.append('./research')
from grid import variants,coefP; from fit import SETS; import t3
part=sys.argv[1]; use=sys.argv[2:] or ['f15_50']; CV=json.load(open(SC+'/acc/coef_cv.json')); C=json.load(open(SC+'/acc/coef.json')); st=t3.stations(); lon=np.array([s['lon'] for s in st]); B={}; RP={}
def rep(d):
    if d not in RP:
        a={}
        for r in csv.DictReader(io.StringIO(gzip.decompress(open(f'{SC}/data/t3/wx_{d.replace("-","")}.csv.gz','rb').read()).decode())):
            s=r['station_id']; s=s[1:] if len(s)==4 and s[0]=='K' else s; a.setdefault(s,[]).append((dt.datetime.fromisoformat(r['observation_time'][:16]),r['wx_string']))
        RP[d]=a
    return RP[d]
for f in sorted(glob.glob(f'{SC}/acc/prep/{part}/2???????????.npz')):
    z=np.load(f); d=str(z['date']); c=CV.get(d.replace('-',''),[C['c'],C['b']]) if part=='dev' else [C['c'],C['b']]; t0=dt.datetime.strptime(f[-16:-4],'%Y%m%d%H%M'); R=rep(d)
    for i in range(3,9):
        r=z['st'][i]; T=r[0,0]; q=t0+dt.timedelta(minutes=float(T)); ix=np.flatnonzero((r[:,5]>0)&(r[:,1]==1)); r=r[ix]
        if not len(ix): continue
        P=coefP(c,T,[r[:,j-1] for j in SETS['all']],r[:,3],r[:,24]); v=variants(T,r[:,2],r[:,8],r[:,20]*10,r[:,12]*10,r[:,7],r[:,4],r[:,3],P,None,r[:,24])
        for k,j in enumerate(ix):
            x=min(R[st[j]['id']],key=lambda u:abs((u[0]-q).total_seconds()))[1]; w='SN' in x
            for key in (('light snow' if '-SN' in x else 'snow') if w else ('light rain' if '-RA' in x or 'DZ' in x else 'rain'),)+(('light snow, West',) if '-SN' in x and lon[j]<-104 else ()): B.setdefault(key,[]).append([int(d.replace('-','')),P[k],r[k,3],r[k,6]==1]+[v[n][k] for n in ['now','blend']+use])
print('kind: n, dates | mean chance, NBM chance, radar flag sees it | mean solidity | share seen at all (>=0.1):',['now','blend']+use)
for k,a in B.items(): a=np.array(a,float); print(f'{k:17s}',len(a),len(set(a[:,0])),'|',*a[:,1:4].mean(0).round(2),'|',*a[:,4:].mean(0).round(2),'|',*(a[:,4:]>=.1).mean(0).round(2))
