import sys,os,io,csv,datetime as d,numpy as np
from concurrent.futures import ThreadPoolExecutor as P
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','pipeline')); import corrlib as C
f=lambda x:float(x) if x not in('M','','T') else np.nan
days=[int(x) for x in sys.argv[1].split(',')]; os.makedirs('hf',exist_ok=True); import re; tg=re.compile(r' (M?\d\d)/(M?\d\d)? '); g=lambda x:np.nan if not x else (-1 if x[0]=='M' else 1)*float(x[-2:])*1.8+32
def go(T):
    o=T.strftime('hf/%Y%m%d%H.npz')
    if os.path.exists(o): return 0
    a,b=T-d.timedelta(minutes=95),T+d.timedelta(minutes=60)
    u=('https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?data=sknt&data=metar'
     f'&year1={a.year}&month1={a.month}&day1={a.day}&hour1={a.hour}&minute1={a.minute}&year2={b.year}&month2={b.month}&day2={b.day}&hour2={b.hour}&minute2={b.minute}'
     '&tz=Etc/UTC&format=onlycomma&latlon=no&elev=no&missing=M&trace=T&direct=no&report_type=1')
    try: t=C.http(u).decode()
    except Exception as e: print('FAILED',T,repr(e)[:100]); return 0
    R=[(r['station'],(d.datetime.strptime(r['valid'],'%Y-%m-%d %H:%M')-T).total_seconds()/60)+tuple(g(y) for y in (lambda k:(k.group(1),k.group(2)) if k else (None,None))(tg.search(r['metar'] or '')))+(f(r['sknt']),) for r in csv.DictReader(io.StringIO(t))]
    np.savez_compressed(o,id=np.array([r[0] for r in R]),x=np.array([r[1:] for r in R],np.float32)); return len(R)
L=[d.datetime(2025,m,dd,(k*5%6)+6*h) for k,(m,dd) in enumerate((m,dd) for m in range(1,13) for dd in days) for h in range(4)]
with P(3) as p: n=list(p.map(go,L))
print('files',sum(x>0 for x in n),'rows',n[:4])
