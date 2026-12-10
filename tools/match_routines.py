"""Pair up routines between two weeks, ignoring ROM addresses that moved between builds.

usage: match_routines.py ROM_A "CDL_A[,CDL_A2...]" ROM_B "CDL_B[,...]" [--report out.tsv]

A routine starts at every CDL sub-entry point (JSR/JSL target) and runs to the next one in the
same bank.  Each instruction is normalised: ROM addresses in operands (which shift whenever
the developers inserted code) become placeholders; RAM/register addresses and immediates are
kept.  Routines are then matched:
  exact  - identical normalised instruction stream (pure relocation)
  fuzzy  - best difflib match >= 0.85 among unmatched routines of similar size
  none   - no counterpart (week-specific code, or not yet covered by B's CDL)
"""
import sys, argparse, difflib, hashlib
from collections import defaultdict
sys.path.insert(0, __file__.rsplit('/', 1)[0])
import dis65816 as D

ROM_MODES = {'abs', 'absx', 'absy', 'absi', 'absxi', 'absil', 'long', 'longx', 'rel8', 'rel16'}


def routines(rom, cdl):
    ins = list(D.sweep(rom, cdl))
    out, cur, start = [], [], None
    for x in ins:
        pc, f = x[0], x[1]
        if (f & D.SUB) or start is None or (pc >> 15) != (start >> 15):
            if cur:
                out.append((start, cur))
            cur, start = [], pc
        cur.append(x)
    if cur:
        out.append((start, cur))
    return out


def norm(ins):
    toks = []
    for pc, f, op, m, mode, length, operand in ins:
        if mode in ('rel8', 'rel16'):
            toks.append(f'{m} rel')
        elif mode in ('long', 'longx'):
            toks.append(f'{m} ROM' if D.is_rom(operand) else f'{m} {operand:06X}')
        elif mode in ('abs', 'absx', 'absy', 'absi', 'absxi', 'absil') and operand >= 0x8000 and m in ('JSR', 'JMP', 'LDA', 'LDX', 'LDY', 'CMP', 'ADC', 'SBC', 'AND', 'ORA', 'EOR', 'BIT', 'CPX', 'CPY'):
            # absolute operand >= $8000 within a ROM bank: code/data in the same bank -> relocatable
            toks.append(f'{m} {mode} ROM')
        elif operand is None:
            toks.append(m)
        else:
            toks.append(f'{m} {mode} {operand:X}')
    return toks


def match(RA, RB):
    """RA, RB: lists of (start, instructions, normalised). Returns {k: (kind, c, ratio)}."""
    hb = defaultdict(list)
    for k, (s, i, n) in enumerate(RB):
        hb[hashlib.sha1('\n'.join(n).encode()).digest()].append(k)
    used_b, result = set(), {}
    for k, (s, i, n) in enumerate(RA):
        h = hashlib.sha1('\n'.join(n).encode()).digest()
        cand = [c for c in hb.get(h, []) if c not in used_b]
        if cand:
            # prefer same address, else nearest
            c = min(cand, key=lambda c: abs(RB[c][0] - s))
            used_b.add(c); result[k] = ('exact', c, 1.0)
    # fuzzy pass, bucketed by length
    rest_b = [c for c in range(len(RB)) if c not in used_b]
    for k, (s, i, n) in enumerate(RA):
        if k in result:
            continue
        best, bc = 0, None
        for c in rest_b:
            if c in used_b:
                continue
            nb = RB[c][2]
            if not (0.7 * len(n) <= len(nb) <= 1.4 * len(n) + 2):
                continue
            sm = difflib.SequenceMatcher(None, n, nb, autojunk=False)
            if sm.real_quick_ratio() < best or sm.quick_ratio() < best:
                continue
            r = sm.ratio()
            if r > best:
                best, bc = r, c
        if bc is not None and best >= 0.85:
            used_b.add(bc); result[k] = ('fuzzy', bc, best)
        else:
            result[k] = ('none', None, best)
    return result


def load_routines(rom_path, cdl_paths):
    rom, cdl = D.load(rom_path, cdl_paths)
    return rom, [(s, i, norm(i)) for s, i in routines(rom, cdl)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('rom_a'); ap.add_argument('cdl_a')
    ap.add_argument('rom_b'); ap.add_argument('cdl_b')
    ap.add_argument('--report')
    a = ap.parse_args()
    _, RA = load_routines(a.rom_a, a.cdl_a.split(','))
    _, RB = load_routines(a.rom_b, a.cdl_b.split(','))
    result = match(RA, RB)
    used_b = {c for kind, c, r in result.values() if c is not None}
    # summary
    by = defaultdict(lambda: [0, 0])
    for k, (kind, c, r) in result.items():
        by[kind][0] += 1; by[kind][1] += len(RA[k][1])
    moved = sum(1 for k, (kind, c, r) in result.items() if kind == 'exact' and RA[k][0] != RB[c][0])
    print(f'A routines {len(RA)} ({sum(len(i) for _, i, _ in RA)} ins), B routines {len(RB)}')
    for kind in ('exact', 'fuzzy', 'none'):
        print(f'  {kind:6s} {by[kind][0]:5d} routines  {by[kind][1]:6d} instructions')
    print(f'  (exact matches at a different address: {moved})')
    print(f'  B routines with no A counterpart: {len(RB) - len(used_b)}')
    if a.report:
        with open(a.report, 'w') as fo:
            fo.write('a_addr\tkind\tb_addr\tratio\tlen\n')
            for k, (kind, c, r) in sorted(result.items()):
                fo.write(f'{D.lorom_snes(RA[k][0]):06X}\t{kind}\t{D.lorom_snes(RB[c][0]) if c is not None else 0:06X}\t{r:.2f}\t{len(RA[k][1])}\n')


if __name__ == '__main__':
    main()
