"""Early failure check for a running verifyN sweep: compares each finished pair of chunks
(original vs merged) in the results folder and exits 1 with a reason if the merged image is
clearly broken, so the run can be stopped before every chunk is done.

    python3 earlycheck.py RESULTS_DIR

A chunk is finished when its text file exists and its zt_ ROM copy has been removed.
Failing when:
  room chunk:  merged has no rows, or more than 10% of rows differ from the original
  exit chunk:  of the exits that don't hang in the original and have a merged result, at
               least 4, more than half differ (a few known exits differ normally). A merged
               exit chunk without results is not a failure: entrances that hang take longer
               in the merged image and can run a chunk out of time (week 3's $4D/$4F).
"""
import glob
import os
import sys


def rows(path):
    d = {}
    for line in open(path):
        p = line.split()
        if not p or line.startswith('#') or p[0] in ('R', 'no', 'usage:'):
            continue
        d[p[0]] = p[1:]
    return d


def done(j, kind, side, start):
    rom = glob.glob(f'{j}/zt_{kind}_{side[0]}_{start}.*')
    return os.path.exists(f'{j}/{kind}_{side}_{start}.txt') and not rom


def main():
    j = sys.argv[1]
    for path in sorted(glob.glob(f'{j}/*_orig_*.txt')):
        kind, _, start = os.path.basename(path)[:-4].split('_')
        if not (done(j, kind, 'orig', start) and done(j, kind, 'merged', start)):
            continue
        a, b = rows(path), rows(f'{j}/{kind}_merged_{start}.txt')
        what = f'{kind} chunk {start}'
        if kind == 'room':
            if a and not b:
                sys.exit(f'{what}: merged produced no results')
            diff = sum(a[k] != b.get(k) for k in a)
            if diff * 10 > len(a):
                sys.exit(f'{what}: {diff} of {len(a)} rooms differ')
        else:
            live = [k for k in a if a[k] and a[k][0] != 'FF' and k in b]
            diff = sum(a[k] != b[k] for k in live)
            if len(live) >= 4 and diff * 2 > len(live):
                sys.exit(f'{what}: {diff} of {len(live)} exits differ')


if __name__ == '__main__':
    main()
