"""Sort the edited hunks from weekmap.py into kinds, so each kind can be reviewed together.

usage: hunks.py [--show KIND] [--week N]

Reads build/weekmap_wN.hunks.txt and build/weekmap_wN.map.tsv (N = 1, 2, 3). Each hunk is one
local difference between week N's routine ("-" lines) and week 4's ("+" lines). Kinds:

  week number    the boot code's LDA #week ($80:8041)
  relocated      operands differ only by where week N's code or data sits: the week N address
                 maps to the week 4 one in the address map, or both point at per-week data
  scratch        only direct-page scratch operands ($00-$1F) differ
  constant       same instructions, different immediate values (map numbers, coordinates...)
  data address   same instructions, different long/absolute data addresses
  hook (week 4)  week 4 calls into the expansion banks ($A0-$BF or the $20-$3F mirror) where
                 week N runs inline code: a restoration patch added a hook in week 4
  hook (week N)  the reverse
  boundary       only a one-sided RTS/RTL/RTI/BRA/JMP: routine ends found differently
  added in week 4    code only week 4 has (new behaviour or a fix)
  removed in week 4  code only week N has
  rewritten      both sides differ in other ways (needs reading)
"""
import sys, re, argparse, collections
ROOT = __file__.rsplit('/', 2)[0]
LINE = re.compile(r'\s+([-+]) ([0-9A-F]{6})\s+(\w+)\s*(\S*)')
KINDS = ['week number', 'relocated', 'scratch', 'constant', 'data address', 'hook (week 4)',
         'hook (week N)', 'boundary', 'added in week 4', 'removed in week 4', 'rewritten']


def parse(week):
    hunks, cur = [], None
    for l in open(f'{ROOT}/build/weekmap_w{week}.hunks.txt'):
        if l.startswith('---'):
            m = re.match(r'--- routine ([0-9A-F]+) \(week 4: ([0-9A-F]+)\)', l)
            cur = {'r': int(m.group(1), 16), 'r4': int(m.group(2), 16), 'a': [], 'b': []}
            hunks.append(cur)
            continue
        m = LINE.match(l)
        if m:
            side, pc, mn, op = m.groups()
            mode, _, val = op.partition(':')
            ins = (int(pc, 16), mn, mode, int(val, 16) if val else None)
            (cur['a'] if side == '-' else cur['b']).append(ins)
    return hunks


def load_map(week):
    m = {}
    for l in open(f'{ROOT}/build/weekmap_w{week}.map.tsv'):
        p = l.split('\t')
        if p[0] != 'wN' and p[1] not in ('', '-'):
            try:
                m[int(p[0], 16)] = int(p[1], 16)
            except ValueError:
                pass
    return m


def is_hook(ins):
    pc, mn, mode, v = ins
    if mn not in ('JSL', 'JML') or v is None:
        return False
    b = v >> 16
    return 0xA0 <= b <= 0xBF or 0x20 <= b <= 0x3F


def kind(h, amap):
    A, B = h['a'], h['b']
    if any(x[0] == 0x808041 for x in A + B):
        return 'week number'
    if any(is_hook(x) for x in B) and not any(is_hook(x) for x in A):
        return 'hook (week 4)'
    if any(is_hook(x) for x in A) and not any(is_hook(x) for x in B):
        return 'hook (week N)'
    if (not A or not B) and all(x[1] in ('RTS', 'RTL', 'RTI', 'BRA', 'JMP', 'NOP') for x in A + B):
        return 'boundary'
    if len(A) == len(B) and all(x[1] == y[1] and x[2] == y[2] for x, y in zip(A, B)):
        pairs = [(x, y) for x, y in zip(A, B) if x[3] != y[3]]
        modes = {x[2] for x, _ in pairs}
        if all(x[2] in ('dp', 'dpx', 'dpy', 'dpi', 'dpil', 'dpily', 'dpiy') and x[3] < 0x20 and y[3] < 0x20
               for x, y in pairs):
            return 'scratch'
        if all(x[2].startswith('imm') for x, _ in pairs):
            return 'constant'
        if all(amap.get(x[3]) == y[3] or
               (x[2] in ('abs', 'absx', 'absy') and amap.get((x[0] & 0xFF0000) | x[3]) is not None and
                amap[(x[0] & 0xFF0000) | x[3]] & 0xFFFF == y[3]) for x, y in pairs):
            return 'relocated'
        if all(x[2] in ('long', 'longx', 'abs', 'absx', 'absy') for x, _ in pairs):
            return 'data address'
    if not A:
        return 'added in week 4'
    if not B:
        return 'removed in week 4'
    return 'rewritten'


def fmt(ins):
    pc, mn, mode, v = ins
    if v is None:
        return f'{pc:06X} {mn}'
    w = 6 if mode.startswith('long') else (2 if mode in ('imm8',) or mode.startswith('dp') else 4)
    return f'{pc:06X} {mn} {mode}:{v:0{w}X}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--show'); ap.add_argument('--week', type=int)
    a = ap.parse_args()
    table = {}
    for week in (1, 2, 3):
        amap = load_map(week)
        for h in parse(week):
            k = kind(h, amap)
            table.setdefault(k, []).append((week, h))
    print(f'{"kind":20s}{"wk1":>6s}{"wk2":>6s}{"wk3":>6s}   instructions (wk1/wk2/wk3, both sides)')
    for k in KINDS:
        c = collections.Counter(w for w, _ in table.get(k, []))
        n = collections.Counter()
        for w, h in table.get(k, []):
            n[w] += len(h['a']) + len(h['b'])
        print(f'{k:20s}' + ''.join(f'{c[w]:6d}' for w in (1, 2, 3)) + '   ' + '/'.join(str(n[w]) for w in (1, 2, 3)))
    if a.show:
        for w, h in table.get(a.show, []):
            if a.week and w != a.week:
                continue
            print(f'--- week {w} routine {h["r"]:06X} (week 4: {h["r4"]:06X})')
            for x in h['a']:
                print('   -', fmt(x))
            for x in h['b']:
                print('   +', fmt(x))


if __name__ == '__main__':
    main()
