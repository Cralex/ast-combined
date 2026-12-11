"""Proof of concept: week 4 and one other week in a single 8 MB ExHiROM image.

usage: build_merged.py --week N [--out build/ast_merged_wN.sfc]

Layout of the 8 MB image (file offsets; "LoROM bank n" = 32 KB at n*0x8000 of a week's image):

  week 4  main bank n      0x000000 + n*0x10000 + 0x8000   CPU $80+n:8000 (FastROM)
          slideshow $40+n  0x400000 + n*0x10000            CPU $40+n:0000
  week N  main bank n      0x400000 + n*0x10000 + 0x8000   CPU $00+n:8000 (also $40+n:8000)
          slideshow $40+n  0x000000 + n*0x10000            CPU $C0+n:0000

Week N runs entirely from its own copy in the low banks: every ROM address and bank number in
its code moves from $80+n to $00+n. It runs at SlowROM speed there; sharing identical banks
with week 4 (fast) comes later. The reset, NMI and IRQ vectors point into week N.

Week 4 no longer uses the low mirror: its few references to $20 and $2A-$2F go to $A0 and
$AA-$AF instead. Save RAM moves to $A0:6000 for both weeks, as in build_exhirom.py.

Everything the code/data logs (plus extend.py) don't reveal shows up when testing: run the
sweeps with --banks 80-FF on this image; week N must never read those banks.
"""
import sys, glob, argparse
sys.path.insert(0, __file__.rsplit('/', 1)[0])
import dis65816 as D
import extend as E

ROOT = __file__.rsplit('/', 2)[0]
SIG = b'\x78\x18\xfb'          # SEI : CLC : XCE at $F000 of every slideshow code bank


def sram_addr(a):
    return 0xA00000 | 0x6000 | (a & 0x1FFF)


_SLIDES = {}


def slide_banks(rom):
    return [b for b in range(0x40, 0x80) if rom[b * 0x8000 + 0x7000:b * 0x8000 + 0x7003] == SIG]


def transplant_slide_code(rom, cdl, week):
    """Every slide bank carries its own copy of the slideshow program at $F000-$FFFF, differing
    only in slide-specific values. The logs cover only the copies that ran (week 3's intro was
    mostly skipped), so code flags are copied from the most similar logged copy, in week 4 or
    the same week, instruction by instruction where the opcode bytes match."""
    if not _SLIDES:
        r4, c4 = D.load(f'{ROOT}/bszelda_ast4.smc', sorted(glob.glob(f'{ROOT}/cdl/week4*.cdl')))
        _SLIDES['donors'] = [(r4, c4, b) for b in slide_banks(r4)]
    donors = _SLIDES['donors'] + [(rom, cdl, b) for b in slide_banks(rom)]
    added = 0
    for b in slide_banks(rom):
        base = b * 0x8000 + 0x7000
        seg = rom[base:base + 0x1000]
        for dr, dc, db in sorted(donors, key=lambda d: sum(x != y for x, y in zip(seg, d[0][d[2] * 0x8000 + 0x7000:d[2] * 0x8000 + 0x8000]))):
            dbase = db * 0x8000 + 0x7000
            if (dr, db) == (rom, b) or not any(dc[dbase + i] & D.CODE for i in range(0x1000)):
                continue
            i = 0
            while i < 0x1000:
                f = dc[dbase + i]
                if not f & D.CODE:
                    i += 1
                    continue
                op, m, mode, length, operand = D.decode(dr, dbase + i, f)
                if seg[i] == dr[dbase + i] and i + length <= 0x1000:
                    for k in range(length):
                        if not cdl[base + i + k] & D.CODE:
                            cdl[base + i + k] |= dc[dbase + i + k] & (D.CODE | D.MF | D.XF | D.JUMP | D.SUB)
                            added += 1
                i += length
            break
    if added:
        print(f'week {week}: slideshow code flags copied from logged copies: {added} bytes')


