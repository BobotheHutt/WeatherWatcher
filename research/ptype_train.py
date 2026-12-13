"""Train the learned precipitation type (rain, snow, wintry mix) of the live step (pipeline/present.py) on every date with data, after the
held-out test (ptype_heldout.py, RESEARCH.md section 21) has passed. Same rows, inputs and settings as that test. Adds it to the model file of
the precipitation estimate ($WW_DATA/present/model.pkl, from present_train.py) as model['type']: the classifier, its input names and the
class names. The model file is not committed (CLAUDE.md); it is uploaded to R2.
    WW_DATES=<file of all dates> python3 ptype_train.py
"""
import os, json, pickle, datetime as dt
import numpy as np
import premise_report as PR
import premise_p3 as P3
import present_heldout as PH
import ptype_heldout as PT


def main():
    X, feats, F = P3.dataset(True, False)
    keep = [i for i, f in enumerate(feats) if f != 'wbt']; feats = [feats[i] for i in keep]; F = F[:, keep]
    F[:, feats.index('beam')] = PH.station_beam(X)
    old = PH.hour_old(X)
    for k in PH.NB:
        F[:, feats.index(k)] = old[k]
    nt = PT.nb_types(X, json.load(open(PR.D + '/stations.json'))['stations'])
    F = np.column_stack([F] + [nt[k] for k in ('nb_r100', 'nb_m100')]); feats += ['nb_r100', 'nb_m100']
    y = np.array([PT.TY.get(x, -1) for x in X['type']]); rows = X['precip'].astype(bool) & (y >= 0)
    clf = PT.model().fit(F[rows], y[rows])
    path = os.path.join(os.path.dirname(PR.D), 'present', 'model.pkl')
    M = pickle.load(open(path, 'rb'))
    name = f'ptype-{dt.datetime.now(dt.timezone.utc):%Y%m%d}'
    M['type'] = {'model': clf, 'features': feats, 'classes': list(PT.CL), 'name': name, 'rows': int(rows.sum()),
                 'trained_on': sorted(set(X['day'][rows].tolist()))}
    pickle.dump(M, open(path, 'wb'), protocol=5)
    print(f'{name}: {rows.sum()} rows ({", ".join(f"{c} {(y[rows] == i).sum()}" for i, c in enumerate(PT.CL))}); added to {path} '
          f'({os.path.getsize(path) / 1e6:.1f} MB)')


if __name__ == '__main__':
    main()
