"""python get.py: the newest radar run's frames from the public bucket -> run/ (for make.py)"""
import json,os,urllib.request,concurrent.futures as cf
D='https://data.weatherwatcher.net/'; g=lambda p: urllib.request.urlopen(urllib.request.Request(D+p,headers={'User-Agent':'curl/8'}),timeout=60).read()
M=json.loads(g('manifest/latest.json')); R=M['parts']['radar']; m=json.loads(g(R['meta'])); os.makedirs('run',exist_ok=True); m['_base']=R['base']; json.dump(m,open('run/meta.json','w')); L=m['long']; P=m['precip']; F=L['field']
J=[(R['base']+f"now/regional/{f['name']}.png") for f in m['frames']]+[P['base']+f'regional/{n}.png' for n in P['frames'] if n[0]!='m']+[e['base']+'regional/o0.png' for e in P.get('past',[])]+[L['base']+f"regional/{f['name']}.png" for f in L['frames'] if f['minutes']<=120]+[F['base']+f"regional/{f['name']}.png" for f in F['frames']]+[L['base']+f"flow/{n}.png" for n in {'fc',*[f['flow'] for f in F['frames'] if f.get('flow')]}]
def one(p):
    f='run/'+p; os.makedirs(os.path.dirname(f),exist_ok=True)
    try: open(f,'wb').write(g(p))
    except Exception as e: return p,repr(e)[:60]
with cf.ThreadPoolExecutor(12) as x: bad=[b for b in x.map(one,J) if b]
print(m['issued'],len(J),'files, missing',bad[:5],len(bad),'| past',len(P.get('past',[])),'| frames',[f['minutes'] for f in m['frames']][:4],'...',F['frames'][-1]['minutes'],F.get('snow'))
