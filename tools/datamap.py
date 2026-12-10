"""Which data did each week read, and how does it compare with week 4?

usage: datamap.py [--runs] [--bank XX]

Reads the four ROMs and their code/data logs (cdl/weekN*.cdl). For every byte week N read as
data (logged as data, never as code), it checks week 4:
  same    week 4 has the same byte at the same address
  moved   week 4 has the same bytes elsewhere (matched in 16-byte windows)
  differs neither: per-week content the merged ROM must carry
Prints a per-bank table; --runs lists each contiguous differing run (gaps up to 16 bytes merged).
"""
import sys, glob, argparse
sys.path.insert(0, __file__.rsplit('/', 1)[0])
import dis65816 as D

ROOT = __file__.rsplit('/', 2)[0]
W = 16

# What each area holds, from jpdasm labels (banks $80-$9F follow the JP layout) and from tracing
# the code that reads the expansion banks. First match wins; (start, end) are CPU addresses.
CATEGORIES = [
    ('overworld screen pointers', 0x82ED00, 0x82F100),
    ('overworld Map32 tables', 0x838000, 0x84FFFF),
    ('overworld screen data', 0x8B8000, 0x8CBA00),
    ('title / file select screens', 0x8CBA00, 0x8CFFFF),
    ('overworld Map16 tiles', 0x8F8000, 0x8FFFFF),
    ('tile attributes (bank $87)', 0x878000, 0x87FFFF),
    ('dungeon sprites', 0x898000, 0x89FFFF),
    ('dungeon rooms (bank $8A)', 0x8A8000, 0x8AFFFF),
    ('dungeon rooms + pointers (bank $9F)', 0x9F8000, 0x9FFFFF),
    ('font', 0x8E8000, 0x8E8FFF),
    ('compressed graphics', 0x918000, 0x96FFFF),
    ('expansion: tile maps ($AA-$AF)', 0xAA8000, 0xAFFFFF),
    ('expansion: end-of-week screen ($B2-$B3)', 0xB28000, 0xB3FFFF),
    ('expansion: graphics uploads ($B8)', 0xB88000, 0xB8FFFF),
    ('dialogue text', 0xBC8000, 0xBDFFFF),
    ('intro / ending slideshow', 0xC00000, 0xFFFFFF),
]


def category(snes):
    for name, lo, hi in CATEGORIES:
        if lo <= snes <= hi:
            return name
    return f'other (bank ${snes >> 16:02X})'


def load(week):
    return D.load(f'{ROOT}/bszelda_ast{week}.smc', sorted(glob.glob(f'{ROOT}/cdl/week{week}*.cdl')))


def data_mask(cdl):
    return bytes(1 if (f & D.DATA) and not (f & D.CODE) else 0 for f in cdl)


def runs(mask, gap=16):
    out, start, last = [], None, None
    for i, v in enumerate(mask):
        if v:
            if start is None:
                start = i
            elif i - last > gap:
                out.append((start, last + 1)); start = i
            last = i
    if start is not None:
        out.append((start, last + 1))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runs', action='store_true')
    ap.add_argument('--bank')
    a = ap.parse_args()
    r4, c4 = load(4)
    index = {}
    for i in range(0, len(r4) - W):
        index.setdefault(r4[i:i + W], i)
    m4 = data_mask(c4)
    week_cats = {}
    print(f'week 4 reads {sum(m4):,} data bytes')
    for week in (1, 2, 3):
        rn, cn = load(week)
        m = data_mask(cn)
        cls = bytearray(len(rn))   # 0 none, 1 same, 2 moved, 3 differs
        for i in range(len(rn)):
            if m[i]:
                cls[i] = 1 if rn[i] == r4[i] else 3
        # moved: a differing byte inside a 16-byte window that exists somewhere in week 4
        i = 0
        while i < len(rn) - W:
            if cls[i] == 3 and rn[i:i + W] in index:
                for k in range(W):
                    if cls[i + k] == 3:
                        cls[i + k] = 2
                i += W
            else:
                i += 1
        banks = {}
        for i, c in enumerate(cls):
            if c:
                banks.setdefault(i >> 15, [0, 0, 0])[c - 1] += 1
        tot = [sum(v[k] for v in banks.values()) for k in range(3)]
        print(f'\n== week {week}: {sum(tot):,} data bytes read; same {tot[0]:,}, moved {tot[1]:,}, '
              f'differs {tot[2]:,}')
        print('bank   same   moved  differs')
        for b in sorted(banks):
            s, mv, d = banks[b]
            if a.bank and b != int(a.bank, 16) & 0x7F:
                continue
            if d or a.bank:
                print(f'${b | 0x80:02X} {s:7d} {mv:7d} {d:7d}')
        cats = {}
        for i, c in enumerate(cls):
            if c == 3:
                k = category(D.lorom_snes(i)); cats[k] = cats.get(k, 0) + 1
        week_cats[week] = cats
        if a.runs:
            diff = bytes(1 if c == 3 else 0 for c in cls)
            for s, e in runs(diff):
                if a.bank and s >> 15 != int(a.bank, 16) & 0x7F:
                    continue
                print(f'  {D.lorom_snes(s):06X}-{D.lorom_snes(e - 1):06X}  {e - s:6d}')
    print('\n== differing bytes by category (KB)')
    names = [n for n, _, _ in CATEGORIES] + sorted({k for c in week_cats.values() for k in c
                                                    if k.startswith('other')})
    print(f'{"":42s}{"wk1":>7s}{"wk2":>7s}{"wk3":>7s}')
    for n in names:
        v = [week_cats[w].get(n, 0) / 1024 for w in (1, 2, 3)]
        if sum(v) >= 0.5:
            print(f'{n:42s}' + ''.join(f'{x:7.1f}' for x in v))
    print(f'{"total":42s}' + ''.join(f'{sum(week_cats[w].values()) / 1024:7.1f}' for w in (1, 2, 3)))


if __name__ == '__main__':
    main()