class Week:
    def __init__(self, week, low):
        self.week, self.low = week, low      # low: main game in $00-$3F, slideshow in $C0-$FF
        self.shared = set()                  # LoROM banks n that use week 4's copy at $80+n
        rom, cdl = D.load(f'{ROOT}/bszelda_ast{week}.smc', sorted(glob.glob(f'{ROOT}/cdl/week{week}*.cdl')))
        seeds = [(b * 0x8000 + 0x7000, D.MF | D.XF) for b in range(0x40, 0x80)
                 if rom[b * 0x8000 + 0x7000:b * 0x8000 + 0x7003] == SIG]
        if week == 4:
            seeds.append((D.lorom_pc(0xA48820), D.MF | D.XF))
        self.rom = rom
        transplant_slide_code(rom, cdl, week)
        self.cdl, added = E.extend(rom, cdl, seeds)
        self.ins = list(D.sweep(rom, self.cdl))
        print(f'week {week}: {len(self.ins)} instructions ({added} code bytes found statically)')

    # where LoROM file offset pc lands in the 8 MB image
    def file_offset(self, pc):
        bank, off = pc >> 15, pc & 0x7FFF
        if bank < 0x40:
            if bank in self.shared:
                return None                  # week 4's identical copy serves this week too
            return (0x400000 if self.low else 0) + bank * 0x10000 + 0x8000 + off
        return (0 if self.low else 0x400000) + (bank - 0x40) * 0x10000 + off

    # new CPU address for an old ROM address, or None if it doesn't move
    def address(self, a):
        bank, off = a >> 16, a & 0xFFFF
        if off < 0x8000:
            return sram_addr(a) if 0x70 <= bank <= 0x7D else None
        if bank in (0x7E, 0x7F):
            return None
        n = bank & 0x3F
        if 0x40 <= bank <= 0x7D or bank >= 0xC0:                 # slideshow
            return ((0xC0 if self.low else 0x40) | n) << 16 | (off - 0x8000)
        if n in self.shared or not self.low:
            return (0x80 | n) << 16 | off                         # main game: week 4's copy
        return n << 16 | off                                      # main game: own copy

    def bank(self, b):
        """New value for a bank number used on its own (pointer bank byte, data bank, DMA).
        Week 4 keeps its main-game banks (its few low-mirror uses are patched separately)."""
        n = b & 0x3F
        if 0x40 <= b <= 0x7D or b >= 0xC0:
            return (0xC0 if self.low else 0x40) | n
        if self.low and (0x80 <= b <= 0xBF or b <= 0x3F):
            return (0x80 | n) if n in self.shared else n
        return None


def used_as_bank(ins, j, addr, reach=60, index=None, depth=2):
    """True if a 24-bit pointer whose bank byte is at addr is used within reach instructions
    after ins[j] ([dp] or [dp],Y on direct page, JML [abs]). Follows JSR/JSL/JMP up to depth
    levels deep when index (file offset -> instruction index) is given."""
    for q in range(j + 1, min(j + 1 + reach, len(ins))):
        pc, _, _, m, mode, _, o = ins[q]
        if mode in ('dpil', 'dpily', 'absil') and o is not None and o + 2 == addr:
            return True
        if m in ('JSR', 'JSL', 'JMP') and index is not None and depth > 0 and o is not None \
                and mode in ('abs', 'long'):
            tgt = o if m == 'JSL' else (D.lorom_snes(pc) & 0xFF0000) | o
            t = index.get(D.lorom_pc(tgt)) if D.is_rom(tgt) else None
            if t is not None and used_as_bank(ins, t - 1, addr, reach, index, depth - 1):
                return True
        if m in ('RTS', 'RTL', 'RTI'):
            return False
    return False


