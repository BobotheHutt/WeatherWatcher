"""python research/onehour/batch.py OUT [WORKERS]   runs on development dates (the 8th and 22nd) and held-out dates (the 15th), May to December 2026, and for snow January to March 2026, spread over the hours of the day -> OUT/{dev,held}/<run>.npz"""
import sys, os, time, subprocess, threading, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, '..')); import t3
O = sys.argv[1]; n = int(sys.argv[2]) if len(sys.argv) > 2 else 3; X = {'dev': t3.DEV + [dt.date(2026, 12, 8), dt.date(2026, 12, 22)], 'held': t3.HELD + [dt.date(2026, 12, 15)]}; J = []
Y = {'dev': [dt.date(2026, 1, 8), dt.date(2026, 1, 22), dt.date(2026, 2, 8), dt.date(2026, 2, 22), dt.date(2026, 3, 8)], 'held': [dt.date(2026, 1, 15), dt.date(2026, 2, 15), dt.date(2026, 3, 15)]}
for k in range(3):
    for part in X:
        for i, d in enumerate(X[part] + Y[part]): J.append((part, t3.issues(d)[(i * 5 + k * 5) % 12]))
L = threading.Lock()
def work():
    while True:
        with L:
            r = next((j for j in J if os.path.exists(f'{t3.OUT}/wx_{j[1]:%Y%m%d}.csv.gz') and os.path.exists(f'{t3.OUT}/amt_{j[1]:%Y%m%d}.npz')), None)
            if r: J.remove(r)
            elif not J: return
        if not r: time.sleep(5); continue
        o = f'{O}/{r[0]}/{r[1]:%Y%m%d%H%M}.npz'; os.makedirs(os.path.dirname(o), exist_ok=True); t = time.time()
        if os.path.exists(o): continue
        p = subprocess.run([sys.executable, '-W', 'ignore', os.path.join(HERE, 'run.py'), f'{r[1]:%Y%m%d%H%M}', o], capture_output=True, text=True, timeout=900); print(r[0], r[1], 'ok' if os.path.exists(o) else 'FAIL ' + (p.stdout + p.stderr)[-400:].replace('\n', ' | '), f'{time.time() - t:.0f} s', flush=True)
T = [threading.Thread(target=work) for _ in range(n)]; [t.start() for t in T]; [t.join() for t in T]; print('BATCH DONE', flush=True)
