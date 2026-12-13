"""Rerun the live radar pipeline (pipeline/nowcast.py with --long, as in the nowcast workflow, without the 1 km files) at past times and
record it with pipeline/record.py, so the live product can be scored on the winter development dates before the live record is long enough
(RESEARCH.md section 17). Issue times 01:20, 07:20, 13:20 and 19:20 UTC of each date of premise_precip.DATES (at 20 past the hour the HRRR
run the blend picks live is the same one it picks here). Station list: config/stations.json as used live.
    python3 backfill_record.py [DATES]   ->  $WW_DATA/backfill/record/radar/YYYYmmdd/*.npz
"""
import os, sys, subprocess, shutil, tempfile, concurrent.futures as cf
import premise_precip as PP

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(os.path.dirname(PP.D), 'backfill')
OUT = os.environ.get('BF_OUT', OUT)                       # another output directory (a second backfill)
HOURS = [int(h) for h in os.environ.get('BF_HOURS', '1,7,13,19').split(',')]   # issue hours (UTC), each at 20 past


def one(at):
    tmp = tempfile.mkdtemp(dir=os.environ.get('TMPDIR', '/tmp'))
    try:
        r = subprocess.run([sys.executable, f'{ROOT}/pipeline/nowcast.py', f'{tmp}/out', '--at', at, '--long', f'{tmp}/detail'],
                           capture_output=True, text=True, cwd=ROOT, timeout=900)
        r2 = subprocess.run([sys.executable, f'{ROOT}/pipeline/record.py', 'radar', f'{tmp}/out', f'{tmp}/detail', f'{OUT}/stations.json', OUT],
                            capture_output=True, text=True, cwd=ROOT, timeout=300)
        return at, (r2.stdout.strip() or r.stdout.strip()[-200:] + r.stderr.strip()[-300:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    days = sys.argv[1:] or PP.DATES
    jobs = [f'{d}{h:02d}20' for d in days for h in HOURS]
    done = set()
    rd = os.path.join(OUT, 'record', 'radar')
    for d in os.listdir(rd) if os.path.isdir(rd) else []:
        for f in os.listdir(os.path.join(rd, d)):
            done.add(f[:10])                                    # YYYYmmddHH of the issue
    jobs = [j for j in jobs if j[:10] not in done]
    with cf.ThreadPoolExecutor(2) as ex:
        for at, msg in ex.map(one, jobs):
            print(at, msg.splitlines()[-1] if msg else '', flush=True)
