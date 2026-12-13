#!/usr/bin/env python3
"""Weekly retraining of the precipitation-now model (pipeline/present.py; docs/RESEARCH.md section 20), with a gate.

    python pipeline/present_train.py WORK_DIR OUT_DIR --stations config/stations.json [--md FILE]

WORK_DIR holds, as synced from the R2 bucket:
    models/present/base.npz    the research training table (research/present_base.py): inputs and labels at station-hours of 47 dates
    models/present/model.pkl   the live model
    record/present/YYYYmmdd/*.npz   the live step's inputs at the stations (config/stations.json order), runs of the last 20 minutes
                               of each hour (present.record_inputs)
    archive/wx/YYYYmmdd.npz    the station reports kept by the daily scoring (pipeline/wxobs.py; same station order)
Each recorded run is labeled with the station's report nearest the run's time, within 10 minutes. Stations that report no precipitation
anywhere in the data are left out (section 18). The newest 7 days with labels are held out. The candidate is trained on the base table and
the older live days (the 15th of each month left out, as everywhere in this project), with the threshold chosen out of fold over two halves
of the dates, and settings as the live model. It replaces the live model only if its CSI on the held-out days is higher, with a 95%
interval over days above zero. Nothing is done until 14 days of labeled live inputs exist.
Writes OUT_DIR/gate.json always, and OUT_DIR/model.pkl when the candidate passes.
"""
import os, sys, json, glob, pickle, argparse, datetime as dt
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

WIN = 600
HOLD_DAYS = 7
MIN_DAYS = 14


def model():
    return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=200, l2_regularization=1.0,
                                          random_state=0)


