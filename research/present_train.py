"""Train the model of the live precipitation-now step (pipeline/present.py) on every date with data, after the held-out test
(present_heldout.py, RESEARCH.md section 20) has passed. Same inputs, settings and threshold choice as that test; the threshold is chosen
out of fold over two halves of the dates. Writes $WW_DATA/present/model.pkl: the classifier, the threshold, the input names, the stations
whose reports are inputs (id, lat, lon) and the beam-height grid. The model file is not committed (CLAUDE.md); it is uploaded to R2.
    WW_DATES=<file of all dates> python3 present_train.py [--hour-old]
"""
import os, sys, json, pickle, datetime as dt
import numpy as np
import premise_report as PR
import premise_p3 as P3
import present_heldout as PH


def main():
    X, feats, F = P3.dataset(True, False)
    keep = [i for i, f in enumerate(feats) if f != 'wbt']
    feats = [feats[i] for i in keep]; F = F[:, keep]
    F[:, feats.index('beam')] = PH.station_beam(X)
    if '--hour-old' in sys.argv:
        old = PH.hour_old(X)
        for k in PH.NB:
            F[:, feats.index(k)] = old[k]
    y = X['precip'].astype(bool); day = X['day']
    nrep = {}
    for s, p in zip(X['sid'], y):
        nrep[s] = nrep.get(s, 0) + int(p)
    use = np.array([nrep[s] > 0 for s in X['sid']])
    allr = np.ones(len(y), bool)
    _, th = PH.fit_predict(F, y, use, np.zeros(len(y), bool), day)
    clf = PH.model().fit(F[use], y[use])
    j = json.load(open(PR.D + '/stations.json'))['stations']
    out = os.path.join(os.path.dirname(PR.D), 'present')
    beam = np.load(os.path.join(out, 'static.npz'))['beam']
    name = f'present-{dt.datetime.now(dt.timezone.utc):%Y%m%d}' + ('-hourold' if '--hour-old' in sys.argv else '')
    pickle.dump({'model': clf, 'threshold': float(th), 'features': feats, 'name': name,
                 'stations': {s: {'lat': v['lat'], 'lon': v['lon']} for s, v in j.items()}, 'beam': beam.astype(np.float32),
                 'trained_on': sorted(set(day.tolist())), 'rows': int(use.sum())},
                open(os.path.join(out, 'model.pkl'), 'wb'), protocol=5)
    print(f'{name}: {use.sum()} rows, {len(set(day))} dates, threshold {th:.3f}; written {out}/model.pkl '
          f'({os.path.getsize(os.path.join(out, "model.pkl")) / 1e6:.1f} MB)')


if __name__ == '__main__':
    main()
