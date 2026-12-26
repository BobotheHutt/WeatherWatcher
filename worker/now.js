// Temperature, dew point and wind at a place at this moment (docs/RESEARCH.md section 52): the model there plus the model's errors at the
// nearest stations, spread by distance, elevation and the age of each report. pipeline/now.py writes the errors (P) every 5 minutes and has
// the same arithmetic (krige), which scores it.
const R = 6371, rad = (x) => x * Math.PI / 180;
export function km(a, b, c, d) { return R * Math.hypot(rad(a - c), rad(b - d) * Math.cos(rad((a + c) / 2))); }
const cov = (d, dz, dt, p) => (p.a * Math.exp(-d / p.La) + p.b * Math.exp(-d / p.Lb) + p.c * Math.exp(-d / p.Lc)) * Math.exp(-dz / p.Lz) * Math.exp(-dt / p.Lt);
// x of A x = b (A symmetric positive definite, changed in place)
function solve(A, b) {
  const n = b.length;
  for (let j = 0; j < n; j++) {
    for (let k = 0; k < j; k++) for (let i = j; i < n; i++) A[i][j] -= A[i][k] * A[j][k];
    const s = Math.sqrt(A[j][j]); for (let i = j; i < n; i++) A[i][j] /= s;
  }
  const y = b.slice();
  for (let i = 0; i < n; i++) { for (let k = 0; k < i; k++) y[i] -= A[i][k] * y[k]; y[i] /= A[i][i]; }
  for (let i = n - 1; i >= 0; i--) { for (let k = i + 1; k < n; k++) y[i] -= A[k][i] * y[k]; y[i] /= A[i][i]; }
  return y;
}
// the stations of P by distance from the place, those with a report not older than P.max_age at the time: [{i, d}]
export function nearby(P, lat, lon, now) {
  const m = now / 60e3, out = [];
  for (let i = 0; i < P.lat.length; i++) if (m - P.t[i] <= P.max_age && Math.abs(P.lat[i] - lat) < 12) out.push({ i, d: km(lat, lon, P.lat[i], P.lon[i]) });
  return out.sort((a, b) => a.d - b.d);
}
// what each station is worth at the place for one variable: {index: weight}, as errorAt's; for a value every hour, worked out once
export function weightsAt(P, near, elev, k, has) {
  const p = P.fits[k], s = near.filter((x) => has(x.i)).slice(0, P.near); if (!s.length) return [];
  const A = s.map((a) => s.map((b) => cov(km(P.lat[a.i], P.lon[a.i], P.lat[b.i], P.lon[b.i]), Math.abs(P.elev[a.i] - P.elev[b.i]), 0, p) + (a === b ? p.n : 0))), w = solve(A, s.map((a) => cov(a.d, Math.abs(P.elev[a.i] - elev), 0, p)));
  return s.map((a, i) => [a.i, w[i]]);
}
// the model's error at the place now for one variable, in its unit; null without stations
export function errorAt(P, near, elev, now, k) {
  const p = P.fits[k], s = near.filter((x) => P[k][x.i] != null).slice(0, P.near), m = now / 60e3; if (!s.length) return null;
  const A = s.map((a) => s.map((b) => cov(km(P.lat[a.i], P.lon[a.i], P.lat[b.i], P.lon[b.i]), Math.abs(P.elev[a.i] - P.elev[b.i]), Math.abs(P.t[a.i] - P.t[b.i]), p) + (a === b ? p.n : 0)));
  const c = s.map((a) => cov(a.d, Math.abs(P.elev[a.i] - elev), Math.abs(m - P.t[a.i]), p)), w = solve(A, c);
  return s.reduce((q, a, i) => q + w[i] * P[k][a.i] / 10, 0);
}
