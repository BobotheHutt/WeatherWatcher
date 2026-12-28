"""The step with which every job takes our code, written into the workflows from this one place: change STEP here and run it (GitHub has no way to share a step without a download of its own first).

    python pipeline/workflow_steps.py            writes it into every workflow that has it, each with its own condition
    python pipeline/workflow_steps.py --check    fails when a workflow has another one (code.yml, on every push)"""
import glob, os, re, sys
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '.github', 'workflows')
STEP = """      - name: Our code, from our own storage            # written by pipeline/workflow_steps.py
        id: code
{when}        run: |
          if curl -sf -A weatherwatcher.net --connect-timeout 5 --max-time 30 --retry 2 -o "$RUNNER_TEMP/code.tgz" "https://data.weatherwatcher.net/code/$GITHUB_SHA.tgz" && tar xzf "$RUNNER_TEMP/code.tgz"; then echo "ok=1" >> "$GITHUB_OUTPUT"; fi
      - uses: actions/checkout@v5                      # not there (yet): from GitHub
        if: {also}steps.code.outputs.ok != '1'
        timeout-minutes: 3
"""
HAS = re.compile(r"      - name: Our code, from our own storage[^\n]*\n        id: code\n(?:        if: ([^\n]*)\n)?        run: \|\n(?:          [^\n]*\n)+      - uses: actions/checkout@v5[^\n]*\n        if: [^\n]*\n        timeout-minutes: \d+\n")


def written(s): return HAS.sub(lambda m: STEP.replace('{when}', f'        if: {m[1]}\n' if m[1] else '').replace('{also}', f'{m[1]} && ' if m[1] else ''), s)


if __name__ == '__main__':
    n, off = 0, []
    for f in sorted(glob.glob(os.path.join(ROOT, '*.yml'))):
        s = open(f).read(); t = written(s); n += len(HAS.findall(s))
        if s.count('id: code\n') != len(HAS.findall(s)): off.append(os.path.basename(f) + ' (a step that is not in the form)')
        elif s != t: off.append(os.path.basename(f)); '--check' in sys.argv or open(f, 'w').write(t)
    print(n, 'steps;', 'changed' if '--check' not in sys.argv else 'not as written here:', ', '.join(off) or 'none')
    if '--check' in sys.argv and off: sys.exit('run python pipeline/workflow_steps.py')
