"""Extend a Mesen2 code/data log statically: follow branches and calls from logged code into
code the playthroughs never reached, tracking the M/X register-size flags.

usage: extend.py ROM CDL... [--stats]       (library: extend(rom, cdl) -> (cdl2, added_count))

Rules, chosen to avoid decoding data as code:
- Successors: both sides of conditional branches, BRA/BRL/JMP/JML/JSR/JSL targets with a fixed
  address. Indirect jumps are not followed.
- After JSR/JSL the path continues only if some logged call to the same target returns
  (its fall-through is logged). This skips ALttP's inline jump tables, which follow a call to a
  dispatcher that never returns to the call site.
- A path is discarded if it runs into bytes logged as data, hits BRK/COP/STP/WDM, or leaves ROM.
- PLP, XCE, RTI and RTS/RTL end a path (flags after them are unknown or the path is done).
"""
import sys
sys.path.insert(0, __file__.rsplit('/', 1)[0])
import dis65816 as D

CODE, DATA, SUB, MF, XF = D.CODE, 0x02, D.SUB, D.MF, D.XF
BRANCH = {'BPL', 'BMI', 'BVC', 'BVS', 'BCC', 'BCS', 'BNE', 'BEQ'}
END = {'RTS', 'RTL', 'RTI', 'JMP', 'JML', 'BRA', 'BRL', 'STP'}
BAD = {0x00, 0x02, 0xDB, 0x42}


def targets(pc, m, mode, length, operand):
    """Fixed-address successors of one instruction (file offsets), excluding fall-through."""
    bank = pc >> 15
    if mode == 'rel8':
        a = (pc & 0x7FFF) + length + (operand - 256 if operand & 0x80 else operand)
        return [bank * 0x8000 + a] if 0 <= a < 0x8000 else []
    if mode == 'rel16':
        a = (pc & 0x7FFF) + length + (operand - 65536 if operand & 0x8000 else operand)
        return [bank * 0x8000 + a] if 0 <= a < 0x8000 else []
    if m in ('JSR', 'JMP') and mode == 'abs' and operand >= 0x8000:
        return [bank * 0x8000 + (operand & 0x7FFF)]
    if m in ('JSL', 'JML') and mode == 'long' and D.is_rom(operand):
        return [D.lorom_pc(operand)]
    return []


def returning_targets(rom, cdl):
    """Call targets for which at least one logged call site has a logged fall-through."""
    ok = set()
    for pc, f, op, m, mode, length, operand in D.sweep(rom, cdl):
        if m in ('JSR', 'JSL'):
            t = targets(pc, m, mode, length, operand)
            if t and pc + length < len(cdl) and cdl[pc + length] & CODE:
                ok.add(t[0])
    return ok


def extend(rom, cdl, seeds=()):
    """seeds: extra (file_offset, MX flags) entry points known from outside the logs."""
    cdl = bytearray(cdl)
    ret_ok = returning_targets(rom, cdl)
    work = [(pc, fl, True) for pc, fl in seeds]
    for pc, f, op, m, mode, length, operand in D.sweep(rom, cdl):
        fl = f & (MF | XF)
        for t in targets(pc, m, mode, length, operand):
            work.append((t, fl, m in ('JSR', 'JSL')))
        if m in BRANCH:
            work.append((pc + length, fl, False))
    added = 0
    while work:
        start, fl, is_call = work.pop()
        if not 0 <= start < len(rom) or cdl[start] & (CODE | DATA):
            continue
        path, pc, ok, more = [], start, True, []
        while True:
            if pc >= len(rom) or rom[pc] in BAD:
                ok = False; break
            op, m, mode, length, operand = D.decode(rom, pc, fl)
            span = range(pc, pc + length)
            if any(k >= len(rom) or cdl[k] & DATA for k in span):
                ok = False; break
            if cdl[pc] & CODE:
                break          # joined already-known code
            path.append((pc, fl, length))
            for t in targets(pc, m, mode, length, operand):
                more.append((t, fl, m in ('JSR', 'JSL')))
            if m == 'REP':
                fl &= ~(operand & (MF | XF))
            elif m == 'SEP':
                fl |= operand & (MF | XF)
            if m in END or m in ('PLP', 'XCE'):
                break
            if m in ('JSR', 'JSL'):
                t = targets(pc, m, mode, length, operand)
                if not t or t[0] not in ret_ok:
                    break
            if (pc + length) >> 15 != pc >> 15:
                ok = False; break
            pc += length
        if not ok or not path:
            continue
        for i, (p, f2, length) in enumerate(path):
            for k in range(p, p + length):
                cdl[k] = CODE | f2
            added += 1
        if is_call:
            cdl[start] |= SUB
        work.extend(more)
    return cdl, added


def main():
    rom, cdl = D.load(sys.argv[1], [a for a in sys.argv[2:] if not a.startswith('--')])
    cdl2, added = extend(rom, cdl)
    before = sum(1 for b in cdl if b & CODE)
    after = sum(1 for b in cdl2 if b & CODE)
    print(f'code bytes {before} -> {after}  ({added} instructions added)')


if __name__ == '__main__':
    main()
