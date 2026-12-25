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
- XCE, RTI and RTS/RTL end a path (flags after them are unknown or the path is done). PLP
  ends it too, unless a PHP earlier on the same path saved the flags and the pushes and pulls
  in between balance: then the path continues with the flags PHP saved.
- Inline jump tables after JSL $80:8801 (2-byte entries in the caller's bank) and JSL $80:881C
  (3-byte entries) are read until logged code, a byte an entry points to, or an entry that
  isn't a ROM address (zero entries are skipped); the dispatcher jumps with 8-bit registers.
- In-bank tables of JSR/JMP (abs,X) are read the same way, with the flags at the jump.
- The 24 entries of the game-mode table ($80:80EE/$8106/$811E, all weeks) are entry points:
  a mode the playthroughs never entered (week 3's $15 at $02:8565) is otherwise never found.
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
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


PUSH = {'PHA': 1, 'PHX': 1, 'PHY': 1, 'PHB': 1, 'PHK': 1, 'PHD': 1, 'PHP': 1, 'PEA': 1, 'PEI': 1, 'PER': 1}
PULL = {'PLA', 'PLX', 'PLY', 'PLB', 'PLD', 'PLP'}


def _returns(rom, cdl, t, ret, limit=200):
    """Static check over logged code: every path from t that is followed reaches `ret` (RTS or
    RTL), none calls an inline jump-table dispatcher, and at least one path ends in `ret` with
    its pushes and pulls balanced. A path that pulls more than it pushed takes the return
    address: it aborts the caller (ALttP's sprite routines: PLA : PLA : RTS when the sprite is
    inactive, $9F:C0E0 in week 2) and is not followed further; the routine still returns on its
    other paths. An inline-table dispatcher pulls the return address on every path, so none
    returns balanced."""
    seen, work, found = set(), [(t, 0)], False
    while work:
        pc, depth = work.pop()
        while True:
            if (pc, depth) in seen or len(seen) > limit:
                break
            seen.add((pc, depth))
            if pc >= len(cdl) or not cdl[pc] & CODE:
                return False
            op, m, mode, length, operand = D.decode(rom, pc, cdl[pc])
            if m in PUSH:
                depth += 1
            elif m in PULL:
                depth -= 1
                if depth < 0:
                    break                      # takes the return address: aborts the caller
            if m == 'JSL' and mode == 'long' and (operand | 0x800000) in JUMP_TABLES:
                return False
            if m in ('RTS', 'RTL', 'RTI'):
                if m != ret:
                    return False
                found = found or depth == 0; break
            if m == 'JMP' and mode == 'absxi' and operand >= 0x8000:
                # in-bank jump table: follow the entries that point at known code (jump_tables()
                # has already turned the table's targets into code), up to the first that doesn't
                base = (pc & ~0x7FFF) | (operand & 0x7FFF)
                for e in range(0, 0x100, 2):
                    q = base + e
                    if q + 1 >= len(rom) or (q & ~0x7FFF) != (pc & ~0x7FFF):
                        break
                    v = rom[q] | rom[q + 1] << 8
                    x = (pc & ~0x7FFF) | (v & 0x7FFF)
                    if v < 0x8000 or not cdl[x] & CODE:
                        break
                    work.append((x, depth))
                break
            if m in ('JMP', 'JML') and mode not in ('abs', 'long') or m == 'STP':
                return False
            for x in targets(pc, m, mode, length, operand):
                if m in BRANCH or m in ('BRA', 'BRL', 'JMP', 'JML'):
                    work.append((x, depth))
            if m in ('BRA', 'BRL', 'JMP', 'JML'):
                break
            pc += length
    return found


def returning_targets(rom, cdl):
    """Call targets for which at least one logged call site has a logged fall-through, or
    whose logged code returns (see _returns)."""
    ok, calls = set(), {}
    for pc, f, op, m, mode, length, operand in D.sweep(rom, cdl):
        if m in ('JSR', 'JSL'):
            t = targets(pc, m, mode, length, operand)
            if t and pc + length < len(cdl) and cdl[pc + length] & CODE:
                ok.add(t[0])
            elif t:
                calls[t[0]] = 'RTS' if m == 'JSR' else 'RTL'
    for t, ret in calls.items():
        if t not in ok and _returns(rom, cdl, t, ret):
            ok.add(t)
    return ok


JUMP_TABLES = {0x808801: 2, 0x80881C: 3}       # dispatcher -> entry size


def jump_tables(rom, cdl, ins):
    """(target, flags) of every jump-table entry: inline tables after a call to a dispatcher,
    and RTS dispatch (LDA table,X/Y : DEC A : PHA : [SEP] : RTS; the entries are the targets).
    A table ends at an entry that points into the middle of a known instruction."""
    found = []
    ins = list(ins)
    starts = {x[0] for x in ins}
    for i, (pc, f, op, m, mode, length, operand) in enumerate(ins):
        bias = 0
        if m in ('JSR', 'JMP') and mode == 'absxi' and operand >= 0x8000:
            bank = pc >> 15
            found.extend(_table(rom, cdl, bank * 0x8000 + (operand & 0x7FFF), (bank + 1) * 0x8000,
                                2, 0, bank, starts, f & (MF | XF)))
            continue
        if m == 'LDA' and mode in ('absx', 'absy') and operand >= 0x8000 and not f & MF:
            seq = [x[3] for x in ins[i + 1:i + 5]]
            if seq[:2] != ['DEC', 'PHA'] or 'RTS' not in seq[2:4]:
                continue
            size, bias, bank = 2, 0, pc >> 15
            p, stop = bank * 0x8000 + (operand & 0x7FFF), (bank + 1) * 0x8000
            flags = None                   # registers as at the RTS
            for x in ins[i + 1:i + 5]:
                if x[3] == 'RTS':
                    flags = x[1] & (MF | XF); break
            found.extend(_table(rom, cdl, p, stop, size, bias, bank, starts, flags))
            continue
        if m != 'JSL' or mode != 'long' or (operand | 0x800000) not in JUMP_TABLES:
            continue
        size = JUMP_TABLES[operand | 0x800000]
        bank = pc >> 15
        found.extend(_table(rom, cdl, pc + length, (bank + 1) * 0x8000, size, 0, bank, starts, MF | XF))
    return found


def _table(rom, cdl, p, stop, size, bias, bank, starts, flags, pos=None):
    """Entries of one table from p: [(target, flags)]; pos, if given, collects entry offsets."""
    found = []
    if True:
        while p + size <= stop:
            if any(cdl[k] & CODE for k in range(p, p + size)):
                break
            v = int.from_bytes(rom[p:p + size], 'little')
            if v == 0:                       # unused entry
                p += size
                continue
            if size == 2:
                v += bias
                if v < 0x8000 or v > 0xFFFF:
                    break
                t = bank * 0x8000 + (v & 0x7FFF)
            else:
                if not D.is_rom(v) or ((v >> 16) & 0x7F) >= 0x40:
                    break
                t = D.lorom_pc(v)
            if cdl[t] & CODE and t not in starts:
                break                        # into the middle of an instruction: not a table entry
            if not cdl[t] & CODE and (cdl[t] & DATA or rom[t] in BAD):
                break
            found.append((t, flags))
            if pos is not None:
                pos.append(p)
            if t >> 15 == bank and t > p:
                stop = min(stop, t)
            p += size
    return found


MODE_TABLE = (0x80EE, 0x8106, 0x811E, 24)      # low, high, bank parts in bank $80; entries


def mode_table(rom):
    lo, hi, bk, n = (D.lorom_pc(0x800000 | a) if a > 0xFF else a for a in MODE_TABLE)
    out = []
    for e in range(n):
        v = rom[lo + e] | rom[hi + e] << 8 | rom[bk + e] << 16
        if D.is_rom(v) and ((v >> 16) & 0x7F) < 0x40:
            out.append((D.lorom_pc(v), MF | XF))
    return out


def extend(rom, cdl, seeds=()):
    """seeds: extra (file_offset, MX flags) entry points known from outside the logs."""
    cdl = bytearray(cdl)
    seeds = list(seeds) + mode_table(rom)
    total = 0
    while True:
        new = jump_tables(rom, cdl, D.sweep(rom, cdl))
        new = [(t, fl) for t, fl in new if not cdl[t] & CODE]
        cdl, added = _extend(rom, cdl, list(seeds) + new)
        total += added
        seeds = ()
        if not added:
            return cdl, total


def _extend(rom, cdl, seeds=()):
    ret_ok = returning_targets(rom, cdl)
    work = [(pc, fl, True) for pc, fl in seeds]
    for pc, f, op, m, mode, length, operand in D.sweep(rom, cdl):
        fl = f & (MF | XF)
        for t in targets(pc, m, mode, length, operand):
            work.append((t, fl, m in ('JSR', 'JSL')))
        if m in BRANCH:
            work.append((pc + length, fl, False))
        # a call whose return is known only now (found in an earlier pass)
        if m in ('JSR', 'JSL'):
            t = targets(pc, m, mode, length, operand)
            if t and t[0] in ret_ok:
                work.append((pc + length, fl, False))
    added = 0
    while work:
        start, fl, is_call = work.pop()
        if not 0 <= start < len(rom) or cdl[start] & (CODE | DATA):
            continue
        path, pc, ok, more = [], start, True, []
        pstack = []                    # [flags at PHP, pushes since]: PLP restores them if balanced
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
            if m == 'PHP':
                pstack.append([fl, 0])
            elif pstack and m in PUSH:
                pstack[-1][1] += 1
            elif pstack and m in PULL and m != 'PLP':
                pstack[-1][1] -= 1
            if m == 'PLP':
                if not pstack or pstack[-1][1] != 0:
                    break
                fl = pstack.pop()[0]               # the flags PHP saved (REP/SEP above undone)
            elif m in END or m == 'XCE':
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
