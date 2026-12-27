# the live data, with this run's own files in front of it
import http.server,socketserver,urllib.request as u,os,json,sys
ROOTS=['/tmp/claude-0/s/086540929307/scratchpad/st/out/','/tmp/claude-0/s/086540929307/scratchpad/cl/','/tmp/claude-0/s/086540929307/scratchpad/sa/']; MF='/tmp/claude-0/s/086540929307/scratchpad/st/manifest.json'; C={}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(s,*a): pass
    def do_GET(s):
        p=s.path.split('?')[0].lstrip('/'); f=MF if p.startswith('manifest/latest') else next((r+p for r in ROOTS if os.path.exists(r+p)),None); g=s.headers.get('Range')
        try:
            if f: b=open(f,'rb').read(); st=200
            else:
                if p not in C: C[p]=u.urlopen(u.Request('https://data.weatherwatcher.net/'+p,headers={'User-Agent':'weather-research'}),timeout=60).read()
                b=C[p]; st=200
        except Exception as e: s.send_response(404); s.end_headers(); return
        if g: a,z=g[6:].split('-'); a=int(a); z=int(z) if z else len(b)-1; b=b[a:z+1]; st=206
        s.send_response(st); s.send_header('Content-Length',str(len(b))); s.send_header('Access-Control-Allow-Origin','*'); s.end_headers(); s.wfile.write(b)
class T(socketserver.ThreadingMixIn,http.server.HTTPServer): daemon_threads=True
T(('127.0.0.1',8799),H).serve_forever()
