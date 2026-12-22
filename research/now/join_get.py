import sys,os,io,csv,datetime as d,numpy as np
from concurrent.futures import ThreadPoolExecutor as P
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','pipeline')); import corrlib as C
f=lambda x:float(x) if x not in('M','','T') else np.nan
L=[d.datetime(2026,12,10,3)+d.timedelta(hours=7*i) for i in range(40)]
def g(T):
    o=T.strftime('%Y%m%d%H')
    try:
        for t in(T,T-d.timedelta(hours=1)):
            p=t.strftime('a%Y%m%d%H.npz')
            if not os.path.exists(p): open(p,'wb').write(C.http(t.strftime('https://data.weatherwatcher.net/archive/%Y/%m/%d/%H.npz'),tries=2))
        if not os.path.exists('o'+o+'.npz'):
            a,b=T-d.timedelta(minutes=95),T+d.timedelta(minutes=375); u=('https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?data=tmpf&data=dwpf&data=sknt'
             f'&year1={a.year}&month1={a.month}&day1={a.day}&hour1={a.hour}&minute1={a.minute}&year2={b.year}&month2={b.month}&day2={b.day}&hour2={b.hour}&minute2={b.minute}'
             '&tz=Etc/UTC&format=onlycomma&latlon=no&elev=no&missing=M&trace=T&direct=no&report_type=3&report_type=4')
            R=[(r['station'],(d.datetime.strptime(r['valid'],'%Y-%m-%d %H:%M')-T).total_seconds()/60,f(r['tmpf']),f(r['dwpf']),f(r['sknt'])) for r in csv.DictReader(io.StringIO(C.http(u).decode()))]
            np.savez_compressed('o'+o+'.npz',id=np.array([r[0] for r in R]),x=np.array([r[1:] for r in R],np.float32))
        return 1
    except Exception as e: return str(e)[:90]
with P(4) as p: r=list(p.map(g,L))
print(sum(x==1 for x in r),[x for x in r if x!=1][:3])
