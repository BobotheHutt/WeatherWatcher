#!/usr/bin/env python3
"""T1 (RESEARCH.md section 31): what the pipelines use on GitHub Actions in the 24 hours before a given time.

Reads the repository's runs and jobs through the GitHub API (`gh api`) and reports, per workflow: runs, how each was started (dispatch or
schedule), job minutes (start to end of each job), the queue wait before each job, and the longest jobs; and over all jobs the most that
ran at the same time. For the nowcast it also reads the logs of a sample of runs and collects the stage times the pipeline prints
('download_decode', 'long', 'fine', 'total') and the learned estimate's ('seconds_total').

Usage: python research/store_t1_actions.py [END_ISO] [SAMPLE_LOGS]   (default: now, 24 logs). Prints JSON.
"""
import sys, json, re, subprocess, datetime as dt, collections, statistics

REPO = 'BobotheHutt/weatherwatcher'
END = dt.datetime.fromisoformat(sys.argv[1].replace('Z', '+00:00')) if len(sys.argv) > 1 else dt.datetime.now(dt.timezone.utc)
START = END - dt.timedelta(hours=24)
NLOG = int(sys.argv[2]) if len(sys.argv) > 2 else 24
T = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00'))


def gh(path):
    return json.loads(subprocess.run(['gh', 'api', path], check=True, capture_output=True, text=True).stdout)


runs, page = [], 1
while True:
    q = f'repos/{REPO}/actions/runs?per_page=100&page={page}&created={START:%Y-%m-%dT%H:%M:%SZ}..{END:%Y-%m-%dT%H:%M:%SZ}'
    r = gh(q)['workflow_runs']
    runs += r
    if len(r) < 100:
        break
    page += 1
jobs = []
for r in runs:
    for j in gh(f'repos/{REPO}/actions/runs/{r["id"]}/jobs?per_page=100')['jobs']:
        if j.get('started_at') and j.get('completed_at') and j['conclusion'] != 'skipped':
            jobs.append({'wf': r['path'].split('/')[-1], 'event': r['event'], 'run': r['id'], 'name': j['name'], 'created': T(j['created_at']),
                         'start': T(j['started_at']), 'end': T(j['completed_at']), 'concl': j['conclusion']})

out = {'window': [START.isoformat(), END.isoformat()], 'runs': len(runs), 'jobs': len(jobs), 'workflows': {}}
by = collections.defaultdict(list)
for j in jobs:
    by[j['wf']].append(j)
for wf, js in sorted(by.items()):
    dur = [(j['end'] - j['start']).total_seconds() for j in js]
    wait = [(j['start'] - j['created']).total_seconds() for j in js]
    rr = [r for r in runs if r['path'].endswith(wf)]
    out['workflows'][wf] = {'runs': len(rr), 'events': dict(collections.Counter(r['event'] for r in rr)), 'jobs': len(js),
                            'minutes': round(sum(dur) / 60), 'job_s_median': round(statistics.median(dur)), 'job_s_max': round(max(dur)),
                            'queue_s_median': round(statistics.median(wait)), 'queue_s_max': round(max(wait)),
                            'failed': sum(j['concl'] != 'success' for j in js)}
bj = collections.defaultdict(list)
for j in jobs:
    bj[f"{j['wf']}:{j['name']}"].append((j['end'] - j['start']).total_seconds())
out['jobs_by_name'] = {k: {'n': len(v), 'median_s': round(statistics.median(v)), 'p90_s': round(sorted(v)[int(.9 * (len(v) - 1))]), 'max_s': round(max(v))}
                       for k, v in sorted(bj.items())}
out['minutes_total'] = sum(w['minutes'] for w in out['workflows'].values())
ev = sorted([(j['start'], 1) for j in jobs] + [(j['end'], -1) for j in jobs])
cur = peak = 0
for _, d in ev:
    cur += d; peak = max(peak, cur)
out['peak_concurrent_jobs'] = peak

# the nowcast's stage times, from a sample of logs spread over the window
nj = sorted([j for j in jobs if j['wf'] == 'nowcast.yml' and j['concl'] == 'success'], key=lambda j: j['start'])
sample = nj[::max(1, len(nj) // NLOG)][:NLOG]
st = collections.defaultdict(list)
for j in sample:
    jid = gh(f'repos/{REPO}/actions/runs/{j["run"]}/jobs')['jobs'][0]['id']
    log = subprocess.run(['gh', 'api', f'repos/{REPO}/actions/jobs/{jid}/logs'], capture_output=True, text=True).stdout
    m = re.search(r"frames \d+\s+(\{'download_decode'[^}]*\})", log)
    if m:
        for k, v in eval(m.group(1)).items():
            st[k].append(v)
    m = re.search(r"'seconds_total': ([\d.]+)", log)
    if m:
        st['present'].append(float(m.group(1)))
out['nowcast_stages_s'] = {k: {'n': len(v), 'median': round(statistics.median(v), 1), 'p90': round(sorted(v)[int(.9 * (len(v) - 1))], 1),
                               'max': round(max(v), 1)} for k, v in st.items()}
print(json.dumps(out, indent=1, default=str))