def patch(W, out, counts):
    def note(k):
        counts[k] = counts.get(k, 0) + 1

    def put(pc, length, value):
        o = W.file_offset(pc)
        if o is None:
            sys.exit(f'week {W.week}: patch needed in shared bank at {D.lorom_snes(pc):06X}')
        out[o + 1:o + length] = value.to_bytes(length - 1, 'little')

    ins = W.ins
    index = {x[0]: i for i, x in enumerate(ins)}
    flow = ('JSR', 'JSL', 'RTS', 'RTL', 'RTI', 'JMP', 'JML', 'BRA', 'BRL')
    # Direct-page bytes (from $10 up) that serve anywhere as the bank byte of a 24-bit pointer.
    # A ROM bank stored there counts even if the pointer is used in another routine (e.g.
    # $80:EB02 sets [$B7] = $8C:8000 and returns; $81:B0F7 reads it). Scratch bytes $00-$0F
    # are used for everything, so they need the pointer use nearby (used_as_bank).
    sinks = {o + 2 for _, _, _, _, mode, _, o in ins if mode in ('dpil', 'dpily') and o is not None}
    sinks = {a for a in sinks if a >= 0x10}

    def bank_sink(j, a):
        return a in sinks or used_as_bank(ins, j, a, index=index)

    # RAM variables that hold a bank: loaded and then stored as a DMA source bank ($43x4), a
    # pointer's bank byte, or pulled into DB (e.g. $1E7E: set from $8C:E375,X, used at $80:8BC2).
    bankvars = set()
    for k, (pc, f, op, m, mode, length, operand) in enumerate(ins):
        if m not in ('STA', 'PHA') or k == 0:
            continue
        if m == 'STA' and not (mode == 'abs' and operand is not None and 0x4300 <= operand < 0x4380
                               and operand & 0xF == 4):
            if not (mode == 'dp' and operand in sinks):
                continue
        if m == 'PHA' and not (k + 1 < len(ins) and ins[k + 1][3] == 'PLB'):
            continue
        for j in range(k - 1, max(k - 4, -1), -1):
            mj, modej, oj = ins[j][3], ins[j][4], ins[j][6]
            if mj == 'LDA':
                if modej in ('abs', 'dp') and oj is not None and oj < 0x2000 and oj not in sinks:
                    bankvars.add(oj)
                elif modej == 'long' and oj is not None and oj >> 16 in (0x7E, 0x7F) and oj & 0xFFFF < 0x2000:
                    bankvars.add(oj & 0xFFFF)
                break
            if mj in flow:
                break
    if bankvars:
        print(f'  week {W.week} bank variables in RAM: ' + ' '.join(f'${v:04X}' for v in sorted(bankvars)))
    for k, (pc, f, op, m, mode, length, operand) in enumerate(ins):
        intro = (pc >> 15) >= 0x40
        if m == '???':
            continue
        # 24-bit operands
        if mode in ('long', 'longx'):
            a = W.address(operand)
            if a is not None and a != operand:
                put(pc, length, a); note('long address')
            continue
        # block moves (MVN/MVP) carry both banks in the instruction: dest low, source high
        if mode == 'bm':
            dst, src = operand & 0xFF, operand >> 8
            nd, ns = W.bank(dst), W.bank(src)
            nd = dst if nd is None else nd
            ns = src if ns is None else ns
            if (nd, ns) != (dst, src):
                put(pc, length, nd | ns << 8); note('block move bank')
            continue
        # in-bank jumps and DMA addresses inside the relocated slideshow
        if intro and m in ('JSR', 'JMP') and mode in ('abs', 'absxi', 'absi') and operand >= 0x8000:
            put(pc, length, operand - 0x8000); note('slideshow jump')
            continue
        if intro and mode in ('abs', 'absx', 'absy') and operand >= 0x8000:
            sys.exit(f'week {W.week}: ROM data read in slideshow code at {D.lorom_snes(pc):06X}')
        # immediates that end up as a bank number, a DMA source address, or a pointer's bank
        if mode in ('imm8', 'immM', 'immX') and m in ('LDA', 'LDX', 'LDY'):
            wide = length == 3
            for j in range(k + 1, min(k + 4, len(ins))):
                _, _, _, m2, mode2, l2, o2 = ins[j]
                if m2 in ('JSR', 'JSL', 'BRA') and m == 'LDA' and o2 is not None:
                    # the bank passed in A to a routine whose first instruction stores it as a
                    # pointer's bank (for example LDA #$99 : JSL $808969 -> STA $02 : JSR upload)
                    pj = ins[j][0]
                    if m2 == 'JSL':
                        tgt = o2
                    elif m2 == 'JSR':
                        tgt = (D.lorom_snes(pj) & 0xFF0000) | o2
                    else:
                        rel = o2 - 256 if o2 > 127 else o2
                        tgt = (D.lorom_snes(pj) & 0xFF0000) | ((D.lorom_snes(pj) + 2 + rel) & 0xFFFF)
                    t = index.get(D.lorom_pc(tgt)) if D.is_rom(tgt) else None
                    if t is not None and ins[t][3] == 'STA' and ins[t][4] == 'dp' and \
                            used_as_bank(ins, t, ins[t][6], index=index):
                        v = operand & 0xFF
                        nb = W.bank(v)
                        if nb is not None and nb != v:
                            put(pc, length, (operand & 0xFF00) | nb); note('bank passed to a call')
                    break
                if m2 in flow:
                    break
                if m2 == 'PHA' and j + 1 < len(ins) and ins[j + 1][3] == 'PLB':
                    v = operand & 0xFF
                    if v == 0x70:
                        put(pc, length, (operand & 0xFF00) | 0xA0); note('save RAM data bank')
                        W.sram_db.append(ins[j + 1][0])
                    else:
                        nb = W.bank(v)
                        if nb is not None and nb != v:
                            put(pc, length, (operand & 0xFF00) | nb); note('data bank')
                    break
                if m2 in ('STA', 'STX', 'STY') and mode2 in ('dp', 'abs') and o2 is not None:
                    if 0x4300 <= o2 < 0x4380 and (o2 & 0xF) in (2, 3, 4):
                        if (o2 & 0xF) == 4 or (wide and (o2 & 0xF) == 3):
                            v = operand & 0xFF if (o2 & 0xF) == 4 else operand >> 8
                            nb = W.bank(v)
                            if nb is not None and nb != v:
                                val = nb if (o2 & 0xF) == 4 else (operand & 0xFF) | nb << 8
                                put(pc, length, val); note('DMA bank')
                        elif intro and (o2 & 0xF) == 2 and operand >= 0x8000:
                            put(pc, length, operand - 0x8000); note('slideshow DMA address')
                        break
                    if o2 in bankvars and mode2 in ('dp', 'abs'):
                        v = operand & 0xFF
                        nb = W.bank(v)
                        if nb is not None and nb != v:
                            put(pc, length, (operand & 0xFF00) | nb); note('bank variable')
                        break
                    if mode2 == 'dp' and bank_sink(j, o2):            # low byte is a bank
                        v = operand & 0xFF
                        if wide and operand >> 8:
                            break
                        nb = W.bank(v) if v != 0x70 else None
                        if nb is not None and nb != v:
                            put(pc, length, (operand & 0xFF00) | nb); note('pointer bank')
                        elif v == 0x70:
                            print(f'  check: save RAM pointer bank at {D.lorom_snes(pc):06X}')
                    elif wide and mode2 == 'dp' and bank_sink(j, o2 + 1):     # high byte is a bank
                        v = operand >> 8
                        nb = W.bank(v)
                        if nb is not None and nb != v:
                            put(pc, length, (operand & 0xFF) | nb << 8); note('pointer bank')
                    break

    # DMA helpers that take the source bank in A's high byte: PHA, then eight LSR A, then
    # STA $4304 (e.g. $A8:8040, called as LDA #$A418 : LDX #addr : LDY #len : JSR $8040).
    helpers = set()
    for t in range(len(ins) - 12):
        if ins[t][3] == 'PHA' and all(ins[t + 1 + i][3] == 'LSR' and ins[t + 1 + i][4] == 'acc' for i in range(8)):
            if any(x[3] == 'STA' and x[6] == 0x4304 for x in ins[t + 9:t + 14]):
                helpers.add(D.lorom_snes(ins[t][0]))
    for k, (pc, f, op, m, mode, length, operand) in enumerate(ins):
        if m not in ('JSR', 'JSL') or operand is None:
            continue
        tgt = operand if m == 'JSL' else (D.lorom_snes(pc) & 0xFF0000) | operand
        if tgt not in helpers:
            continue
        for j in range(k - 1, max(k - 5, -1), -1):
            pj, fj, _, mj, modej, lj, oj = ins[j]
            if mj == 'LDA':
                if modej == 'immM' and lj == 3:
                    nb = W.bank(oj >> 8)
                    if nb is not None and nb != oj >> 8:
                        put(pj, lj, (oj & 0xFF) | nb << 8); note('DMA helper bank')
                break
            if mj in flow or mj in ('PLA', 'TXA', 'TYA', 'ADC', 'SBC', 'AND', 'ORA', 'EOR', 'INC', 'DEC', 'XBA'):
                break

    # bank numbers that come from ROM tables: a store to a pointer's bank byte (or PHA : PLB)
    # whose value was loaded from a table just before. The table's bank bytes are rewritten.
    regs = {'STA': 'A', 'STX': 'X', 'STY': 'Y', 'PHA': 'A'}
    loads = {'LDA': 'A', 'LDX': 'X', 'LDY': 'Y'}
    tables, parts = {}, set()
    for k, (pc, f, op, m, mode, length, operand) in enumerate(ins):
        if m not in regs:
            continue
        if m == 'PHA':
            if not (k + 1 < len(ins) and ins[k + 1][3] == 'PLB'):
                continue
            byte = 0
        else:
            if mode not in ('dp', 'abs') or operand is None:
                continue
            wide = not (f & (D.MF if m == 'STA' else D.XF))
            if operand in bankvars or (mode == 'abs' and 0x4300 <= operand < 0x4380 and operand & 0xF == 4):
                byte = 0
            elif mode == 'dp' and bank_sink(k, operand):
                byte = 0
            elif wide and mode == 'dp' and bank_sink(k, operand + 1):
                byte = 1
            else:
                continue
        r = regs[m]
        for j in range(k - 1, max(k - 6, -1), -1):
            pj, fj, _, mj, modej, lj, oj = ins[j]
            if mj in flow or mj in ('PLA', 'PLX', 'PLY', 'TAX', 'TAY', 'TXA', 'TYA') and r in mj:
                break
            if loads.get(mj) == r:
                if modej in ('abs', 'absx', 'absy') and oj >= 0x8000:
                    t = (D.lorom_snes(pj) & 0xFF0000) | oj
                elif modej in ('long', 'longx') and D.is_rom(oj):
                    t = oj
                else:
                    break
                # Work out the table's shape from the other loads with the same addressing
                # nearby: split tables (low, high and bank parts d bytes apart, d entries each),
                # or a 24-bit table (a 16-bit load two bytes below, entries 3 bytes apart).
                near = {}
                for x in ins[max(0, j - 10):j + 10]:
                    if x[4] == modej and x[6] is not None and x[3] in loads:
                        near[x[6]] = x
                shape = None
                for d in range(1, 0x400):
                    for a, b in ((-1, -2), (1, 2), (-1, 1)):
                        if oj + a * d in near and oj + b * d in near:
                            shape = ('split', d, 1)
                            parts.update((t - oj) + x for x in (oj, oj + a * d, oj + b * d))
                            break
                    if shape:
                        break
                bankpos = oj + byte
                lo16 = near.get(bankpos - 2)
                if shape is None and lo16 is not None and not lo16[1] & D.MF:
                    shape = ('24-bit', None, 3)        # address word just below the bank byte
                if shape is None and byte == 1:
                    shape = ('word', None, 2)
                tables[t + byte] = shape or ('single', None, 1)
                break
    # Week 4 keeps its main-game banks, and its slideshow code is self-contained (verified by
    # play), so its tables stay as they are. Some table slots hold non-pointer values that only
    # look like slideshow banks (e.g. graphics sheets $6E-$7D: $C1:5F08 is not a ROM address).
    if not W.low:
        tables = {}
    for t, (kind, count, stride) in sorted(tables.items()):
        p0 = D.lorom_pc(t)
        # a table ends where another table part begins (e.g. the graphics sheet tables at
        # $8E:8000 and $8E:8073 overlap: the second set is the first shifted by $73 entries)
        later = [x for x in parts if t < x < t + 0x400 and x >> 16 == t >> 16]
        if count and later:
            count = min(count, min(later) - t)
        changed, n = [], 0

        def fix(q):
            v = W.rom[q]
            nb = W.bank(v)
            if nb is not None and nb != v:
                out[W.file_offset(q)] = nb; changed.append(v)

        if kind == '24-bit':
            # follow entries while they look like ROM pointers (unvisited entries count too)
            q = p0
            while q + 1 <= len(W.rom) and not W.cdl[q] & D.CODE:
                word = W.rom[q - 2] | W.rom[q - 1] << 8
                if word < 0x8000 or W.bank(W.rom[q]) is None and not 0x80 <= W.rom[q] <= 0xBF:
                    break
                fix(q); q += 3; n += 1
        elif kind == 'single':
            # the run of consecutive bytes that are all ROM banks (e.g. $8C:E375: $90 $98, the
            # player graphics bank for each gender), up to 64, stopping at code
            for q in range(p0, p0 + 64):
                v = W.rom[q]
                if W.cdl[q] & D.CODE or not (0x80 <= v <= 0xBF or W.bank(v) is not None):
                    break
                fix(q); n += 1
        else:
            q = p0
            while q < len(W.rom) and (n < count if count else W.cdl[q] & D.DATA and not W.cdl[q] & D.CODE):
                if W.cdl[q] & D.DATA:                      # only entries the game read
                    fix(q)
                q += stride; n += 1
        if changed:
            note('bank table'); counts['bank table bytes'] = counts.get('bank table bytes', 0) + len(changed)
        print(f'  bank table at {t:06X} ({kind}, {n} entries): {len(changed)} rewritten')

    # save routine(s) that set DB to save RAM: their short addresses move to $6000-$7FFF
    starts = {pc for pc, *_ in ins}
    for plb in W.sram_db:
        for pc, f, op, m, mode, length, operand in ins:
            if pc <= plb or pc - plb > 0x80:
                continue
            if m == 'PLB':
                break
            if mode in ('abs', 'absx', 'absy') and operand < 0x8000:
                put(pc, length, 0x6000 | (operand & 0x1FFF)); note('save RAM short address')

    # file select's 24-bit pointers into save RAM (8 entries; found at $8C:EA12 in week 4)
    tab = bytes.fromhex('182470') + bytes.fromhex('1a2470')
    i = W.rom.find(tab)
    if i < 0:
        sys.exit(f'week {W.week}: save pointer table not found')
    for t in range(i, i + 24, 3):
        v = int.from_bytes(W.rom[t:t + 3], 'little')
        if v >> 16 == 0x70:
            o = W.file_offset(t)
            out[o:o + 3] = sram_addr(v).to_bytes(3, 'little'); note('save RAM pointer table')

    # the mode table's bank bytes ($80:811E in every week: 24 entries)
    t = D.lorom_pc(0x80811E)
    for e in range(24):
        v = W.rom[t + e]
        nb = W.bank(v)
        if nb is not None and nb != v:
            out[W.file_offset(t + e)] = nb; note('mode table bank')

    # room tile dictionary pointer: LDA #$002A : STA $7E at $80:EAFD (low mirror of $AA)
    p = D.lorom_pc(0x80EAFD)
    if W.rom[p:p + 3] == b'\xa9\x2a\x00':
        if not W.low:                     # week N reads its own copy through $2A already
            out[W.file_offset(p) + 1] = 0xAA; note('room dictionary bank')
    else:
        print(f'  check: week {W.week} room dictionary pointer not at $80:EAFD')


