"""What a job does when something it does not own is late or does not answer (NOAA's files, the airports' reports, the archive in Iowa): nothing is written, so the last good data stay, a warning says why, the job ends well and the next run tries again. A job fails for our own faults alone (the owner, 2026-12-28: "a failure is a bad design on our part").
What stays old for too long is told by the alarm (worker/alarm.js), which looks at the data and not at the jobs.

    raise outside.Late('no model run')          where the code sees it itself
    outside.run(main)                           around a job: also what the network says (no answer, 404, 429, 5xx), however it is wrapped"""
import re, sys, urllib.error, http.client
SAYS = re.compile(r'HTTP Error (404|408|425|429|5\d\d)|timed out|urlopen error|Connection (reset|refused|aborted)|Remote end closed|IncompleteRead|Temporary failure in name resolution|no good copy of the airport reports')


class Late(RuntimeError): pass


def late(e):
    """is it something outside? the error itself, or the one it was raised from"""
    while e is not None:
        if isinstance(e, Late) or isinstance(e, urllib.error.HTTPError) and (e.code in (404, 408, 425, 429) or e.code >= 500): return True
        if isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException)) and not isinstance(e, urllib.error.HTTPError): return True
        if isinstance(e, (RuntimeError, OSError)) and SAYS.search(str(e)): return True
        e = e.__cause__                                       # not what was being handled when a fault of our own came up
    return False


def ours(e): return isinstance(e, (NameError, AttributeError, TypeError, ImportError, KeyError, IndexError, AssertionError))      # a fault of our own: a loop that waits for a late file does not swallow it


def run(main):
    try: return main()
    except Exception as e:
        if not late(e): raise
        print(f'::warning::nothing new in this run, the last stays: {type(e).__name__}: {str(e)[:300]}', flush=True); sys.exit(0)
