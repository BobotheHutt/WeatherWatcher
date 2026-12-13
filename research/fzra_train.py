"""Train the learned freezing rain and sleet call ("icing") of the live step (pipeline/present.py) on every date of the test, after the
held-out test (fzra_heldout.py, RESEARCH.md section 22) has passed. Same rows, inputs, settings and threshold (0.10) as that test. Adds it
to the model file of the precipitation estimate ($WW_DATA/present/model.pkl) as model['ice']: the classifier, its input names as the live
step names them, and the threshold. The model file is not committed (CLAUDE.md); it is uploaded to R2.
    python3 fzra_train.py

With "snow": the rain-or-snow model of RESEARCH.md section 23 (snow against every other type that falls, same rows and inputs, no radar,
so it runs at any lead), trained on every date after its held-out test passed, with the threshold chosen there on the development dates
out of fold; added as model['snow_h'] (pipeline/ptype.py uses both for the hours after the radar forecast).
    python3 fzra_train.py snow
"""
import os, pickle, datetime as dt
import numpy as np
import fzra_data as FD
import fzra_heldout as FH
import premise_report as PR

THRESHOLD = 0.10                                         # chosen on the development dates in fzra_heldout.py
LIVE = {'nb_ice': 'nb_i100', 'nb_snow': 'nb_s100', 'nb_rain': 'nb_r100'}     # the same shares as pipeline/present.neighbor_fields


SNOW_THRESHOLD = 0.475                                   # chosen on the development dates in fzra_leads.py (out of fold)


def main(kind='ice'):
    X, J = FH.table(); FH.derived(X); FH.neighbors(X)
    feats = ['h_' + k for k in FD.WANT] + ['warm_aloft', 'frz_depth', 'nb_ice', 'nb_snow', 'nb_rain', 'lon', 'lat']
    F = np.column_stack([X[k].astype(np.float32) for k in feats])
    rows = X['precip'].astype(bool) & np.isin(X['type'], ('rain', 'drizzle', 'snow', 'mixed', 'freezing', 'ice pellets'))
    y = np.isin(X['type'], FH.ICE) if kind == 'ice' else X['type'] == 'snow'
    clf = FH.model().fit(F[rows], y[rows])
    path = os.path.join(os.path.dirname(PR.D), 'present', 'model.pkl')
    M = pickle.load(open(path, 'rb'))
    key, label = ('ice', 'icing') if kind == 'ice' else ('snow_h', 'snow-hrrr')
    name = f'{label}-{dt.datetime.now(dt.timezone.utc):%Y%m%d}'
    M[key] = {'model': clf, 'features': [LIVE.get(f, f) for f in feats], 'threshold': THRESHOLD if kind == 'ice' else SNOW_THRESHOLD,
              'name': name, 'rows': int(rows.sum()), f'{kind}_rows': int((y & rows).sum()), 'trained_on': sorted(set(X['day'][rows].tolist()))}
    pickle.dump(M, open(path, 'wb'), protocol=5)
    print(f'{name}: {rows.sum()} rows, {(y & rows).sum()} {kind}; added to {path} ({os.path.getsize(path) / 1e6:.1f} MB)')
    print('features:', M[key]['features'])


if __name__ == '__main__':
    import sys
    main('snow' if sys.argv[1:2] == ['snow'] else 'ice')
