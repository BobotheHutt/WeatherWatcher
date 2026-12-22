"""The chance that snow is falling (RESEARCH 53). The NBM's chance is the chance of 0.01 in or more measured in the hour, which light snow
often misses. Where the type is snow the page shows this chance instead:

    shown = (1 - w) x the NBM's chance + w x fall,      w the hour's snow share

so it changes gradually from rain to snow and rain keeps the NBM's. fall is a logistic fit on station reports, from the NBM's own fields
(pipeline/snowchance.json): "hour" for the hours with 1-hour windows, "block" for the hours of a 6-hour window (one value for its six hours).
Amounts keep the measured chance (RESEARCH 48).
"""
import os, json
import numpy as np

COEF = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'snowchance.json')))
LQ0, LS0 = 0.002, 2e-5              # the least amount (mm) and snowfall (m) in an hour told apart from none


def _lg(p):
    p = np.clip(p, 0.005, 0.995)
    return np.log(p / (1 - p))


def rh(t, td):                      # kelvin -> percent
    e = lambda x: np.exp(17.625 * (x - 273.15) / (x - 273.15 + 243.04))
    return np.clip(100 * e(td) / e(t), 1, 100)


def _air(qpf, snow, t, td, sky):
    r = (rh(t, td) - 80) / 10; c = (t - 268) / 5
    return [np.log(np.maximum(qpf, LQ0) / LQ0), np.log(np.maximum(snow, LS0) / LS0), r, (sky - 70) / 20, r * r, c, c * c]


def _sum(w, x):
    z = w[0] + sum(a * b for a, b in zip(w[1:], x))
    return np.rint(100 / (1 + np.exp(-z)))


def hour(pop, psn, qpf, snow, t, td, sky):
    """percent, for one hour: pop, psn the NBM's 1-hour chances of 0.01 in of precipitation and 0.1 in of snow (percent), qpf mm, snow m, t and td K, sky percent,
    the last three at the end of the hour"""
    return _sum(COEF['hour'], [_lg(pop / 100), _lg(psn / 100)] + _air(qpf, snow, t, td, sky))


def block(pop, qpf, snow, t, td, sky, lead):
    """percent, for each hour of a 6-hour window: its chance, amounts, the means of t, td and sky at its middle and end; lead: hours from the
    NBM run to its middle"""
    p = _lg(pop / 100); u = (np.clip(lead, 51, 141) - 96) / 48
    return _sum(COEF['block'], [p] + _air(qpf / 6, snow / 6, t, td, sky) + [u, u * p])


def shown(pop, fall, w):
    """the chance shown, whole percent: pop the measured one, fall (NaN: none), w the snow share (NaN: none)"""
    ok = np.isfinite(fall) & np.isfinite(w)
    return np.where(ok, np.floor((1 - np.where(ok, w, 0)) * pop + np.where(ok, w * fall, 0) + 0.5), pop)
