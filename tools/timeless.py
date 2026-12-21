"""Timeless, per file (option bit TIMELESS, tools/options.py; docs/merge-plan.md 5ad).

Conn and JamesBond007's patch (patches/timeless/timeless_w{N}.ips, the "clockhide" version, which
the site's prebuilt Master Quest ROMs use): the last minute loops until the week's goal is done,
the week's goal flags in weeks 1-3 ($7EF37C = 3, $0F, $3F) or Ganon's defeat in week 4
($7EF0B5 = 8).

This module is the loop itself, which is what changes when a week ends:
- $80:F930, one copy per week, runs at every minute tick with the new minute. From minute $38 it
  ends the week (stores minute 6 for the next one, the ending starts). The patch rewrites it to
  store $37 instead, unless the goal is done. Here its first instruction becomes a JML to a stub
  that does that when the file has the option, and otherwise (or when the goal is done, or below
  minute $38) runs the original instruction and continues in the original routine, so the
  week-end save hook (tools/weekswitch.py) still sees the end of the week.
- Week 4 $A0:8B97, the time-out ending: with the patch, only when Ganon is defeated, and it
  sets $7EF3CE = 1 instead of starting the ending ($A0:8BF3). A copy of the patched 60 bytes
  runs for files with the option.

- The subtitles. $B8:8500 is the broadcast's subtitle schedule: one word per minute and quarter
  minute (index minute*4 + quarter; $9000 = none, else the subtitle's picture in bank $B8), read
  at $B8:8097 with the byte index from $7FFFA0. The patch takes out minute $37's subtitles (the
  "one minute left" lines), which would otherwise play again in every looped minute, and in
  week 1 moves the first of them to the end of minute $36. Here the reader's LDA $7FFFA0 becomes
  a JSL to a stub that, for files with the option, turns a changed index into one of the
  original table's indexes with the patched value.

The hidden clock is tools/hud.py.
"""
import dis65816 as D
from weekswitch import Asm, BEQ, BCC, BNE, BRA, JMP
import options as OP
from rooms import ips_bytes
from bosses import cpu

MINUTE = 0x7FFFFF
SAVE_MINUTE = 0x7EF4FF
SRAM_MINUTE = 0x7024FF                          # in the original's address space
F930 = 0x80F930
A0_BLOCK = (0xA08B97, 60)                       # week 4: the time-out ending's start
# patched F930 (weeks 1-3): SEP #$30 : STA $7FFFFF : STA $7EF4FF : STA $7024FF : CMP #$38 : BCC
# : LDA flag : CMP #v : BEQ ...   (week 4 loads the minute: LDA $7FFFFF where the others STA it)
HEAD = bytes.fromhex('e230') + bytes.fromhex('8fffff7f8ffff47e8fff2470c938')
FLAG = {1: (0x7EF37C, 0x03), 2: (0x7EF37C, 0x0F), 3: (0x7EF37C, 0x3F), 4: (0x7EF0B5, 0x08)}
# opcodes the A0 block uses, for moving its long addresses: opcode -> length
SUB_TABLE = 0xB88500
SUB_READER = bytes.fromhex('afa0ff7fc230aa8b4bab')   # LDA $7FFFA0 : REP #$30 : TAX : PHB : PHK : PLB
SUB_INDEX = 0x7FFFA0
WEEK = 0x7FFFF9
BLOCK_OPS = {0xAF: 4, 0x8F: 4, 0x22: 4, 0xC9: 2, 0xA9: 2, 0xD0: 2, 0x90: 2, 0x80: 2, 0x28: 1, 0x6B: 1}


def f930_patch(week, patch):
    """The patch's goal flag address and value in F930, after checking the rest is as expected:
    ... CMP #$38 : BCC : LDA flag : CMP #value : BEQ : LDA #$37 ..."""
    p = D.lorom_pc(F930)
    new = bytes(patch[o] for o in range(p, p + 80) if o in patch)
    if week == 4:
        pre, post = bytes.fromhex('e230afffff7f8ffff47e8fff2470c938902a'), bytes.fromhex('f010a937')
    else:
        pre, post = bytes.fromhex('e2308fffff7f8ffff47e8fff2470c938901e'), bytes.fromhex('f010a937')
    n = len(pre)
    if not (new.startswith(pre) and new[n] == 0xAF and new[n + 3] == 0x7E and new[n + 4] == 0xC9
            and new[n + 6:n + 10] == post):
        raise SystemExit(f'timeless: week {week}: $80:F930 is not what the stub expects')
    return int.from_bytes(new[n + 1:n + 4], 'little'), new[n + 5]


