"""The research training table for the weekly retraining of the precipitation-now model (pipeline/present_train.py), uploaded to R2 as
models/present/base.npz: the inputs of present_train.py --hour-old (no MRMS wet-bulb; beam height from the live grid; neighbor inputs
from the reports of the hour before) at every station-hour of the 47 dates, with the label. Derived from public data; not committed.
    WW_DATES=<file of all dates> python3 present_base.py
"""
import os
import numpy as np
import premise_report as PR
import premise_p3 as P3
import present_heldout as PH

X, feats, F = P3.dataset(True, False)
keep = [i for i, f in enumerate(feats) if f != 'wbt']
feats = [feats[i] for i in keep]; F = F[:, keep]
F[:, feats.index('beam')] = PH.station_beam(X)
old = PH.hour_old(X)
for k in PH.NB:
    F[:, feats.index(k)] = old[k]
out = os.path.join(os.path.dirname(PR.D), 'present', 'base.npz')
np.savez_compressed(out, X=F.astype(np.float16), y=X['precip'].astype(bool), day=X['day'].astype(np.int32), sid=X['sid'].astype('U5'),
                    features=np.array(feats))
print(out, F.shape, f'{os.path.getsize(out) / 1e6:.0f} MB')