def share(W, W4):
    """Main-game banks week W can take from week 4: byte-identical, and every bank their code
    refers to (long operands, block moves) is shared as well. In practice these are data-only
    banks (graphics, music, expansion data).

    Caveat: some readers walk data across consecutive banks by adding 1 to the bank byte (the
    sound upload at $80:88D4 goes from $99 to $9A at offset $8000). Sharing bank b while b+1
    is the week's own copy (or the reverse) would then switch copies mid-stream. That's only
    harmless when both neighbours hold the same bytes in both weeks. Shared banks' windows are
    filled with STP opcodes, so a wrong switch halts at once instead of reading wrong data."""
    ident = {b for b in range(0x40) if W.rom[b * 0x8000:(b + 1) * 0x8000] == W4.rom[b * 0x8000:(b + 1) * 0x8000]}
    ident.discard(0)                         # bank $80 holds the vectors' window; keep it own
    out = {}
    for pc, f, op, m, mode, length, o in W.ins:
        b = pc >> 15
        if b < 0x40 and o is not None:
            if mode in ('long', 'longx') and D.is_rom(o) and (o >> 16) & 0x7F < 0x40:
                out.setdefault(b, set()).add((o >> 16) & 0x3F)
            elif mode == 'bm':
                out.setdefault(b, set()).update({o & 0x3F, (o >> 8) & 0x3F})
    shared = set(ident)
    while True:
        bad = {b for b in shared if out.get(b, set()) - shared}
        if not bad:
            break
        shared -= bad
    W.shared = shared
    print(f'week {W.week} shares {len(shared)} banks with week 4: ' + ' '.join(f'${b | 0x80:02X}' for b in sorted(shared)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--week', type=int, required=True)
    ap.add_argument('--out')
    a = ap.parse_args()
    out = bytearray(b'\xff' * 0x800000)
    weeks = [Week(4, False), Week(a.week, True)]
    share(weeks[1], weeks[0])
    for W in weeks:
        W.sram_db = []
        for n in range(0x80):
            o = W.file_offset(n * 0x8000)
            if o is None:                   # shared: leave the window empty, as STP opcodes
                o = 0x400000 + n * 0x10000 + 0x8000
                out[o:o + 0x8000] = b'\xdb' * 0x8000
                continue
            out[o:o + 0x8000] = W.rom[n * 0x8000:(n + 1) * 0x8000]
    for W in weeks:
        counts = {}
        patch(W, out, counts)
        print(f'week {W.week}: ' + ', '.join(f'{k} {v}' for k, v in counts.items()))

    # header: CPU $00:FFC0 (ExHiROM) and the old LoROM spot in week 4's bank $80
    for base in (0x40FFC0, 0x00FFC0):
        out[base + 0x15] = 0x35
        out[base + 0x17] = 0x0D
        out[base + 0x1C:base + 0x20] = b'\xff\xff\x00\x00'
    s = sum(out) & 0xFFFF
    for base in (0x40FFC0, 0x00FFC0):
        out[base + 0x1C:base + 0x20] = (s ^ 0xFFFF).to_bytes(2, 'little') + s.to_bytes(2, 'little')
    path = a.out or f'{ROOT}/build/ast_merged_w{a.week}.sfc'
    open(path, 'wb').write(out)
    print(f'wrote {path} (checksum {s:04X}); boots into week {a.week}')


if __name__ == '__main__':
    main()