def live_rows(work, feats):
    """labeled live rows: X (n, features), y, day (int YYYYmmdd), sid"""
    Xs, ys, ds, ss = [], [], [], []
    for day_dir in sorted(glob.glob(os.path.join(work, 'record', 'present', '*'))):
        day = os.path.basename(day_dir)
        wx = {}
        for d in (day, (dt.datetime.strptime(day, '%Y%m%d') + dt.timedelta(days=1)).strftime('%Y%m%d')):
            f = os.path.join(work, 'archive', 'wx', d + '.npz')
            if os.path.exists(f):
                W = np.load(f)
                for k in ('st', 't', 'precip'):
                    wx.setdefault(k, []).append(W[k])
        if not wx:
            continue
        st = np.concatenate(wx['st']); t = np.concatenate(wx['t']).astype(np.int64); pr = np.concatenate(wx['precip'])
        order = np.lexsort((t, st)); st, t, pr = st[order], t[order], pr[order]
        for f in sorted(glob.glob(os.path.join(day_dir, '*.npz'))):
            R = np.load(f)
            names = list(R['features'])
            if any(k not in names for k in feats):
                continue
            t0 = int(dt.datetime.strptime(str(R['issued'])[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc).timestamp())
            n = len(R['ids'])
            lo = np.searchsorted(st, np.arange(n)); hi = np.searchsorted(st, np.arange(n), side='right')
            y = np.full(n, -1, np.int8)
            for i in np.flatnonzero(hi > lo):
                ts = t[lo[i]:hi[i]]; k = int(np.argmin(np.abs(ts - t0)))
                if abs(ts[k] - t0) <= WIN:
                    y[i] = pr[lo[i] + k]
            ok = y >= 0
            if not ok.any():
                continue
            Xs.append(R['X'][ok][:, [names.index(k) for k in feats]]); ys.append(y[ok] == 1)
            ds.append(np.full(ok.sum(), int(day), np.int32)); ss.append(R['ids'][ok])
    if not Xs:
        return None
    return np.concatenate(Xs).astype(np.float32), np.concatenate(ys), np.concatenate(ds), np.concatenate(ss)


def csi(y, d):
    return (y & d).sum() / max((y | d).sum(), 1)


def diff_boot(day, y, a, b, n=2000):
    days = np.unique(day); rng = np.random.default_rng(1)
    P = np.array([[(y & a)[day == x].sum(), (y | a)[day == x].sum(), (y & b)[day == x].sum(), (y | b)[day == x].sum()] for x in days], float)
    f = lambda Q: Q[:, 0].sum() / max(Q[:, 1].sum(), 1) - Q[:, 2].sum() / max(Q[:, 3].sum(), 1)
    s = [f(P[rng.integers(0, len(days), len(days))]) for _ in range(n)]
    return [round(float(f(P)), 4), round(float(np.percentile(s, 2.5)), 4), round(float(np.percentile(s, 97.5)), 4)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('work'); ap.add_argument('out'); ap.add_argument('--stations', required=True); ap.add_argument('--md')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    cur = pickle.load(open(os.path.join(a.work, 'models', 'present', 'model.pkl'), 'rb'))
    feats = cur['features']
    gate = {'date': f'{dt.datetime.now(dt.timezone.utc):%Y-%m-%d}', 'live_model': cur.get('name'), 'replaced': False}
    L = live_rows(a.work, feats)
    days = np.unique(L[2]) if L else np.array([], int)
    gate['live_days'] = int(len(days))
    if len(days) < MIN_DAYS:
        gate['note'] = f'{len(days)} days of labeled live inputs; nothing done until {MIN_DAYS}'
    else:
        X, y, day, sid = L
        B = np.load(os.path.join(a.work, 'models', 'present', 'base.npz'))
        bf = list(B['features'])
        BX = B['X'][:, [bf.index(k) for k in feats]].astype(np.float32); By = B['y']; Bd = B['day']; Bs = B['sid']
        reps = {}
        for s_, p in zip(np.concatenate([Bs, sid]), np.concatenate([By, y])):
            reps[s_] = reps.get(s_, 0) + int(p)
        hold_days = days[-HOLD_DAYS:]
        hold = np.isin(day, hold_days)
        ok_l = np.array([reps[s_] > 0 for s_ in sid]); ok_b = np.array([reps[s_] > 0 for s_ in Bs])
        tr_l = ~hold & ok_l & (day % 100 != 15); tr_b = ok_b & (Bd % 100 != 15)
        TX = np.concatenate([BX[tr_b], X[tr_l]]); Ty = np.concatenate([By[tr_b], y[tr_l]]); Td = np.concatenate([Bd[tr_b], day[tr_l]])
        ud = np.unique(Td); half = dict(zip(ud, np.arange(len(ud)) % 2)); hv = np.array([half[d] for d in Td])
        oof = np.zeros(len(Ty))
        for h in (0, 1):
            oof[hv == h] = model().fit(TX[hv != h], Ty[hv != h]).predict_proba(TX[hv == h])[:, 1]
        ths = np.linspace(0.1, 0.8, 29)
        th = float(ths[int(np.argmax([csi(Ty, oof >= t) for t in ths]))])
        cand = model().fit(TX, Ty)
        E = hold & ok_l
        dn = cand.predict_proba(X[E])[:, 1] >= th
        do = cur['model'].predict_proba(X[E])[:, 1] >= cur['threshold']
        fl = X[E][:, feats.index('flag')] > 0
        ye, de = y[E], day[E]
        v = diff_boot(de, ye, dn, do)
        gate.update(held_days=[int(d) for d in hold_days], held_rows=int(E.sum()), train_rows=int(len(Ty)), threshold=th,
                    csi_candidate=round(float(csi(ye, dn)), 4), csi_live=round(float(csi(ye, do)), 4), csi_flag=round(float(csi(ye, fl)), 4),
                    candidate_minus_live=v)
        if v[1] > 0:
            name = f'present-{dt.datetime.now(dt.timezone.utc):%Y%m%d}'
            new = dict(cur, model=cand, threshold=th, name=name, rows=int(len(Ty)), trained_on_live_days=[int(d) for d in days if d not in hold_days])
            pickle.dump(new, open(os.path.join(a.out, 'model.pkl'), 'wb'), protocol=5)
            gate.update(replaced=True, new_model=name)
    json.dump(gate, open(os.path.join(a.out, 'gate.json'), 'w'), indent=1)
    lines = ['### Precipitation now: weekly retraining', '']
    if 'note' in gate:
        lines.append(gate['note'])
    else:
        v = gate['candidate_minus_live']
        lines += [f"Held out: the newest {HOLD_DAYS} days ({gate['held_rows']} station reports). CSI: candidate {100 * gate['csi_candidate']:.1f}%, "
                  f"live model {100 * gate['csi_live']:.1f}%, MRMS flag {100 * gate['csi_flag']:.1f}%. Candidate minus live: {v[0]:+.4f} "
                  f"[{v[1]:+.4f}, {v[2]:+.4f}].", '', ('Replaced: ' + gate['new_model']) if gate['replaced'] else 'The live model stays.']
    print('\n'.join(lines))
    if a.md:
        open(a.md, 'a').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
