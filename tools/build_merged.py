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
import sys, os, glob, argparse
sys.path.insert(0, __file__.rsplit('/', 1)[0])
import dis65816 as D
import extend as E
import hooks as H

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
        self.place_all = False               # while building the scratch image: place every bank
        self.neutral = set()                 # routines (SNES addresses) callable in week 4's copy
        rom, cdl = D.load(f'{ROOT}/bszelda_ast{week}.smc', sorted(glob.glob(f'{ROOT}/cdl/week{week}*.cdl')))
        seeds = [(b * 0x8000 + 0x7000, D.MF | D.XF) for b in range(0x40, 0x80)
                 if rom[b * 0x8000 + 0x7000:b * 0x8000 + 0x7003] == SIG]
        if week == 4:
            seeds.append((D.lorom_pc(0xA48820), D.MF | D.XF))
        self.rom = rom
        if not (week == 4 and os.environ.get('NO_TRANSPLANT4')):
            transplant_slide_code(rom, cdl, week)
        self.cdl, added = E.extend(rom, cdl, seeds)
        self.ins = list(D.sweep(rom, self.cdl))
        print(f'week {week}: {len(self.ins)} instructions ({added} code bytes found statically)')

    # where LoROM file offset pc lands in the 8 MB image
    def file_offset(self, pc):
        bank, off = pc >> 15, pc & 0x7FFF
        if bank < 0x40:
            if bank in self.shared and not self.place_all:
                return None                  # week 4's copy serves this week too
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
        Week 4 moves its low-mirror banks $01-$3F up to $81-$BF: the same ROM in LoROM, but in
        the merged image $00-$3F show another week (e.g. the world map at $8E:9419 loads its
        Mode 7 data through [$00] with bank $21)."""
        n = b & 0x3F
        if 0x40 <= b <= 0x7D or b >= 0xC0:
            return (0xC0 if self.low else 0x40) | n
        if self.low and (0x80 <= b <= 0xBF or b <= 0x3F):
            return (0x80 | n) if n in self.shared else n
        if not self.low and 0x01 <= b <= 0x3F:
            return 0x80 | b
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

    def bank_sink(j, a, v=None):
        """Is direct-page byte a the bank of a pointer? A sink used as a pointer elsewhere only
        counts for v >= $80 (a bank the original code would use): $CC-$CD hold [$CB] in bank
        $81 but a tile attribute in $82 ($82:F169 LDA #$1000 : STA $CC; ORA $CC)."""
        if used_as_bank(ins, j, a, index=index):
            return True
        return a in sinks and (v is None or v >= 0x80)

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
            if W.low and m in ('JSL', 'JML') and (operand | 0x800000) in W.neutral:
                a = operand | 0x800000                # call week 4's identical copy
            else:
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
            reg = m[2]
            for j in range(k + 1, min(k + 4, len(ins))):
                _, _, _, m2, mode2, l2, o2 = ins[j]
                # follow the loaded register only (LDY #$06 : LDA $8073,Y : STA $02 stores A)
                if m2 in ('LDA', 'LDX', 'LDY', 'PLA', 'PLX', 'PLY') and m2[2] == reg:
                    break
                if m2 in ('STA', 'STX', 'STY', 'PHA', 'PHX', 'PHY') and m2[2] != reg:
                    continue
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
                    if mode2 == 'dp' and bank_sink(j, o2, operand & 0xFF):            # low byte is a bank
                        v = operand & 0xFF
                        if wide and operand >> 8:
                            break
                        nb = W.bank(v) if v != 0x70 else None
                        if nb is not None and nb != v:
                            put(pc, length, (operand & 0xFF00) | nb); note('pointer bank')
                        elif v == 0x70:
                            print(f'  check: save RAM pointer bank at {D.lorom_snes(pc):06X}')
                    elif wide and mode2 == 'dp' and bank_sink(j, o2 + 1, operand >> 8):     # high byte is a bank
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
        # The general rule misreads some tables in week 4 (the save-pointer table at $8C:EA12
        # looked like the bank part of a split table at $8C:EA08), so week 4 keeps its tables;
        # its room tables are rewritten explicitly below.
        tables = {}
        bankfn = lambda v: None
    else:
        bankfn = W.bank
    # Every ROM address code reads as data (other than through the table itself): a table ends
    # before any of them. E.g. the save check's constant $55AA at $8C:E3A9 sits right after a
    # split table's bank part ($8C:E39F) and must not be taken for one of its entries.
    accesses = set()
    for pc, f, op, m, mode, length, o in ins:
        if o is None or m in ('JSR', 'JMP', 'JSL', 'JML') or mode not in ('abs', 'absx', 'absy', 'long', 'longx'):
            continue
        a24 = o if mode in ('long', 'longx') else (D.lorom_snes(pc) & 0xFF0000) | o
        if D.is_rom(a24):
            accesses.add(a24 | 0x800000)
    for t, (kind, count, stride) in sorted(tables.items()):
        p0 = D.lorom_pc(t)
        # a table ends where another table part begins (e.g. the graphics sheet tables at
        # $8E:8000 and $8E:8073 overlap: the second set is the first shifted by $73 entries)
        later = [x for x in parts | accesses if t < x < t + 0x400 and x >> 16 == t >> 16]
        if count and later:
            count = min(count, min(later) - t)
        changed, n = [], 0

        def fix(q):
            v = W.rom[q]
            if v < 0x40:                      # table entries move only if they were ROM banks
                return
            nb = bankfn(v)
            if nb is not None and nb != v:
                out[W.file_offset(q)] = nb; changed.append(v)

        if kind == '24-bit':
            # follow entries while they look like ROM pointers (unvisited entries count too)
            q = p0
            while q + 1 <= len(W.rom) and not W.cdl[q] & D.CODE:
                word = W.rom[q - 2] | W.rom[q - 1] << 8
                if word < 0x8000 or bankfn(W.rom[q]) is None and not 0x80 <= W.rom[q] <= 0xBF:
                    break
                fix(q); q += 3; n += 1
        elif kind == 'single':
            # the run of consecutive bytes that are all ROM banks (e.g. $8C:E375: $90 $98, the
            # player graphics bank for each gender), up to 64, stopping at code
            for q in range(p0, p0 + 64):
                v = W.rom[q]
                if W.cdl[q] & D.CODE or v < 0x40 or not (0x80 <= v <= 0xBF or W.bank(v) is not None):
                    break
                fix(q); n += 1
        else:
            q = p0
            while q < len(W.rom) and (n < count if count else W.cdl[q] & D.DATA and not W.cdl[q] & D.CODE):
                fix(q)          # all entries: sheets this week's playthrough never loaded too
                q += stride; n += 1
        if changed:
            note('bank table'); counts['bank table bytes'] = counts.get('bank table bytes', 0) + len(changed)
        print(f'  bank table at {t:06X} ({kind}, {n} entries): {len(changed)} rewritten')

    # inline 3-byte tables after JSL $80:881C hold full addresses: their banks move with the
    # week (week 3's $0A:A12D table sent the map and menu code into week 4's $8A)
    starts = {pc for pc, *_ in ins}
    for pc, f, op, m, mode, length, operand in ins:
        if m != 'JSL' or mode != 'long' or (operand | 0x800000) != 0x80881C:
            continue
        pos, bank = [], pc >> 15
        E._table(W.rom, W.cdl, pc + length, (bank + 1) * 0x8000, 3, 0, bank, starts, D.MF | D.XF, pos)
        for q in pos:
            v = int.from_bytes(W.rom[q:q + 3], 'little')
            a = W.address(v)
            if a is not None and a != v:
                o = W.file_offset(q)
                if o is None:
                    sys.exit(f'week {W.week}: inline table entry in shared bank at {D.lorom_snes(q):06X}')
                out[o:o + 3] = a.to_bytes(3, 'little'); note('inline table entry')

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
            # the room pointer tables (144 rooms x 3 bytes at $80:E778 and $80:E928) point into
            # $2B-$2F through the low mirror; week 4 reads its own fast copy instead
            for t in (0x80E778, 0x80E928):
                for r in range(144):
                    q = D.lorom_pc(t) + 3 * r + 2
                    if 0x20 <= W.rom[q] <= 0x3F:
                        out[W.file_offset(q)] = W.rom[q] | 0x80; note('room table bank')
    else:
        print(f'  check: week {W.week} room dictionary pointer not at $80:EAFD')

    # Original bug, all weeks: the save routine ($80:8996, and $9C:D28F) copies the game data to
    # $70:2000 and then stores a checksum at $70:0002/$70:0004. With the 8 KB of save RAM every
    # week declares, $70:2000 is $70:0000, so the checksum overwrote the saved flags of rooms
    # $01 and $02 (week 3's first dungeon: its key chest came back opened). Nothing reads the
    # checksum, so the stores become NOPs.
    for pc, f, op, m, mode, length, operand in ins:
        if m == 'STA' and mode == 'long' and operand >> 16 == 0x70 and operand & 0x1FFF in (2, 4):
            o = W.file_offset(pc)
            out[o:o + 4] = b'\xea' * 4; note('save checksum store removed')


def keep_scratch(W, out, free):
    """Original bug, all weeks: the broadcast code runs in the NMI handler every frame, lag
    frames included (JSL $80:F804 at $80:81C5), and the subtitle step writes scratch byte $00
    (STA $00 at $B8:8074) without saving it. On a lag frame the main code is interrupted, and
    the dialogue's character drawer ($8E:9E4F-$9EB6) keeps its pass counter in $00: one letter
    comes out half-drawn or smeared until the box closes. The stub at $80:F804
    (JML $80:F836) is pointed at a wrapper that saves and restores $00. Both callers run with
    8-bit A, and $80:F836 returns through PLP : RTL."""
    o = W.file_offset(D.lorom_pc(0x80F804))
    if out[o] != 0x5C:
        print(f'  check: week {W.week} broadcast stub not at $80:F804'); return
    tgt = bytes(out[o + 1:o + 4])
    spc = free.alloc(11)
    w = b'\xa5\x00\x48\x22' + tgt + b'\x68\x85\x00\x6b'   # LDA $00 : PHA : JSL tgt : PLA : STA $00 : RTL
    wo = free.file_offset(spc)
    out[wo:wo + len(w)] = w
    out[o + 1:o + 4] = D.lorom_snes(spc).to_bytes(3, 'little')
    print(f'week {W.week}: broadcast call keeps $00 (wrapper at ${D.lorom_snes(spc):06X})')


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


def neutral_routines(W4, WN, shared):
    """Routines week N can call in week 4's copy: same address and bytes in both weeks, and
    nothing week-specific inside: no long or absolute ROM data access outside shared banks, no
    bank numbers loaded, no in-bank jump tables, and every routine they call is neutral too.
    Example: the jump-table helper at $80:8801, which reads its table from the caller."""
    def split(ins):
        out, cur, start = {}, [], None
        for x in ins:
            pc, f = x[0], x[1]
            if pc >> 15 >= 0x40:
                continue
            if (f & D.SUB) or start is None or (pc >> 15) != (start >> 15):
                if cur:
                    out[start] = cur
                cur, start = [], pc
            cur.append(x)
        if cur:
            out[start] = cur
        return out
    R4, RN = split(W4.ins), split(WN.ins)
    cand = {}
    for st, ins in R4.items():
        other = RN.get(st)
        if not other or [x[0] for x in other] != [x[0] for x in ins]:
            continue
        end = ins[-1][0] + ins[-1][5]
        if W4.rom[st:end] != WN.rom[st:end]:
            continue
        cand[st] = ins
    def ok_static(ins):
        for k, (pc, f, op, m, mode, length, o) in enumerate(ins):
            # indexed and indirect jumps and calls (JMP/JSR (abs,X), JMP (abs)) go through a
            # table in this bank to routines never checked here, e.g. $81:B957's JSR ($B94B,X)
            if m == '???' or mode == 'bm' or mode in ('absxi', 'absi') and (pc >> 15) not in shared:
                return False
            # the jump-table helpers dispatch through the inline table after the JSL, in this bank
            if m == 'JSL' and (o | 0x800000) in E.JUMP_TABLES and (pc >> 15) not in shared:
                return False
            if m in ('PHK', 'PLB', 'PHB'):           # sets its own data bank: reads week 4's
                return False
            if mode in ('abs', 'absx', 'absy') and o is not None and o >= 0x8000 and m not in ('JSR', 'JMP'):
                return False
            if mode in ('long', 'longx') and D.is_rom(o) and m not in ('JSL', 'JML'):
                if ((o >> 16) & 0x7F) < 0x40 and ((o >> 16) & 0x3F) not in shared:
                    return False
                if ((o >> 16) & 0x7F) >= 0x40:
                    return False
            if mode in ('imm8', 'immM', 'immX') and o is not None:
                v = o & 0xFF
                if 0x80 <= v <= 0xFF or (length == 3 and 0x80 <= (o >> 8) <= 0xFF):
                    nxt = ins[k + 1][3] if k + 1 < len(ins) else ''
                    if nxt in ('STA', 'STX', 'STY', 'PHA', 'PHX', 'PHY'):
                        return False
        return True
    neutral = {st for st, ins in cand.items() if ok_static(ins)}
    # Where control leaves a routine other than by call or return: branches to outside it, and
    # falling off its last instruction (routines are split at every entry point, so a stub like
    # LDY #$00 : BRA common runs on into code that may not be neutral). Those must be neutral too.
    STOP = {'RTS', 'RTL', 'RTI', 'JMP', 'JML', 'BRA', 'BRL', 'STP'}
    exits = {}
    for st in neutral:
        pcs = {x[0] for x in cand[st]}
        ex = set()
        for pc, f, op, m, mode, length, o in cand[st]:
            if mode in ('rel8', 'rel16') and o is not None:
                off = o - 256 if length == 2 and o > 127 else o - 65536 if length == 3 and o > 32767 else o
                t = (pc & ~0x7FFF) | ((pc + length + off) & 0x7FFF)
                if t not in pcs:
                    ex.add(t)
            if m not in STOP and pc + length not in pcs:
                ex.add(pc + length)
        exits[st] = ex
    while True:
        drop = {st for st in neutral if any(t not in neutral and (t >> 15) not in shared for t in exits[st])}
        for st in neutral:
            for pc, f, op, m, mode, length, o in cand[st]:
                if m in ('JSL', 'JML') and mode == 'long' and D.is_rom(o) and ((o >> 16) & 0x7F) < 0x40:
                    t = D.lorom_pc(o)
                    if (t >> 15) not in shared and t not in neutral:
                        drop.add(st); break
                if m in ('JSR', 'JMP') and mode == 'abs':
                    t = (pc & ~0x7FFF) | (o & 0x7FFF)
                    if (t >> 15) not in shared and t not in neutral and t not in {x[0] for x in cand[st]}:
                        drop.add(st); break
        if not drop:
            break
        neutral -= drop
    return {D.lorom_snes(st) for st in neutral}


def lorom_view(buf, W):
    """The week's 4 MB LoROM image as it stands in an 8 MB buffer (main game only)."""
    img = bytearray(0x200000)
    for n in range(0x40):
        o = W.file_offset(n * 0x8000)
        img[n * 0x8000:(n + 1) * 0x8000] = buf[o:o + 0x8000]
    return img


def hook_bank(n, W4, WN, img4, imgN, out, free):
    """Hook every difference between the two rewritten copies of LoROM bank n into week 4's
    copy in out. Returns (hooks, reason): reason is None on success."""
    lo = n * 0x8000
    diff = [i for i in range(lo, lo + 0x8000) if img4[i] != imgN[i]]
    # Instruction starts in each week, borrowing the other week's logged instructions where
    # one week never ran that code and holds the same opcode byte there.
    hi = lo + 0x8000
    f4 = bytearray(W4.cdl[lo:hi]); fN = bytearray(WN.cdl[lo:hi])
    for own, other, rown, roth in ((f4, fN, img4, imgN), (fN, f4, imgN, img4)):
        for q in range(0x8000):
            if other[q] & D.CODE and not own[q] & D.CODE and rown[lo + q] == roth[lo + q]:
                own[q] |= other[q] & (D.CODE | D.MF | D.XF)

    def starts_of(img, flags):
        st, q = {}, 0
        while q < 0x8000:
            fl = flags[q]
            if not fl & D.CODE:
                q += 1
                continue
            op, m, mode, length, operand = D.decode(img, lo + q, fl)
            st[lo + q] = (lo + q, fl, op, m, mode, length, operand)
            q += length
        return st
    starts4, startsN = starts_of(img4, f4), starts_of(imgN, fN)
    both = sorted(set(starts4) & set(startsN))
    import bisect

    UNCOND = ('JML', 'JMP', 'BRA', 'BRL', 'RTS', 'RTL', 'RTI')
    keys4, keysN = sorted(starts4), sorted(startsN)

    def walk(starts, a, limit):
        """Instruction boundaries reached from a by following one week's instruction chain.
        Bytes after an unconditional jump up to the next known instruction are filler (week 4's
        restoration-patch JMLs leave a few never-run bytes behind, e.g. $87:AEAB)."""
        keys = keys4 if starts is starts4 else keysN
        seen, q = set(), a
        while q <= limit:
            seen.add(q)
            x = starts.get(q)
            if x is None:
                break
            q += x[5]
            if x[3] in UNCOND and q not in starts:
                k = bisect.bisect_left(keys, q)
                if k < len(keys) and keys[k] - q <= 8:
                    q = keys[k]
        seen.add(q)
        return seen

    def region_for(p):
        """A hook range [a, b) covering byte p: whole instructions in both weeks, at least 4
        bytes, with no branch target after its first byte. Tries nearby starts."""
        k = bisect.bisect_right(both, p) - 1
        for a in [both[j] for j in range(k, max(k - 6, -1), -1)]:
            if p - a > 24:
                break
            ends = sorted(walk(starts4, a, p + 32) & walk(startsN, a, p + 32))
            for b in ends:
                if b <= p or b - a < 4:
                    continue
                if not all(q in starts4 or not (W4.cdl[q] & D.CODE) for q in [a]):
                    break
                if any((W4.cdl[q] | WN.cdl[q]) & (D.JUMP | D.SUB) for q in range(a + 1, b)):
                    break
                return a, b
        return None

    regions, i = [], 0
    while i < len(diff):
        p = diff[i]
        f4, fN = W4.cdl[p], WN.cdl[p]
        if not (f4 | fN) & D.CODE:
            # Data, or bytes neither playthrough logged. DMA transfers (graphics) don't show in
            # the logs as reads, so unlogged differences count as data too: sprite graphics in
            # $98 were shared this way and week 3 showed week 4's sprites.
            return 0, f'data differs at {D.lorom_snes(p):06X}'
        r = region_for(p)
        if r is None:
            return 0, f'no safe hook range around {D.lorom_snes(p):06X}'
        a, b = r
        while i < len(diff) and diff[i] < b:
            i += 1
        if regions and regions[-1][1] > a:
            return 0, f'overlapping hooks at {D.lorom_snes(a):06X}'
        regions.append([a, b])
    hooks = 0
    for a, b in regions:
        variants = {}
        for wk, W, img, starts in ((4, W4, img4, starts4), (WN.week, WN, imgN, startsN)):
            code, q = [], a
            while q < b:
                x = starts.get(q)
                if x is None and code and code[-1][2] in UNCOND:
                    break                     # filler after an unconditional jump: never runs
                if x is None:
                    return 0, f'week {wk}: no instruction at {D.lorom_snes(q):06X}'
                op, m, mode, length, operand = x[2], x[3], x[4], x[5], x[6]
                code.append((D.lorom_snes(q), bytes(img[q:q + length]), m, mode, length, operand))
                q += length
            variants[wk] = code
        same_bank = any(m in ('JSR', 'JMP') and mode in ('abs', 'absxi', 'absi') for c in variants.values() for _, _, m, mode, _, _ in c)
        size = 40 + sum(len(r) + 4 for c in variants.values() for _, r, *_ in c)
        spc = free.alloc(size, n if same_bank else None)
        if spc is None:
            spc = free.alloc(size, n)
        if spc is None:
            return 0, f'no free space for hook at {D.lorom_snes(a):06X}'
        stub_snes = D.lorom_snes(spc)
        rel = {}
        for wk, code in variants.items():
            r = H.relocate(code, code[0][0], stub_snes)
            if r is None:
                return 0, f'week {wk}: instructions at {D.lorom_snes(a):06X} cannot move'
            rel[wk] = r
        stub = H.stub_bytes(rel, D.lorom_snes(b), stub_snes)
        if stub is None or len(stub) > size:
            return 0, f'stub too large at {D.lorom_snes(a):06X}'
        so = W4.file_offset(spc)
        out[so:so + len(stub)] = stub
        o = W4.file_offset(a)
        out[o:o + 4] = b'\x5c' + stub_snes.to_bytes(3, 'little')
        out[o + 4:o + (b - a)] = b'\xea' * (b - a - 4)
        hooks += 1
    return hooks, None


def build(W4, WN, hooked):
    """One attempt: week 4 in place, week N in the low banks sharing the identical banks and
    the banks in hooked. Returns (out, failures {bank: reason})."""
    out = bytearray(b'\xff' * 0x800000)
    WN.shared = WN.identical | hooked
    WN.neutral = set() if os.environ.get('NO_NEUTRAL') else neutral_routines(W4, WN, WN.shared)
    print(f'week {WN.week}: {len(WN.neutral)} routines callable in week 4\'s copy')
    for W in (W4, WN):
        W.sram_db = []
    W4.place_all = False
    for n in range(0x80):
        o = W4.file_offset(n * 0x8000)
        out[o:o + 0x8000] = W4.rom[n * 0x8000:(n + 1) * 0x8000]
    counts = {}
    patch(W4, out, counts)
    print(f'week 4: ' + ', '.join(f'{k} {v}' for k, v in counts.items()))
    # week N: rewrite every bank into a scratch image, then take what it needs
    scratch = bytearray(b'\xff' * 0x800000)
    WN.place_all = True
    for n in range(0x80):
        o = WN.file_offset(n * 0x8000)
        scratch[o:o + 0x8000] = WN.rom[n * 0x8000:(n + 1) * 0x8000]
    counts = {}
    patch(WN, scratch, counts)
    print(f'week {WN.week}: ' + ', '.join(f'{k} {v}' for k, v in counts.items()))
    img4, imgN = lorom_view(out, W4), lorom_view(scratch, WN)
    WN.place_all = False
    for n in range(0x80):
        o = WN.file_offset(n * 0x8000)
        src = n * 0x8000
        if n < 0x40:
            so = 0x400000 + n * 0x10000 + 0x8000
            if o is None:                     # shared: the window stays empty (STP)
                out[so:so + 0x8000] = b'\xdb' * 0x8000
            else:
                out[so:so + 0x8000] = scratch[so:so + 0x8000]
        else:
            so = (n - 0x40) * 0x10000
            out[so:so + 0x8000] = scratch[so:so + 0x8000]
    free = H.FreeSpace(W4.rom, W4.cdl, out, W4.file_offset, reserve=(0x2A,))   # $AA: room blocks (rooms.py)
    failures, total = {}, 0
    for n in sorted(hooked):
        k, why = hook_bank(n, W4, WN, img4, imgN, out, free)
        if why:
            failures[n] = why
        else:
            total += k
            print(f'  ${n | 0x80:02X}: shared with {k} hooks')
    for W in (W4, WN):                       # after the hooks, so their stubs stay where they were
        keep_scratch(W, out, free)
    return out, failures, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--week', type=int, required=True)
    ap.add_argument('--out')
    ap.add_argument('--no-hooks', action='store_true', help='share only identical data banks')
    ap.add_argument('--only', help='hook only these banks, e.g. 81,86 (for testing)')
    ap.add_argument('--boot', type=int, help='week the vectors start (default: --week); 4 for week 4')
    ap.add_argument('--no-pack-slides', action='store_true', help='keep each slide\'s banks as they are (no tools/slides.py)')
    a = ap.parse_args()
    W4, WN = Week(4, False), Week(a.week, True)
    share(WN, W4)
    if os.environ.get('NO_SHARE'):
        WN.shared = set()
    WN.identical = set(WN.shared)
    # candidates: banks that differ from week 4 in fewer than 600 bytes (except $80, which
    # holds the vectors' window and the interrupt handlers)
    hooked = set()
    if not a.no_hooks:
        for n in range(1, 0x40):
            if n in WN.identical:
                continue
            d = sum(x != y for x, y in zip(WN.rom[n * 0x8000:(n + 1) * 0x8000], W4.rom[n * 0x8000:(n + 1) * 0x8000]))
            if d < 600:
                hooked.add(n)
        if a.only:
            hooked &= {int(x, 16) & 0x3F for x in a.only.split(',') if x}
    while True:
        out, failures, total = build(W4, WN, hooked)
        if not failures:
            break
        for n, why in sorted(failures.items()):
            print(f'  ${n | 0x80:02X}: not shared ({why})')
        hooked -= set(failures)
    print(f'week {a.week} uses week 4\'s copy of {len(WN.shared)} banks ({len(hooked)} with {total} hooks); '
          f'{64 - len(WN.shared)} windows used')

    # The vectors (in the $00:FFxx window, i.e. week N's copy of bank $80) jump to week N's
    # reset, NMI and IRQ code. --boot 4 points them at week 4's instead.
    if a.boot == 4:
        for at, tgt in ((0xFFA1, 0x80814A), (0xFFA5, 0x808000), (0xFFA9, 0x80835D)):
            o = 0x400000 + at
            if out[o] != 0x5C:
                sys.exit(f'unexpected vector stub at $00:{at:04X}')
            out[o + 1:o + 4] = tgt.to_bytes(3, 'little')

    if not a.no_pack_slides:
        import slides as SL
        st = SL.pack(out, [('4', W4.rom, W4.file_offset), (str(a.week), WN.rom, WN.file_offset)])
        # graphics sheets: week N uses week 4's copy of every identical sheet; its banks $91-$96
        # are then unused (tools/gfxsheets.py)
        import gfxsheets as G
        sh, sd, nb = G.relocate(out, W4, WN, st['store'], SL.cpu)
        print(f'week {a.week}: {sh} graphics sheets shared with week 4, {sd} stored apart '
              f'({nb // 1024} KB); banks $91-$96 freed')
        # indoor rooms: week N reads week 4's block dictionary (extended) and its own copy of
        # the 16x16 table, and week 4's room layers wherever they decode the same
        import rooms as RM
        r = RM.relocate(out, W4, WN, st['store'], SL.cpu)
        for W in (W4, WN):
            bad = RM.check(out, W)
            if bad:
                sys.exit(f'rooms: {bad} of week {W.week}\'s room layers decode differently')
        print(f"week {a.week}: rooms use week 4's dictionary (+{r['blocks']} blocks) and a "
              f"{r['table_kb']} KB 16x16 table (+{r['tiles']} tiles) at ${r['tab']:06X}; "
              f"{r['layers'] - r['own']} of {r['layers']} layers shared, {r['own']} own "
              f"({r['own_kb']} KB); {r['freed']} windows ($AA-$AF) freed")

    # header: CPU $00:FFC0 (ExHiROM) and the old LoROM spot in week 4's bank $80
    for base in (0x40FFC0, 0x00FFC0):
        out[base + 0x15] = 0x35
        out[base + 0x17] = 0x0D
        out[base + 0x1C:base + 0x20] = b'\xff\xff\x00\x00'
    s = sum(out) & 0xFFFF
    for base in (0x40FFC0, 0x00FFC0):
        out[base + 0x1C:base + 0x20] = (s ^ 0xFFFF).to_bytes(2, 'little') + s.to_bytes(2, 'little')
    boot = a.boot or a.week
    path = a.out or f'{ROOT}/build/ast_merged_w{a.week}' + ('_boot4' if boot == 4 else '') + '.sfc'
    open(path, 'wb').write(out)
    print(f'wrote {path} (checksum {s:04X}); boots into week {boot}')


if __name__ == '__main__':
    main()
