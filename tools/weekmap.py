"""Map one week's logged code onto week 4 (the merge base), instruction by instruction.

usage: weekmap.py ROM_N "CDL_N[,...]" ROM_4 "CDL_4[,...]" --out build/weekmap_wN

Each logged week-N instruction ends up in one of these classes:
  same     - an equivalent instruction exists in week 4 (address map entry written)
  edited   - inside a routine that week 4 also has, but in a hunk that differs
  unlogged - a one-sided hunk whose code is present in the other ROM too, just not reached
             by that week's log (the missing side is decoded from ROM bytes and compared)
  bytes    - routine not logged in week 4, but its exact bytes exist in week 4's ROM
  aligned  - not matched as a routine, but aligned to week 4 by a whole-bank alignment
             (catches routines whose boundaries differ because a log missed an entry point)
  port     - no week-4 counterpart: week-N-only code the merged ROM must carry

Writes <out>.map.tsv  (wN_addr, w4_addr, class) for every logged week-N instruction
       <out>.hunks.txt (side-by-side listing of every edited hunk)
"""
import sys, argparse, difflib
from collections import Counter, defaultdict
sys.path.insert(0, __file__.rsplit('/', 1)[0])
import dis65816 as D
import match_routines as M


def text(x):
    pc, f, op, m, mode, length, operand = x
    return f'{D.lorom_snes(pc):06X}  {m} {"" if operand is None else f"{mode}:{operand:X}"}'


def same_at(rom, pos, x):
    """Does rom hold an instruction equivalent to x at pos (same opcode, same normalised operand)?"""
    pc, f, op, m, mode, length, operand = x
    if rom[pos] != op:
        return False
    if length > 1 and M.norm([x])[0] != M.norm([(pos, f) + tuple(D.decode(rom, pos, f))])[0]:
        return False
    return True


def one_sided(rn, ins, i1, i2, r4, ins4, j1, j2):
    """For a hunk present on one side only, check the other ROM at the gap.
    Returns [(wN_addr or None, w4_addr or None), ...] if the code is there, else None."""
    if i1 != i2 and j1 != j2:
        return None
    if i1 == i2:   # week 4 has extra instructions; look in week N after ins[i1-1]
        if i1 == 0:
            return None
        pos = ins[i1 - 1][0] + ins[i1 - 1][5]
        out = []
        for x in ins4[j1:j2]:
            if not same_at(rn, pos, x):
                return None
            out.append((None, x[0])); pos += x[5]
        return out
    if j1 == 0:
        return None
    pos = ins4[j1 - 1][0] + ins4[j1 - 1][5]
    out = []
    for x in ins[i1:i2]:
        if not same_at(r4, pos, x):
            return None
        out.append((x[0], pos)); pos += x[5]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('rom_n'); ap.add_argument('cdl_n')
    ap.add_argument('rom_4'); ap.add_argument('cdl_4')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    rn, RN = M.load_routines(a.rom_n, a.cdl_n.split(','))
    r4, R4 = M.load_routines(a.rom_4, a.cdl_4.split(','))
    res = M.match(RN, R4)
    rows, hunks = [], []
    cls = Counter(); port_bank = Counter(); edit_bank = Counter()
    for k, (s, ins, n) in enumerate(RN):
        kind, c, ratio = res[k]
        if kind in ('exact', 'fuzzy'):
            ins4, n4 = R4[c][1], R4[c][2]
            sm = difflib.SequenceMatcher(None, n, n4, autojunk=False)
            for tag, i1, i2, j1, j2 in sm.get_opcodes():
                if tag == 'equal':
                    for d in range(i2 - i1):
                        rows.append((ins[i1 + d][0], ins4[j1 + d][0], 'same')); cls['same'] += 1
                else:
                    fill = one_sided(rn, ins, i1, i2, r4, ins4, j1, j2)
                    if fill is not None:
                        for p, q in fill:
                            if p is not None:
                                rows.append((p, q, 'unlogged'))
                            cls['unlogged'] += 1
                        continue
                    for d in range(i1, i2):
                        rows.append((ins[d][0], None, 'edited')); cls['edited'] += 1
                        edit_bank[D.lorom_snes(s) >> 16] += 1
                    hunks.append((s, R4[c][0], ins[i1:i2], ins4[j1:j2]))
            continue
        end = ins[-1][0] + ins[-1][5]
        seg = rn[s:end]
        if r4[s:end] == seg:
            off = s
        else:
            off = r4.find(seg) if len(seg) >= 8 else -1
        if off >= 0:
            for x in ins:
                rows.append((x[0], off + (x[0] - s), 'bytes')); cls['bytes'] += 1
        else:
            for x in ins:
                rows.append((x[0], None, 'port')); cls['port'] += 1
            port_bank[D.lorom_snes(s) >> 16] += len(ins)
    # second pass: whole-bank alignment for instructions still classed 'port'
    c4 = D.load(a.rom_4, a.cdl_4.split(','))[1]
    cn = D.load(a.rom_n, a.cdl_n.split(','))[1]
    bank4, bankn = defaultdict(list), defaultdict(list)
    for x in D.sweep(r4, c4): bank4[x[0] >> 15].append(x)
    for x in D.sweep(rn, cn): bankn[x[0] >> 15].append(x)
    idx = {p: k for k, (p, q, c) in enumerate(rows)}
    for b, ins in bankn.items():
        if not any(rows[idx[x[0]]][2] == 'port' for x in ins if x[0] in idx):
            continue
        ins4 = bank4.get(b, [])
        sm = difflib.SequenceMatcher(None, M.norm(ins), M.norm(ins4), autojunk=False)
        for blk in sm.get_matching_blocks():
            if blk.size < 4:
                continue
            for d in range(blk.size):
                x = ins[blk.a + d]
                k = idx.get(x[0])
                if k is not None and rows[k][2] == 'port':
                    rows[k] = (x[0], ins4[blk.b + d][0], 'aligned')
                    cls['port'] -= 1; cls['aligned'] += 1
                    port_bank[D.lorom_snes(x[0]) >> 16] -= 1
    port_bank = Counter({b: v for b, v in port_bank.items() if v > 0})
    with open(a.out + '.map.tsv', 'w') as fo:
        fo.write('wN\tw4\tclass\n')
        for p, q, c in rows:
            fo.write(f'{D.lorom_snes(p):06X}\t{D.lorom_snes(q) if q is not None else 0:06X}\t{c}\n')
    with open(a.out + '.hunks.txt', 'w') as fo:
        for s, s4, A, B in hunks:
            fo.write(f'--- routine {D.lorom_snes(s):06X} (week 4: {D.lorom_snes(s4):06X})\n')
            for x in A: fo.write('  - ' + text(x) + '\n')
            for x in B: fo.write('  + ' + text(x) + '\n')
    tot = sum(cls.values())
    print(f'{len(RN)} routines, {tot} instructions; {len(hunks)} edited hunks')
    for c in ('same', 'unlogged', 'edited', 'bytes', 'aligned', 'port'):
        print(f'  {c:7s}{cls[c]:7d}  {100 * cls[c] / tot:5.1f}%')
    print('  port by bank:  ', ' '.join(f'{b:02X}:{v}' for b, v in sorted(port_bank.items(), key=lambda x: -x[1])))
    print('  edited by bank:', ' '.join(f'{b:02X}:{v}' for b, v in sorted(edit_bank.items(), key=lambda x: -x[1])))


if __name__ == '__main__':
    main()
