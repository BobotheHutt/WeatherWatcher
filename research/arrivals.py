"""Step between events.py and radar.py: turn the causal predictions in loo.csv into the observed arrival time at each target station
(the pressure-and-wind shock closest to the event time) and save arrivals.json for the radar lead-time check."""
import os, sys, json, importlib.util, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from load import S
spec = importlib.util.spec_from_file_location('arr', os.path.join(HERE, 'array.py')); A = importlib.util.module_from_spec(spec); spec.loader.exec_module(A)
meta, data = A.load_all()
R = pd.read_csv(os.path.join(S, 'loo.csv')); rows = []
for _, r in R.iterrows():
    st = r['station']; d = A.prep(data[st]); sh = A.detect_shocks(d); ev0 = pd.Timestamp(r['event_t'], tz='UTC')
    cand = [s for s in sh if abs((s['t'] - ev0).total_seconds()) <= 4 * 3600]
    s = min(cand, key=lambda s: abs((s['t'] - ev0).total_seconds())) if cand else None
    rows.append({'st': st, 't': str(s['t'])[:16] if s else None, 'lead': r['lead_min'], 'err': r['err_min']})
json.dump(rows, open(os.path.join(S, 'arrivals.json'), 'w')); print(rows)