def install(out, weeks, alloc, read_opts, root, address):
    """weeks: the Week objects. alloc(size) -> (file offset, CPU address). address(a): the
    image's address of an original SRAM long address. Returns report lines, or None if the
    patches are not there."""
    import os
    paths = {W.week: f'{root}/patches/timeless/timeless_w{W.week}.ips' for W in weeks}
    if not all(os.path.exists(p) for p in paths.values()):
        return None
    P = {w: ips_bytes(p) for w, p in paths.items()}
    report = []

    def put(make):
        n = len(make(0x808000))
        f, c = alloc(n)
        out[f:f + n] = make(c)
        return c

    sram = lambda a: address(a) or a
    for W in weeks:
        w = W.week
        flag, val = f930_patch(w, P[w])
        assert (flag, val) == FLAG[w], (w, hex(flag), val)
        q = D.lorom_pc(F930)
        o = W.image_offset(q)
        first = bytes(W.rom[q:q + 4])
        if o is None or bytes(out[o:o + 4]) != first:
            raise SystemExit(f'timeless: week {w}: $80:F930 not found in the image')
        here = cpu(o)

        def stub(org, w=w, flag=flag, val=val, first=first, here=here):
            a = Asm(org)
            if w == 4:
                a(0x08, 0xE2, 0x30)                                   # PHP : SEP #$30
            else:
                a(0x08, 0xC2, 0x20, 0x48, 0xE2, 0x20)                 # PHP : REP #$20 : PHA : SEP #$20
            a.long(0x22, read_opts); a(0x29, OP.TIMELESS, (BEQ, 'orig'))
            if w == 4:
                a.long(0xAF, MINUTE)
            else:
                a(0xA3, 0x01)                                         # LDA $01,S: the new minute
            a(0xC9, 0x38, (BCC, 'orig'))
            a.long(0xAF, flag); a(0xC9, val, (BEQ, 'orig'))           # goal done: the original ends the week
            a(0xA9, 0x37)                                             # loop the last minute
            a.long(0x8F, MINUTE); a.long(0x8F, SAVE_MINUTE); a.long(0x8F, sram(SRAM_MINUTE))
            if w == 4:
                a(0x28, 0xC2, 0x30, 0x6B)                             # PLP : REP #$30 : RTL (as the original ends)
            else:
                a(0xC2, 0x20, 0x68, 0xA9, 0x37, 0x00, 0x28, 0x6B)     # PLA : LDA #$0037 : PLP : RTL
            if w == 4:
                a('orig:', 0x28, first); a.long(0x5C, here + 4)
            else:
                a('orig:', 0xC2, 0x20, 0x68, 0x28, first); a.long(0x5C, here + 4)
            return a.done()
        s = put(stub)
        out[o:o + 4] = b'\x5c' + s.to_bytes(3, 'little')
        report.append(f'week {w}: $80:F930 (at ${here:06X}) -> ${s:06X} (loops at minute $37 until ${flag:06X} = {val})')

    W4 = next(W for W in weeks if W.week == 4)
    block = bytes(P[4][o] for o in sorted(P[4]) if D.lorom_pc(A0_BLOCK[0]) <= o < D.lorom_pc(A0_BLOCK[0]) + A0_BLOCK[1])
    assert len(block) == A0_BLOCK[1], 'timeless: week 4 $A0:8B97 block'
    q = D.lorom_pc(A0_BLOCK[0])
    o = W4.image_offset(q)
    old = bytes(W4.rom[q:q + 14])
    if o is None or bytes(out[o:o + 14]) != old or old[:10] != b'\xea' * 10:
        raise SystemExit('timeless: week 4 $A0:8B97 not found in the image')
    jsl_at = o + (0xA08BCC - A0_BLOCK[0])                             # the original's JSL $80F930, as relocated
    assert out[jsl_at] == 0x22
    moved, i = bytearray(), 0
    while i < len(block):                                             # move the long addresses (SRAM)
        n = BLOCK_OPS.get(block[i])
        assert n, f'timeless: opcode {block[i]:02X} in the week 4 block'
        ins = bytearray(block[i:i + n])
        if n == 4 and ins[0] in (0xAF, 0x8F) and ins[3] == 0x70:
            ins[1:4] = (sram(int.from_bytes(ins[1:4], 'little')) & 0xFFFFFF).to_bytes(3, 'little')
        if ins[0] == 0x22:
            ins[1:4] = out[jsl_at + 1:jsl_at + 4]
        moved += ins; i += n

    def block_stub(org):
        a = Asm(org)
        a(0x48)                                                       # PHA: the minute
        a.long(0x22, read_opts); a(0x29, OP.TIMELESS, (BEQ, 'orig'))
        a(0x68, bytes(moved))                                         # PLA, then the patched block (ends in RTL)
        a('orig:', 0x68); a.long(0x5C, cpu(o) + 10)                   # PLA : JML to the original's CMP #$38
        return a.done()
    s = put(block_stub)
    out[o:o + 4] = b'\x5c' + s.to_bytes(3, 'little')
    report.append(f'week 4: $A0:8B97 -> ${s:06X} (the time-out ending only after Ganon)')
    report += subtitles(out, weeks, P, put, read_opts)
    return report


def subtitles(out, weeks, P, put, read_opts):
    """The subtitle schedule's changes (module docstring). Returns report lines."""
    t, n = D.lorom_pc(SUB_TABLE), 0x38 * 4
    pairs = {}
    for W in weeks:
        word = lambda r, k: r[t + 2 * k] | r[t + 2 * k + 1] << 8
        new = bytearray(W.rom)
        for o, v in P[W.week].items():
            if t <= o < t + 2 * n:
                new[o] = v
        orig = [word(W.rom, k) for k in range(n)]
        changed = [k for k in range(n) if word(new, k) != orig[k]]
        pairs[W.week] = []
        for k in changed:
            v = word(new, k)
            j = next((j for j in range(n) if orig[j] == v), None)
            assert j is not None, f'timeless: week {W.week}: subtitle ${v:04X} not in the table'
            pairs[W.week].append((2 * k, 2 * j))
    if not any(pairs.values()):
        return []

    def stub(org):                               # JSL from $B8:8097, replaces LDA $7FFFA0 (16-bit A)
        a = Asm(org)
        a(0x08, 0xE2, 0x20)                      # PHP : SEP #$20
        a.long(0x22, read_opts); a(0x29, OP.TIMELESS, (BNE, 'on'), (JMP, 'plain'), 'on:')
        for w, ps in pairs.items():
            if not ps:
                continue
            a.long(0xAF, WEEK); a(0xC9, w, (BNE, f'not{w}'), 0xC2, 0x20)
            a.long(0xAF, SUB_INDEX)
            for i, (k, j) in enumerate(ps):
                a(0xC9, k & 0xFF, k >> 8, (BNE, f'n{w}_{i}'), 0xA9, j & 0xFF, j >> 8, (BRA, 'out'), f'n{w}_{i}:')
            a((JMP, 'out'), f'not{w}:')
        a('plain:', 0xC2, 0x20); a.long(0xAF, SUB_INDEX)
        a('out:', 0x28, 0x6B)                    # PLP : RTL
        return a.done()
    s = put(stub)
    report, done = [], set()
    for W in weeks:
        i = W.rom.find(SUB_READER, t & ~0x7FFF, (t | 0x7FFF) + 1)
        assert i >= 0 and W.rom.count(SUB_READER) == 1, f'timeless: week {W.week}: subtitle reader'
        o = W.image_offset(i)
        if o in done:                            # a shared copy, hooked already
            report.append(f'week {W.week}: subtitles (shared reader)')
            continue
        if o is None or bytes(out[o:o + len(SUB_READER)]) != SUB_READER:
            raise SystemExit(f'timeless: week {W.week}: subtitle reader not in the image')
        done.add(o)
        out[o:o + 4] = b'\x22' + s.to_bytes(3, 'little')
        report.append(f'week {W.week}: subtitles at ${cpu(o):06X}: ' + ', '.join(f'{k:03X}->{j:03X}' for k, j in pairs[W.week]))
    return report
