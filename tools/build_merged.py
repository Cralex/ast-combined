"""AST Combined: the four weeks of BS Zelda: Ancient Stone Tablets in one 8 MB ExHiROM image.

usage: build_merged.py [--weeks 3,1,2] [--msu spc|dub] [--pictures LANG] [--out FILE]
       (default: build/ast-combined.sfc; --help lists every option; README.md explains them)

The layout below was first written for week 4 and one low week; the release places three low
weeks (3, 1, 2) the same way, sharing banks where they are equal (docs/merge-plan.md).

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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dis65816 as D
import extend as E
import hooks as H

import paths
ROOT = paths.USER                    # the ROMs, patches/ and build/ (tools/paths.py)
SIG = b'\x78\x18\xfb'          # SEI : CLC : XCE at $F000 of every slideshow code bank
# Code no playthrough ran and the static walk doesn't reach (entered through pointers), checked
# by hand in all four weeks: SNES address -> M/X flags at entry. Seeding it lets hook_bank hook
# differences in it instead of treating them as data.
SEEDS = {
    0x819B7D: 0,              # LDX #$13F0 : LDA #$000A : JSR $97D2 ... LDA #$xxxx (a pointer into
                              # $84, which differs) : JSR $CD6B; blocked sharing $81 (9B94)
}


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
    if 'donors' not in _SLIDES:
        r4, c4 = D.load(paths.rom(4), paths.cdl(4))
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


# Messages that differ between weeks in a bank that is otherwise the same, reached only through
# a pointer table in a bank every low week keeps in its own copy: (table entry, message, new
# place). The low weeks' message moves to free space at the new place (written in every week,
# week 4 included, so the bank stays identical), the low weeks' entry points there, and the old
# place gets week 4's message. Then the bank is shared without hooks.
# - Item text ($8A:C4A3: pointer from $8D:E02E,X, bank $A3, read until $FF), entry 10: the
#   glove ("POWER GLOVE." in weeks 1-3, "TITAN'S MITT." in week 4); $A3 is empty from $8D8E.
MESSAGES = [(0x8DE042, 0xA383A0, 0xA38DA0)]


# Graphics blocks a DMA copies to VRAM, differing between weeks in a bank that is otherwise
# the same: (DMA setup `LDA #$bb18 : LDX #addr`, block, length, new place). Each low week's
# block moves to free space in a bank it keeps anyway, its DMA setup points there (the build
# rewrites the DMA bank as usual; the changed instruction is hooked), and the old place gets
# week 4's block.
# - The file menu's tiles ($A6:8328: $A6:9000, 4 KB, to VRAM $1000; the box frame differs in
#   weeks 1-3). $A5 is empty from $8000 to $DFFF in every week; each low week keeps its own
#   $A5 (the title tiles at $E000 differ), in free space of week 4's banks.
BLOCKS = [(0xA68328, 0xA69000, 0x1000, 0xA5D000)]


def _raw(week):
    r = open(f'{ROOT}/bszelda_ast{week}.smc', 'rb').read()
    return r[len(r) % 0x8000:]


def move_messages(rom, week):
    rom = bytearray(rom)
    r4, low = _raw(4), (rom if week != 4 else _raw(3))
    for entry, msg, new in MESSAGES:
        e, m, n = D.lorom_pc(entry), D.lorom_pc(msg), D.lorom_pc(new)
        assert r4[e:e + 2] == (msg & 0xFFFF).to_bytes(2, 'little'), f'message table at {entry:06X}'
        text = bytes(low[m:low.index(0xFF, m) + 1])
        text4 = bytes(r4[m:r4.index(0xFF, m) + 1])
        assert not any(rom[n - 16:n + len(text) + 16]), f'no room for the message at {new:06X}'
        rom[n:n + len(text)] = text
        if week != 4 and text != text4:
            assert len(text4) == len(text), f'message at {msg:06X}: lengths differ'
            rom[m:m + len(text4)] = text4
            rom[e:e + 2] = (new & 0xFFFF).to_bytes(2, 'little')
    for setup, block, size, new in BLOCKS:
        c, b, n = D.lorom_pc(setup), D.lorom_pc(block), D.lorom_pc(new)
        want = bytes([0xA9, 0x18, block >> 16, 0xA2]) + (block & 0xFFFF).to_bytes(2, 'little')
        assert r4[c:c + 6] == want, f'DMA setup at {setup:06X}'
        if week == 4 or rom[b:b + size] == r4[b:b + size]:
            continue
        assert rom[c:c + 6] == want, f'week {week}: DMA setup at {setup:06X}'
        assert not any(rom[n - 16:n + size + 16]), f'week {week}: no room for the block at {new:06X}'
        rom[n:n + size] = rom[b:b + size]
        rom[b:b + size] = r4[b:b + size]
        rom[c + 2] = new >> 16
        rom[c + 4:c + 6] = (new & 0xFFFF).to_bytes(2, 'little')
    return bytes(rom)


# Tables that differ between weeks in a bank that otherwise differs only in code (which hooks
# handle), read only by the listed instructions: (week, reference week, readers, table, length,
# new place, own, fill). The week's table moves to the new place, its readers point there, and
# the old place gets the reference week's bytes, so the bank can be shared with the reference
# week's copy. own: the new place is in a bank the week keeps, written in that week only;
# otherwise it is in the shared bank and written in every week whose bytes there are unlogged
# fill, so the bank stays the same in all of them. fill: (start, end) ranges of unlogged fill in
# the week that take the reference week's bytes. Readers: ('long', instruction) reads the table
# with a long operand; ('dma', LDA #bank, ADC #address) sets up a DMA source. Applied only when
# the reference week is week 4 or placed earlier (tools/build_merged.py --weeks).
# - The world map's tilemap ($80:907F: DMA of $8A:9026 in weeks 3-4, $9028 in weeks 1-2, 4 KB in
#   32-byte rows; weeks differ in a few map areas). Each week's $A5 is free from $8000 to $CFFF.
# - The graphics sheet table ($8E:8000, 669 bytes: bank, high and low parts, read with abs,Y
#   operands from $8E's own code, DB = $8E). tools/gfxsheets.py rewrites each week's table where
#   it lies (W.tables). $8E is unlogged $FF fill with sparse bit flips from $F3F9 on.
# - The item text pointers ($8A:C4A3, LDA $8DE02E,X: 33 entries; entry 10 differs, see
#   MESSAGES).
TABLE_MOVES = [
    (3, 4, [('dma', 0x80907F, 0x8090AC)], 0x8A9026, 0x1000, 0xA5C000, True, []),
    (2, 1, [('dma', 0x80907F, 0x8090AC)], 0x8A9028, 0x1000, 0xA5C000, True, []),
    (3, 4, [('abs',)], 0x8E8000, 0x29D, 0x8EF420, False, []),
    (2, 1, [('abs',)], 0x8E8000, 0x29D, 0x8EF720, False, []),
    (3, 4, [('long', 0x8AC4A3)], 0x8DE02E, 0x42, 0x8DE090, False, []),
]


def move_tables(W4, lows):
    """Apply TABLE_MOVES to the weeks' ROMs (and their logs and instruction lists)."""
    by = {4: W4, **{W.week: W for W in lows}}
    order = [4] + [W.week for W in lows]
    for W in [W4] + lows:
        W.rom, W.cdl = bytearray(W.rom), bytearray(W.cdl)
        W.tables = {}                         # moved tables: old SNES address -> new
    moved = []
    for wk, ref, readers, table, size, new, own, fill in TABLE_MOVES:
        if wk not in by or ref not in by or order.index(ref) > order.index(wk):
            continue
        W, R = by[wk], by[ref]
        t, n = D.lorom_pc(table), D.lorom_pc(new)
        def fill_ok(X, a, b):
            return not any(X.cdl[a:b]) and sum(X.rom[i] in (0, 0xFF) for i in range(a, b)) * 16 >= (b - a) * 15
        at = {pc: k for k, (pc, *_) in enumerate(W.ins)}

        def reread(addr, value):
            p = D.lorom_pc(addr)
            k = at[p]
            pc, f, op, m, mode, ln, opd = W.ins[k]
            assert R.rom[p:p + ln] == W.rom[p:p + ln] or mode.startswith('imm'), f'{addr:06X}: readers differ'
            W.rom[p + 1:p + ln] = value.to_bytes(ln - 1, 'little')
            W.ins[k] = (pc, f, op, m, mode, ln, value)
            return opd

        for r in readers:
            if r[0] == 'abs':
                tb, lo16 = table >> 16, table & 0xFFFF
                for X in (W, R):
                    for pc, f, op, m, mode, ln, opd in X.ins:
                        if opd is None or m in ('JMP', 'JSR', 'JML', 'JSL') or mode.startswith(('imm', 'rel')):
                            continue
                        if mode.startswith('long'):
                            assert not (opd >> 16 & 0x7F == tb & 0x7F and lo16 <= opd & 0xFFFF < lo16 + size), \
                                f'week {X.week}: {D.lorom_snes(pc):06X} reads the table with a long operand'
                        elif mode.startswith('abs') and D.lorom_snes(pc) >> 16 & 0x7F == tb & 0x7F \
                                and lo16 <= opd < lo16 + size and X is W:
                            reread(D.lorom_snes(pc), (new & 0xFFFF) + opd - lo16)
                continue
            if r[0] == 'long':
                assert reread(r[1], new) == table, f'week {wk}: reader {r[1]:06X}'
            else:
                assert reread(r[1], new >> 16) == table >> 16, f'week {wk}: DMA bank {r[1]:06X}'
                assert reread(r[2], new & 0xFFFF) == table & 0xFFFF, f'week {wk}: DMA address {r[2]:06X}'
        data, flags = bytes(W.rom[t:t + size]), bytes(W.cdl[t:t + size])
        for X in ([W] if own else [W4] + lows):
            if X is W or X is R:
                assert fill_ok(X, n - 16, n + size + 16), f'week {X.week}: no room at {new:06X}'
            elif not fill_ok(X, n - 16, n + size + 16):
                continue
            X.rom[n:n + size] = data
            X.cdl[n:n + size] = bytes(f | D.DATA for f in flags)
        W.rom[t:t + size] = R.rom[t:t + size]
        for a, b in fill:
            a, b = D.lorom_pc(a), D.lorom_pc(b)
            assert fill_ok(W, a, b), f'week {wk}: {D.lorom_snes(a):06X} is not fill'
            W.rom[a:b] = R.rom[a:b]
        W.tables[table] = new
        moved.append(f'week {wk}: table ${table:06X} ({size} bytes) moved to ${new:06X}')
    for W in [W4] + lows:
        W.rom = bytes(W.rom)
    for m in moved:
        print(m)


# Intro sound effects: in week 1, the two slides after the beam of light play effects $35 and $39
# (slide bank $D5) and $27 and $2E (bank $D7, timed to the loop's 9th pass). Weeks 2-4 have the
# same banks with just those writes taken out of the slide program at $F000-$FFFF (the code
# reassembled around them); the effects sound the same with their sound data (same samples,
# pitches, envelopes and volumes in Mesen). Weeks 2-4 take week 1's program there, and its code
# flags from week 1's logs.
INTRO_SFX_BANKS = (0xD5, 0xD7)


def intro_sounds(rom, cdl, week):
    if week == 1:
        return rom
    if 'w1' not in _SLIDES:
        r1, c1 = D.load(paths.rom(1), paths.cdl(1))
        _SLIDES['w1'] = (PICTURES.apply(1, r1) if PICTURES else r1), c1
    r1, c1 = _SLIDES['w1']
    rom = bytearray(rom)
    for bank in INTRO_SFX_BANKS:
        o = (bank & 0x7F) * 0x8000
        assert rom[o:o + 0x7000] == r1[o:o + 0x7000], f'week {week}: slide bank ${bank:02X} differs outside its program'
        rom[o + 0x7000:o + 0x8000] = r1[o + 0x7000:o + 0x8000]
        cdl[o + 0x7000:o + 0x8000] = c1[o + 0x7000:o + 0x8000]
    return bytes(rom)


class Week:
    def __init__(self, week, low, k=0):
        self.week, self.low = week, low      # low: main game in $00-$3F, slideshow in $C0-$FF
        self.k = k                           # index among the low weeks (slideshow placement)
        self.shared = set()                  # LoROM banks n that use week 4's copy at $80+n
        self.windows = {}                    # low week: LoROM bank n -> window ($00-$3F) of its own copy
        self.alias = {}                      # low week: bank n -> window of another low week's identical copy
        self.place_all = False               # while building the scratch image: place every bank
        self.neutral = set()                 # routines (SNES addresses) callable in week 4's copy
        rom, cdl = D.load(paths.rom(week), paths.cdl(week))
        if PICTURES:                         # a picture build: the language's pictures (tools/pictures.py)
            rom = PICTURES.apply(week, rom)
            PICTURES.mark_code(rom, cdl)    # code it replaces whole (Conn's title routine)
        if DUB:                              # the MSU-1 dub, laid over the week (tools/msu.py)
            orig, rom = rom, DUB.apply(week, rom)
            cdl = bytearray(cdl)
            _, left, _ = DUB.mark_code(week, rom, orig, cdl)
        seeds = [(b * 0x8000 + 0x7000, D.MF | D.XF) for b in range(0x40, 0x80)
                 if rom[b * 0x8000 + 0x7000:b * 0x8000 + 0x7003] == SIG]
        if week == 4:
            seeds.append((D.lorom_pc(0xA48820), D.MF | D.XF))
        seeds += [(D.lorom_pc(a), f) for a, f in SEEDS.items()]
        rom = move_messages(rom, week)
        rom = intro_sounds(rom, cdl, week)
        self.rom = rom
        if not (week == 4 and os.environ.get('NO_TRANSPLANT4')):
            transplant_slide_code(rom, cdl, week)
        self.cdl, added = E.extend(rom, cdl, seeds)
        self.ins = list(D.sweep(rom, self.cdl))
        print(f'week {week}: {len(self.ins)} instructions ({added} code bytes found statically)')

    def slide_bank(self, n):
        """CPU bank of slideshow bank $40+n's lower half. Week 4: $40+n. Low weeks: programs
        live only in odd banks ($F000 of P), so the first low week takes $C0+n, the second
        $C0+(n^1) and the third $40+(n^1): their program areas ($7000-$7FFF) never meet."""
        if not self.low:
            return 0x40 | n
        return (0xC0 | n, 0xC0 | (n ^ 1), 0x40 | (n ^ 1))[self.k]

    def window(self, n):
        """Window of main-game bank n for a low week, or None (week 4's copy serves it)."""
        if n in self.shared:
            return None
        if n in self.windows:
            return self.windows[n]
        return self.alias.get(n)

    # where LoROM file offset pc lands in the 8 MB image
    def file_offset(self, pc):
        bank, off = pc >> 15, pc & 0x7FFF
        if bank < 0x40:
            if not self.low:
                return bank * 0x10000 + 0x8000 + off
            if self.place_all:                   # scratch image: every bank at its own number
                return 0x400000 + bank * 0x10000 + 0x8000 + off
            if bank not in self.windows:
                return None                      # week 4's or another low week's copy serves it
            w = self.windows[bank]
            if w >= 0x80:                        # overlaid into one of week 4's banks
                return (w & 0x3F) * 0x10000 + 0x8000 + off
            return 0x400000 + w * 0x10000 + 0x8000 + off
        t = self.slide_bank(bank - 0x40)
        return (0 if t >= 0xC0 else 0x400000) + (t & 0x3F) * 0x10000 + off

    def image_offset(self, pc):
        """Where LoROM file offset pc of this week's ROM is read from in the 8 MB image: its own
        copy, an earlier low week's (alias or hooked copy), or week 4's (shared)."""
        o = self.file_offset(pc)
        if o is not None or not self.low:
            return o
        n, off = pc >> 15, pc & 0x7FFF
        if n in self.alias:
            w = self.alias[n]
            return (w & 0x3F) * 0x10000 + 0x8000 + off if w >= 0x80 else 0x400000 + w * 0x10000 + 0x8000 + off
        if n in self.shared:
            return n * 0x10000 + 0x8000 + off
        return None

    # new CPU address for an old ROM address, or None if it doesn't move
    def address(self, a):
        bank, off = a >> 16, a & 0xFFFF
        if off < 0x8000:
            return sram_addr(a) if 0x70 <= bank <= 0x7D else None
        if bank in (0x7E, 0x7F):
            return None
        n = bank & 0x3F
        if 0x40 <= bank <= 0x7D or bank >= 0xC0:                 # slideshow
            return self.slide_bank(n) << 16 | (off - 0x8000)
        w = self.window(n) if self.low else None
        if w is None:
            return (0x80 | n) << 16 | off                         # main game: week 4's copy
        return w << 16 | off                                      # main game: a low-week copy

    def bank(self, b):
        """New value for a bank number used on its own (pointer bank byte, data bank, DMA).
        Week 4 moves its low-mirror banks $01-$3F up to $81-$BF: the same ROM in LoROM, but in
        the merged image $00-$3F show another week (e.g. the world map at $8E:9419 loads its
        Mode 7 data through [$00] with bank $21)."""
        n = b & 0x3F
        if 0x40 <= b <= 0x7D or b >= 0xC0:
            return self.slide_bank(n)
        if self.low and (0x80 <= b <= 0xBF or b <= 0x3F):
            w = self.window(n)
            return (0x80 | n) if w is None else w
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
    # Scratch bytes ($00-$0F) count only in the ROM bank where they were seen holding a bank:
    # the MSU-1 dub's video code keeps a DMA source bank in $000A, which the HUD uses as a
    # pointer's low byte ($8A:E80B LDA #$C2 : STA $0A).
    bankvars, scratch = set(), {}

    def is_bankvar(v, pc):
        return v in bankvars or pc >> 15 in scratch.get(v, ())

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
                if modej in ('abs', 'dp') and oj is not None and oj < 0x10:
                    scratch.setdefault(oj, set()).add(pc >> 15)
                elif modej in ('abs', 'dp') and oj is not None and oj < 0x2000 and oj not in sinks:
                    bankvars.add(oj)
                elif modej == 'long' and oj is not None and oj >> 16 in (0x7E, 0x7F) and oj & 0xFFFF < 0x2000:
                    bankvars.add(oj & 0xFFFF)
                break
            if mj in flow:
                break
    def slide_bank_near(k, v):
        """A slideshow bank ($C0 and up) loaded and stored to v within a few instructions of k."""
        for i in range(max(0, k - 4), min(k + 4, len(ins))):
            if ins[i][3] == 'LDA' and ins[i][4] in ('imm8', 'immM') and (ins[i][6] & 0xFF) >= 0xC0:
                if any(ins[t][3] == 'STA' and ins[t][4] in ('dp', 'abs') and ins[t][6] == v
                       for t in range(i + 1, min(i + 4, len(ins)))):
                    return True
        return False

    if bankvars:
        print(f'  week {W.week} bank variables in RAM: ' + ' '.join(f'${v:04X}' for v in sorted(bankvars)))
    for v in sorted(scratch):
        print(f'  week {W.week} bank variable ${v:04X} in ' + ' '.join(f'${D.lorom_snes(b << 15) >> 16:02X}' for b in sorted(scratch[v])))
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
                    if intro and wide and operand >= 0x8000 and is_bankvar(o2 - 1, pc) \
                            and slide_bank_near(k, o2 - 1):
                        # an address in a slideshow bank passed next to its bank variable (the
                        # MSU-1 dub's video: LDX #$F286 : LDA #$C1 : STX $0B : STA $0A, then a
                        # routine copies $0A-$0C to a DMA source): moved with its bank
                        put(pc, length, operand - 0x8000); note('slideshow pointer')
                        break
                    if is_bankvar(o2, pc) and mode2 in ('dp', 'abs'):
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
            if is_bankvar(operand, pc) or (mode == 'abs' and 0x4300 <= operand < 0x4380 and operand & 0xF == 4):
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
            # Table entries move only if they are main-game banks. Values that look like
            # slideshow banks ($C0-$FF) were all something else when checked: an unused entry
            # ($80:95AA), the middle byte of a RAM pointer misread as a bank ($8C:D1CF: $7E:F418),
            # end markers ($9F:8383). With the first low week those mapped to themselves; later
            # low weeks place their slideshow elsewhere and would change them.
            if not 0x80 <= v <= 0xBF:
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
    operand_at = set()                  # ROM offsets that instructions address in their own bank
    for pc, f, op, m, mode, length, o in ins:
        if o is not None and mode in ('abs', 'absx', 'absy', 'absxi', 'absi') and o >= 0x8000:
            operand_at.add((pc & ~0x7FFF) | (o & 0x7FFF))
    for pc, f, op, m, mode, length, operand in ins:
        if m != 'JSL' or mode != 'long' or (operand | 0x800000) != 0x80881C:
            continue
        pos, bank = [], pc >> 15
        E._table(W.rom, W.cdl, pc + length, (bank + 1) * 0x8000, 3, 0, bank, starts, D.MF | D.XF, pos)
        # the table ends where other data begins: an address some instruction reads (week 1's
        # $8A:A12F table is followed by the jump table that JMP ($A14A,X) uses, whose first bytes
        # 5C A1 17 looked like one more entry, $17:A15C)
        for i, q in enumerate(pos):
            if any(x in operand_at for x in range(q, q + 3)):
                pos = pos[:i]
                break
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
            # a constant that could be a bank number, stored (an AND mask isn't: $80:881C's
            # AND #$00FF : STA $03)
            if mode in ('imm8', 'immM', 'immX') and o is not None and m != 'AND':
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


def hook_bank(n, BW, lows, imgb, imgs, out, free):
    """Hook every difference between the base week BW's rewritten copy of LoROM bank n (imgb)
    and those of the low weeks in lows (imgs: week -> rewritten LoROM image) into BW's copy in
    out: one stub per difference region, with a variant for BW (the stub's default) and for
    each of those weeks. BW is week 4 (its copy at $80+n) or a low week that owns bank n (its
    window); for a low base, stubs that must stay in the bank come from BW.free.
    Returns (hooks, reason, weeks): reason is None on success, else weeks are the low weeks
    whose differences caused the failure (drop them from this bank and try again)."""
    lo, hi = n * 0x8000, (n + 1) * 0x8000
    img4 = imgb
    cpu = (lambda q: BW.address(D.lorom_snes(q))) if BW.low else D.lorom_snes
    # Code only the base week has, where another week has unlogged fill that it never runs
    # (week 4's added routine at $A4:F100, reached from its own $82, sits in empty space in
    # weeks 1 and 2): that week takes the base's bytes there, so it needs no variant. A run
    # counts when the week's bytes around it (32 on each side) are unlogged $00 or $FF.
    imgs = dict(imgs)
    for W in lows:
        img, r, c = imgs[W.week], W.rom, W.cdl
        q, changed = lo, None
        while q < hi:
            if not (BW.cdl[q] & D.CODE and img[q] != img4[q] and not c[q] and r[q] in (0, 0xFF)):
                q += 1
                continue
            e = q
            while e < hi and BW.cdl[e] & D.CODE and not c[e] and r[e] == r[q]:
                e += 1
            a0, b0 = max(lo, q - 32), min(hi, e + 32)
            if all(not c[x] and r[x] == r[q] for x in range(a0, b0)):
                changed = changed or bytearray(img)
                changed[q:e] = img4[q:e]
            q = e
        if changed:
            imgs[W.week] = changed
    weeks = [(BW.week, BW, imgb)] + [(W.week, W, imgs[W.week]) for W in lows]
    differs = {W.week: {i for i in range(lo, hi) if img4[i] != imgs[W.week][i]} for W in lows}
    diff = sorted(set().union(*differs.values()))

    def who(p):
        return {w for w, d in differs.items() if p in d} or {W.week for W in lows}
    # Instruction starts in each week, borrowing another week's logged instructions where one
    # week never ran that code and holds the same opcode byte there.
    flags = {w: bytearray(W.cdl[lo:hi]) for w, W, _ in weeks}
    for w, W, img in weeks:
        for w2, W2, img2 in weeks:
            if w2 == w:
                continue
            own, other = flags[w], W2.cdl[lo:hi]
            for q in range(0x8000):
                if other[q] & D.CODE and not own[q] & D.CODE and img[lo + q] == img2[lo + q]:
                    own[q] |= other[q] & (D.CODE | D.MF | D.XF)

    def starts_of(img, fl):
        st, q = {}, 0
        while q < 0x8000:
            f = fl[q]
            if not f & D.CODE:
                q += 1
                continue
            op, m, mode, length, operand = D.decode(img, lo + q, f)
            st[lo + q] = (lo + q, f, op, m, mode, length, operand)
            q += length
        return st
    starts = {w: starts_of(img, flags[w]) for w, W, img in weeks}
    both = sorted(set.intersection(*[set(st) for st in starts.values()]))
    import bisect

    UNCOND = ('JML', 'JMP', 'BRA', 'BRL', 'RTS', 'RTL', 'RTI')
    keys = {w: sorted(st) for w, st in starts.items()}

    def walk(w, a, limit):
        """Instruction boundaries reached from a by following one week's instruction chain.
        Bytes after an unconditional jump up to the next known instruction are filler (week 4's
        restoration-patch JMLs leave a few never-run bytes behind, e.g. $87:AEAB)."""
        st, ks = starts[w], keys[w]
        seen, q = set(), a
        while q <= limit:
            seen.add(q)
            x = st.get(q)
            if x is None:
                break
            q += x[5]
            if x[3] in UNCOND and q not in st:
                k = bisect.bisect_left(ks, q)
                if k < len(ks) and ks[k] - q <= 8:
                    q = ks[k]
        seen.add(q)
        return seen

    anyflags = bytearray(0x8000)
    for w, W, _ in weeks:
        c = W.cdl[lo:hi]
        for q in range(0x8000):
            anyflags[q] |= c[q]

    def in_bank(a, b):
        """Does [a, b) hold a JSR/JMP to an absolute address in any week? Its stub must then
        sit in the same bank, which often has no free space."""
        for w, _, _ in weeks:
            q = a
            while q < b:
                x = starts[w].get(q)
                if x is None:
                    break
                if x[3] in ('JSR', 'JMP') and x[4] in ('abs', 'absxi', 'absi'):
                    return True
                q += x[5]
        return False

    def region_for(p):
        """A hook range [a, b) covering byte p: whole instructions in every week, at least 4
        bytes, with no branch target after its first byte. Tries nearby starts, and prefers a
        range without an in-bank JSR/JMP ($81:9B91 STA $B9 : LDA #ptr, not LDA #ptr : JSR)."""
        k = bisect.bisect_right(both, p) - 1
        found = []
        for a in [both[j] for j in range(k, max(k - 6, -1), -1)]:
            if p - a > 24:
                break
            ends = sorted(set.intersection(*[walk(w, a, p + 32) for w, _, _ in weeks]))
            for b in ends:
                if b <= p or b - a < 4:
                    continue
                if any(anyflags[q - lo] & (D.JUMP | D.SUB) for q in range(a + 1, b)):
                    break
                found.append((a, b))
                break
        return next((r for r in found if not in_bank(*r)), found[0] if found else None)

    imgs_all = [img for _, _, img in weeks]
    tables = []

    def stretch_fill(p):
        """p lies in a stretch that no week logs and that is fill in every copy: at least 512
        bytes, 85% $00/$FF ($86:F254-FFFF, $FF then $00 with flipped bits); or the bank's tail
        after an unconditional exit in every week, 70% $00/$FF ($85:FFC2, after an RTL)."""
        if anyflags[p - lo]:
            return False
        a0 = p
        while a0 > lo and not anyflags[a0 - 1 - lo]:
            a0 -= 1
        b0 = p
        while b0 < hi and not anyflags[b0 - lo]:
            b0 += 1
        if b0 - a0 >= 512:
            need = 0.85
        elif b0 == hi and a0 > lo:
            need = 0.70
            for w, W, img in weeks:           # the code before it ends with an exit
                st = starts[w]
                x = next((st[q] for q in range(a0 - 1, max(lo, a0 - 5) - 1, -1) if q in st), None)
                if x is None or x[0] + x[5] != a0 or x[3] not in UNCOND:
                    return False
        else:
            return False
        return all(sum(v in (0, 0xFF) for v in img[a0:b0]) >= need * (b0 - a0) for img in imgs_all)

    def noise(p):
        """A difference in empty fill that no week reads: the 8 bytes on each side of p
        unlogged in all weeks, and of the unlogged bytes among the 64 around p at least 48
        (three quarters) $00, or $FF, in every copy. The BS dumps carry sparse bit flips in such
        fill (e.g. $88:F860: 08/02 in week 1, 10/04/01 in week 4), often right after a
        routine's last instruction. The shared copy keeps week 4's bytes."""
        if stretch_fill(p):
            return True
        if any(anyflags[q - lo] for q in range(max(lo, p - 8), min(hi, p + 9))):
            return False
        w0 = max(lo, min(p - 32, hi - 64))    # 64 bytes, kept inside the bank ($81:FFF4)
        qs = [q for q in range(w0, w0 + 64) if not anyflags[q - lo]]
        if len(qs) < 32:
            return False
        return all(max(sum(img[q] == 0 for q in qs), sum(img[q] == 0xFF for q in qs)) >= len(qs) * 3 // 4
                   for img in imgs_all)

    def unlogged_call(p):
        """Start of an unlogged JSL/JML whose operand holds p, if it is the same instruction in
        every week except for its target (calls into code whose layout differs between weeks).
        Such an instruction is exactly the 4 bytes a hook needs."""
        for j in range(p - 3, p):
            if j < lo or j + 4 > hi:
                continue
            if any(anyflags[q - lo] for q in range(j, j + 4)):
                continue
            ops = {img[j] for img in imgs_all}
            if len(ops) == 1 and ops.pop() in (0x22, 0x5C):
                return j
        return None

    READS = ('LDA', 'LDX', 'LDY', 'CMP', 'CPX', 'CPY', 'ADC', 'SBC', 'AND', 'ORA', 'EOR', 'BIT')

    def same_table(p):
        """(start, length) of a logged long-addressed read whose operand holds p, if the weeks
        differ only in where the table sits and every week's table holds the same bytes, so
        the base week's instruction serves all of them without a hook. Example: the sine table
        read 16 times a frame by the week 2 boss's orbiting fireballs ($9E:898B, LDA $84xxxx,X)
        sits at a different offset of $84 in each week. An unindexed read compares the bytes
        read. An indexed one compares all an 8-bit X can reach; with a 16-bit X, 512 bytes or
        the longest run any week logged as data from the table's start, whichever is longer.
        (The logs alone aren't enough: a table read at a few logged indices can differ past
        them, e.g. $8A:B9BD matches for only $43 bytes.)"""
        k = bisect.bisect_right(both, p) - 1
        if k < 0:
            return None
        j = both[k]
        xs = [starts[w].get(j) for w, _, _ in weeks]
        if any(x is None or x[3] not in READS or x[4] not in ('long', 'longx') for x in xs):
            return None
        if len({img[j] for img in imgs_all}) != 1 or not j < p < j + xs[0][5]:
            return None
        targets = []
        for (w, W, _), x in zip(weeks, xs):
            t = int.from_bytes(W.rom[j + 1:j + 4], 'little')
            if (t & 0xFFFF) < 0x8000 or (t >> 16) & 0x7F in range(0x70, 0x80) or (t >> 16) & 0x7F >= 0x40:
                return None
            targets.append((W, D.lorom_pc(t)))
        size = 1 if xs[0][3] in ('LDX', 'LDY', 'CPX', 'CPY') and xs[0][1] & D.XF or xs[0][1] & D.MF else 2
        if xs[0][4] == 'long':
            span = size
        elif all(x[1] & D.XF for x in xs):
            span = 0xFF + size                # every 8-bit index
        else:
            span = 0x1FF + size               # a 16-bit index: at least 512 bytes, and all that is logged
            for W, q in targets:
                r = 0
                while q + r < len(W.cdl) and W.cdl[q + r] & D.DATA:
                    r += 1
                span = max(span, r)
        ref = targets[0][0].rom[targets[0][1]:targets[0][1] + span]
        if any(W.rom[q:q + span] != ref for W, q in targets[1:]):
            return None
        return j, xs[0][5]

    base_img = imgb

    def exit_region(p):
        """When the weeks part ways at p with no common instruction boundary after it
        ($A6:8F2F: week 4 SEP #$30 : LDA $7EF0B5 ..., weeks 1-3 JML $B3F000): hook the
        identical instructions [a, b) just before (b = p's instruction), let the base week's
        variant return to b, and give each week that differs a variant running on from b
        through its first unconditional jump (end e), so it never comes back into the base
        copy. Needs: [a, b) safe as usual, and nothing entering such a week's [b, e).
        Returns (a, b, {week: e}) or None."""
        k = bisect.bisect_right(both, p) - 1
        if k < 0:
            return None
        b = both[k]
        ext = {}
        for w, W, img in weeks[1:]:
            st = starts[w]
            seen, todo, inner = set(), [b], set()
            while todo:
                q = todo.pop()
                if q in seen:
                    continue
                x = st.get(q)
                if x is None or q - b > 160:
                    return None
                seen.add(q)
                m, mode = x[3], x[4]
                if mode in ('rel8', 'rel16'):
                    t = H._rel_target(D.lorom_snes(q), x[5], x[6])
                    t = lo + (t & 0x7FFF)
                    if not b <= t < b + 160:
                        return None           # a branch out of the week's own code
                    inner.add(t); todo.append(t)
                    if m in ('BRA', 'BRL'):
                        continue
                elif m in ('RTS', 'RTL'):
                    continue
                elif m == 'JML' or m == 'JMP' and mode == 'long':
                    if x[6] >> 16 == cpu(lo) >> 16:
                        return None           # into the hooked copy: the base week's bytes
                    continue
                elif m in ('JMP', 'RTI', 'BRK', 'COP', 'STP'):
                    return None
                todo.append(q + x[5])
            q = max(r + st[r][5] for r in seen)
            if not inner <= seen:
                return None
            if all(img[r] == base_img[r] for r in range(b, q)):
                continue                      # same code as the base up to its exit
            if any(W.cdl[r] & D.SUB for r in range(b, q)):
                return None                   # called from elsewhere
            for r, y in st.items():           # nothing outside branches or jumps into it
                if b <= r < q or y[6] is None:
                    continue
                if y[4] in ('rel8', 'rel16'):
                    t = lo + (H._rel_target(D.lorom_snes(r), y[5], y[6]) & 0x7FFF)
                elif y[3] in ('JSR', 'JMP') and y[4] == 'abs':
                    t = lo + (y[6] & 0x7FFF)
                else:
                    continue
                if b < t < q:
                    return None
            ext[w] = q
        if not ext:
            return None
        for j in range(k - 1, max(k - 12, -1), -1):
            a = both[j]
            if b - a > 24:
                break
            if b - a < 4:
                continue
            if any(anyflags[q - lo] & (D.JUMP | D.SUB) for q in range(a + 1, b + 1)):
                break                         # (b itself: an entry there would skip the stub)
            if all(b in walk(w, a, b) for w, _, _ in weeks):
                return a, b, ext
        return None

    def filler(q):
        """q differs only in weeks that never run it (bytes after their unconditional exit)."""
        return all(not flags[w][q - lo] & D.CODE for w, W, img in weeks[1:] if img[q] != base_img[q])

    def plan(force):
        """Hook ranges for every difference, or (None, (p, reason, weeks)). force: differences
        where a routine-tail exit range (exit_region) is tried first."""
        regions, i = [], 0
        while i < len(diff):
            p = diff[i]
            if not anyflags[p - lo] & D.CODE and unlogged_call(p) is None and noise(p):
                i += 1
                continue
            t = same_table(p) if anyflags[p - lo] & D.CODE else None
            if t is not None:
                tables.append(cpu(t[0]))
                while i < len(diff) and diff[i] < t[0] + t[1]:
                    i += 1
                continue
            j = None if anyflags[p - lo] & D.CODE else unlogged_call(p)
            if j is not None:
                for w, W, img in weeks:
                    op, m, mode, length, operand = D.decode(img, j, 0)
                    starts[w][j] = (j, D.CODE, op, m, mode, length, operand)
                while i < len(diff) and diff[i] < j + 4:
                    i += 1
                if regions and regions[-1][1] > j:
                    return None, (p, f'overlapping hooks at {D.lorom_snes(j):06X}', who(p))
                regions.append([j, j + 4])
                continue
            if not anyflags[p - lo] & D.CODE:
                # Data, or bytes no playthrough logged. DMA transfers (graphics) don't show in the
                # logs as reads, so unlogged differences count as data too: sprite graphics in $98
                # were shared this way and week 3 showed week 4's sprites.
                return None, (p, f'data differs at {D.lorom_snes(p):06X}', who(p))
            r = (exit_region(p) if p in force else None) or region_for(p)
            if r is None or len(r) == 3:
                r = r or exit_region(p)
                if r is None:
                    return None, (p, f'no safe hook range around {D.lorom_snes(p):06X}', who(p))
                a, b, ext = r
                if regions and regions[-1][1] > a:
                    return None, (p, f"overlapping hooks at {D.lorom_snes(a):06X} (exit range after {D.lorom_snes(regions[-1][0]):06X}-{D.lorom_snes(regions[-1][1]):06X})", who(p))
                e = min(ext.values())
                while i < len(diff) and (diff[i] < e or diff[i] < e + 64 and filler(diff[i])):
                    i += 1
                regions.append([a, b, ext])
                continue
            a, b = r
            while i < len(diff) and diff[i] < b:
                i += 1
            if regions and regions[-1][1] > a:
                # Neighbouring differences ($81:9B8E LDA #bank : STA $B9 : LDA #ptr): one range
                # for both, if it still ends on an instruction in every week and has no branch
                # target inside.
                a0 = regions[-1][0]
                b = max(b, regions[-1][1])
                if any(anyflags[q - lo] & (D.JUMP | D.SUB) for q in range(a0 + 1, b)) or \
                        any(b not in walk(w, a0, b) for w, _, _ in weeks):
                    return None, (p, f"overlapping hooks at {D.lorom_snes(a):06X}", who(p))
                if len(regions[-1]) > 2:
                    return None, (p, f"overlapping hooks at {D.lorom_snes(a):06X} (merge with {D.lorom_snes(regions[-1][0]):06X}-{D.lorom_snes(regions[-1][1]):06X} to {D.lorom_snes(b):06X})", who(p))
                regions[-1][1] = b
                while i < len(diff) and diff[i] < b:
                    i += 1
                continue
            regions.append([a, b])
        return regions, None

    # Shifted code ($A4:8CBB: 28 bytes inserted in week 4, the rest of the routine moved) can
    # line up instruction boundaries by chance, so small ranges get chosen piece by piece until
    # one meets a branch target. On such a failure, retry with an exit range forced at the start
    # of that run of differences.
    force = set()
    for _ in range(8):
        tables.clear()
        regions, err = plan(force)
        if regions is not None:
            break
        p, why, wks = err
        k = diff.index(p) if p in diff else bisect.bisect_left(diff, p)
        while k > 0 and diff[k] - diff[k - 1] <= 8:
            k -= 1
        if diff[k] in force or not ('overlapping' in why or 'no safe' in why):
            return 0, why, wks
        force.add(diff[k])
    else:
        return 0, why, wks
    hooks = 0
    for reg in regions:
        a, b = reg[0], reg[1]
        ext = reg[2] if len(reg) > 2 else {}
        variants = {}
        for wk, W, img in weeks:
            code, q = [], a
            while q < ext.get(wk, b):
                x = starts[wk].get(q)
                if x is None and code and code[-1][2] in UNCOND:
                    break                     # filler after an unconditional jump: never runs
                if x is None:
                    return 0, f'week {wk}: no instruction at {D.lorom_snes(q):06X}', ({wk} if wk != BW.week else who(a))
                op, m, mode, length, operand = x[2], x[3], x[4], x[5], x[6]
                code.append((cpu(q), bytes(img[q:q + length]), m, mode, length, operand))
                q += length
            variants[wk] = code
        same_bank = any(m in ('JSR', 'JMP') and mode in ('abs', 'absxi', 'absi') or m in ('RTS', 'PHK')
                        for c in variants.values() for _, _, m, mode, _, _ in c)
        # sized from a trial relocation (in the hook's own bank): relocated branches grow
        trial = [H.relocate(c, c[0][0], cpu(a)) for c in variants.values()]
        size = 40 + sum((len(t) if t is not None else sum(len(r) + 4 for _, r, *_ in c)) + 4
                        for t, c in zip(trial, variants.values()))
        if BW.low and same_bank:
            fs = BW.free
            spc = fs.alloc(size, n)
            stub_snes = None if spc is None else BW.address(D.lorom_snes(spc))
        else:
            fs = free
            spc = free.alloc(size, None if BW.low else (n if same_bank else None))
            if spc is None and not BW.low:
                spc = free.alloc(size, n)
            stub_snes = None if spc is None else D.lorom_snes(spc)
        if spc is None:
            return 0, f'no free space for hook at {D.lorom_snes(a):06X}', {W.week for W in lows}
        rel = {}
        for wk, code in variants.items():
            r = H.relocate(code, code[0][0], stub_snes)
            if r is None:
                return 0, f'week {wk}: instructions at {D.lorom_snes(a):06X} cannot move', ({wk} if wk != BW.week else who(a))
            rel[wk] = r
        stub = H.stub_bytes(rel, cpu(b), stub_snes, default=BW.week)
        if stub is None or len(stub) > size:
            return 0, f'stub too large at {D.lorom_snes(a):06X}', {W.week for W in lows}
        so = fs.file_offset(spc)
        out[so:so + len(stub)] = stub
        o = BW.file_offset(a)
        out[o:o + 4] = b'\x5c' + stub_snes.to_bytes(3, 'little')
        out[o + 4:o + (b - a)] = b'\xea' * (b - a - 4)
        hooks += 1
    if tables:
        print(f'  bank ${n:02X}: same table, no hook: ' + ' '.join(f'{a:06X}' for a in tables))
    return hooks, None, set()


FASTROM = True                                              # main --slow-rom turns it off
WITCH_MSG = 235                                             # weeks 1-3: the witch's line before the results
WITCH_LINE = "There's still a long way to go.\nCome back soon! Heeheehee."
QUICK = False                                               # main --quick-end
BOOT = None                                                 # main --boot: always start that week
OPTIONS = 0                                                 # main --options: a new file's options (testing)
PICTURES = None                                             # main --pictures: a pictures.Overlay
MSU = None                                                  # main --msu: 'spc' or 'dub' (tools/msu.py)
DUB = None                                                  # main --msu dub: an msu.Dub
STORE_WINDOWS = []                                          # windows the store went on in (build)
DROPPED = set(range(0x11, 0x17)) | set(range(0x2A, 0x30))   # moved out by gfxsheets.py and rooms.py


def joined(W, n):
    """True if a data stream may run from bank n into n+1: every one of the last 16 bytes of n
    and of the first 16 bytes of n+1 logged as read (the music at $99-$9A). A few bytes read at
    one end are usually a separate item (week 1's $8F ends with an 8-byte table; $90 starts a
    graphics sheet)."""
    end, nxt = n * 0x8000 + 0x7FF0, (n + 1) * 0x8000
    return all(W.cdl[q] & D.DATA for q in range(end, end + 0x10)) and \
        all(W.cdl[q] & D.DATA for q in range(nxt, nxt + 0x10))


FREE_TAIL, FREE_RUN, MARGIN = 512, 0x1000, 16   # overlays: free runs at a bank's end / inside it; margin
_used = {}


def used_mask(W, n):
    """Bytes of LoROM bank n that week W may use (1) or that are free for another bank (0).
    Free: unlogged runs of $00 (or $FF) at least FREE_TAIL long that reach the end of the bank,
    or at least FREE_RUN (4 KB) long anywhere, each shrunk by MARGIN at its ends. Shorter runs
    inside the bank stay used: they can be data that only DMA reads (DMA isn't logged), such as
    blank tiles."""
    key = (W.week, n)
    if key not in _used:
        lo, r, c = n * 0x8000, W.rom, W.cdl
        u = bytearray(b'\x01' * 0x8000)
        i = 0
        while i < 0x8000:
            v = r[lo + i]
            if c[lo + i] or v not in (0, 0xFF):
                i += 1
                continue
            j = i
            while j < 0x8000 and r[lo + j] == v and not c[lo + j]:
                j += 1
            if j - i >= FREE_RUN or (j == 0x8000 and j - i >= FREE_TAIL):
                a, b = (i + MARGIN if i else 0), (j if j == 0x8000 else j - MARGIN)
                u[a:b] = b'\x00' * (b - a)
            i = j
        _used[key] = bytes(u)
    return _used[key]


# Fast placement order (FastROM step 2): (week, bank) of the low weeks' own banks that run the
# most code, hottest first, measured from play (overworld walking, 2026-12-18; share of all
# instructions outside the frame wait). Week 1's $87, $8A, $8D and $8E also serve week 2.
# CPU banks $80-$FF run at FastROM speed; the windows ($00-$3F) are always slow. Each week's
# $80 (main loop, interrupt handlers, 23-27% of its instructions) comes first: it must go to
# one of week 4's banks ($80-$BF, which mirror the I/O registers and low RAM like the windows
# do), never to the slideshow area.
FAST_FIRST = [(3, 0x00), (1, 0x00), (2, 0x00), (1, 0x07), (1, 0x0A), (1, 0x0D), (1, 0x0E), (2, 0x02), (2, 0x09), (1, 0x02),
              (3, 0x02), (1, 0x1B), (2, 0x1B), (3, 0x1B), (1, 0x09), (3, 0x09), (1, 0x0C),
              (2, 0x0C), (3, 0x0C), (1, 0x0F), (2, 0x0F), (3, 0x0F)]

# Week 4's banks that its graphics sheets leave free once tools/gfxsheets.py moves them to the
# slideshow area (slide packing only): bank -> first free offset. The uncompressed sheets at
# $90:F000-$91:B7FF stay.
# Window 0 ($00:8000-$FFFF) keeps these bytes from week 4's $80: RTI, the JML stubs the vectors
# point at (tools/weekswitch.py aims them), the header and the vectors.
VECTORS = 0xFFA0

SHEETS_FREED = {0x11: 0x3800 + 0x40, 0x12: 0, 0x13: 0, 0x14: 0, 0x15: 0, 0x16: 0}


def allocate(W4, lows, pack=True):
    """Place the low weeks' own banks. A physical bank (a window $00-$3F, or one of week 4's
    banks $80-$BF) can hold several banks whose used bytes (used_mask) don't meet: each keeps
    its own addresses, so only its bank number changes. Week 4's banks come first (their
    unused space is large and they run fast); week 4's $AA is reserved (rooms.py extends the
    room dictionary in it). Window 0 keeps $FFA0-$FFFF (the vector stubs, header and vectors,
    written by build) and takes other weeks' banks below that. Banks
    in FAST_FIRST are placed before all others, then each week's in placement order, largest
    first. Runs of banks that a data stream crosses go to consecutive physical banks. Banks
    identical to an earlier low week's own copy (W.alias_cand) use that copy, and banks close
    to one (W.lowhook_cand) use it with hooks. Sets W.windows (bank -> physical CPU bank) and
    W.occ (physical bank -> occupancy), returns the number of windows used."""
    occ = {0x80 | m: bytearray(used_mask(W4, m)) for m in range(0x40)}
    for m in list(range(0x11, 0x17)) + list(range(0x2A, 0x30)):
        occ[0x80 | m] = bytearray(b'\x01' * 0x8000)   # week 4's graphics sheets and rooms: other weeks use them
        if pack and m in SHEETS_FREED:
            occ[0x80 | m][SHEETS_FREED[m]:] = bytes(0x8000 - SHEETS_FREED[m])
    first = {0x00: None}                       # window -> (week, bank) copied whole
    occ[0x00] = bytearray(0x8000)
    occ[0x00][VECTORS - 0x8000:] = b'\x01' * (0x10000 - VECTORS)
    empty = {}                                 # fill byte -> physical bank serving empty banks
    slots = [0x80 | m for m in range(0x40)] + list(range(0x00, 0x80 if os.environ.get('OVERFLOW') else 0x40))
    for W in lows:
        W.windows, W.alias, W.lowhooked = {}, {}, {}

    def put(W, n, slot):
        u = used_mask(W, n)
        if slot not in occ:
            occ[slot] = bytearray(0x8000)
            first[slot] = (W.week, n)
        o = occ[slot]
        for i in range(0x8000):
            if u[i]:
                o[i] = 1
        W.windows[n] = slot

    def fits(W, n, slot):
        if slot not in occ:
            return True
        o, u = occ[slot], used_mask(W, n)
        return not any(a and b for a, b in zip(o, u))

    todo, later = [], []                       # (W, run) to place; (W, n, src, hooked) to point at src's copy
    for k, W in enumerate(lows):
        mode = {}                              # bank -> (src, hooked) using an earlier week's copy, or None: own
        for n in range(0x40):
            if n in W.shared:
                continue
            mode[n] = None
            src = W.alias_cand.get(n)
            if src is not None and n in src.ownset:
                mode[n] = (src, False)
                continue
            src = W.lowhook_cand.get(n)
            if src is not None and n in src.ownset:
                mode[n] = (src, True)              # src's copy, with hooks for W's differences
        # a stream crossing n -> n+1 needs both in one copy: where one side would use an
        # earlier week's copy and the other its own (or another week's), the week keeps both
        # (Darkshade's title data runs from $B0 into $B1; week 1's $B0 equals week 3's)
        while True:
            fix = [n for n in range(0x3F) if n in mode and n + 1 in mode and joined(W, n)
                   and (mode[n] is None) != (mode[n + 1] is None)
                   or n in mode and n + 1 in mode and joined(W, n) and mode[n] and mode[n + 1]
                   and mode[n][0] is not mode[n + 1][0]]
            if not fix:
                break
            for n in fix:
                mode[n] = mode[n + 1] = None
        own = []
        for n, md in mode.items():
            if md is None:
                own.append(n)
            else:
                later.append((W, n) + md)
        W.ownset = set(own)
        runs = []
        for n in own:
            if runs and runs[-1][-1] == n - 1 and joined(W, n - 1):
                runs[-1].append(n)
            else:
                runs.append([n])
        # banks with nothing used (week 3's $B4-$B7: zeros, never read; week 4 has data there):
        # one physical bank of the same fill, kept whole, serves them all
        for run in [r for r in runs if len(r) == 1 and not any(used_mask(W, r[0]))]:
            n = run[0]
            fill = W.rom[n * 0x8000 + 0x7FFF]
            if fill not in empty:
                cand = [m for m in range(0x40) if 0x80 | m in occ and not any(occ[0x80 | m])
                        and W4.rom[m * 0x8000:(m + 1) * 0x8000] == bytes([fill]) * 0x8000]
                if not cand:
                    continue
                empty[fill] = 0x80 | cand[-1]
                occ[empty[fill]][:] = b'\x01' * 0x8000
            W.windows[n] = empty[fill]
            runs.remove(run)
        todo += [(k, W, run) for run in runs]
    pri = {key: i for i, key in enumerate(FAST_FIRST)}
    todo.sort(key=lambda t: (min(pri.get((t[1].week, n), len(pri)) for n in t[2]), t[0],
                             -sum(sum(used_mask(t[1], n)) for n in t[2])))
    for k, W, run in todo:
        for s0 in slots:
            if s0 + len(run) - 1 not in slots[slots.index(s0):slots.index(s0) + len(run)]:
                continue
            if all(fits(W, n, s0 + i) for i, n in enumerate(run)):
                break
        else:
            sys.exit(f'week {W.week}: no room for bank ${run[0] | 0x80:02X}' + (f' (+{len(run) - 1})' if len(run) > 1 else ''))
        for i, n in enumerate(run):
            put(W, n, s0 + i)
    for W, n, src, hooked in later:
        W.alias[n] = src.windows[n]
        if hooked:
            W.lowhooked[n] = src
    for W in lows:
        for n in range(0x3F):                 # a stream crossing n -> n+1 must find consecutive banks
            if joined(W, n) and W.window(n) is not None and W.window(n + 1) is not None \
                    and W.window(n + 1) != W.window(n) + 1:
                sys.exit(f'week {W.week}: a stream crosses ${n | 0x80:02X}-${n + 1 | 0x80:02X} but their '
                         f'banks ({W.window(n):02X}, {W.window(n + 1):02X}) are not consecutive')
    for W in lows:
        W.occ, W.first = occ, first
    return len([w for w in occ if w < 0x80])


LANG_SETUP = {}     # build() -> main(): the language read stub and the OPTIONS page's languages


def build(W4, lows, hooked, pack):
    """One attempt: week 4 in place, the low weeks in windows, sharing their identical banks
    and the banks in hooked {bank: set of low weeks}. Returns (out, failures, bad_alias,
    hooks, windows): failures {bank: (reason, weeks)}, bad_alias {(week, bank)}."""
    out = bytearray(b'\xff' * (0xC00000 if os.environ.get('OVERFLOW') else 0x800000))
    for W in lows:
        W.shared = W.identical | W.dropped | {n for n, ws in hooked.items() if W.week in ws}
        # a stream that runs from one bank into the next must find both in the same copy: where
        # one side is week 4's and the other the week's own, the week keeps its own of both
        while True:
            fix = {m for n in range(0x3F) if joined(W, n) and (n in W.shared) != (n + 1 in W.shared)
                   for m in (n, n + 1) if m in W.shared and m not in W.dropped}
            if not fix:
                break
            for m in sorted(fix):
                print(f'  week {W.week}: ${m | 0x80:02X} kept own (a stream crosses into or out of it)')
            W.shared -= fix
    nwin = allocate(W4, lows, pack)
    for W in lows:
        W.neutral = set() if os.environ.get('NO_NEUTRAL') else neutral_routines(W4, W, W.shared)
        print(f'week {W.week}: {len(W.neutral)} routines callable in week 4\'s copy')
    for W in [W4] + lows:
        W.sram_db = []
    W4.place_all = False
    for n in range(0x80):
        o = W4.file_offset(n * 0x8000)
        out[o:o + 0x8000] = W4.rom[n * 0x8000:(n + 1) * 0x8000]
    counts = {}
    patch(W4, out, counts)
    print(f'week 4: ' + ', '.join(f'{k} {v}' for k, v in counts.items()))
    img4 = lorom_view(out, W4)               # before any hook stub lands in week 4's free space
    imgs, scratches, bad_alias = {}, {}, set()
    for W in lows:
        # rewrite every bank into a scratch image (each bank at its own number), then take
        # what the week needs
        scratch = bytearray(b'\xff' * 0x800000)
        W.place_all = True
        for n in range(0x80):
            o = W.file_offset(n * 0x8000)
            scratch[o:o + 0x8000] = W.rom[n * 0x8000:(n + 1) * 0x8000]
        counts = {}
        patch(W, scratch, counts)
        print(f'week {W.week}: ' + ', '.join(f'{k} {v}' for k, v in counts.items()))
        imgs[W.week] = lorom_view(scratch, W)
        W.place_all = False
        scratches[W.week] = scratch
        # an alias holds only if both weeks' rewritten copies are the same bytes
        for n, w in W.alias.items():
            if n in W.lowhooked:
                continue
            src = W.alias_cand[n]
            if imgs[src.week][n * 0x8000:(n + 1) * 0x8000] != imgs[W.week][n * 0x8000:(n + 1) * 0x8000]:
                bad_alias.add((W.week, n))
        for n, w in W.windows.items():         # in placement order: a window's first bank comes first
            so = 0x400000 + n * 0x10000 + 0x8000
            o = W.file_offset(n * 0x8000)
            if W.first.get(w) == (W.week, n):
                out[o:o + 0x8000] = scratch[so:so + 0x8000]      # whole bank, fill included
            else:
                u = used_mask(W, n)
                for i in range(0x8000):
                    if u[i]:
                        out[o + i] = scratch[so + i]
        for n in range(0x40, 0x80):
            o = W.file_offset(n * 0x8000)
            if not pack or W.k == 0:            # the first low week's slide banks are its own
                out[o:o + 0x8000] = scratch[o:o + 0x8000]
            elif W.rom[n * 0x8000 + 0x7000:n * 0x8000 + 0x7003] == SIG or DUB and n == DUB.VIDEO[0] >> 16 & 0x7F:
                out[o + 0x7000:o + 0x8000] = scratch[o + 0x7000:o + 0x8000]   # the program only
    out[0x400000 + VECTORS:0x410000] = W4.rom[VECTORS - 0x8000:0x8000]
    taken = {w for w in lows[0].occ if w < 0x40} if lows else set()
    for w in range(0x40):
        if w not in taken:                    # unused window: STP, so a stray jump halts at once
            o = 0x400000 + w * 0x10000 + 0x8000
            out[o:o + 0x8000] = b'\xdb' * 0x8000
    occ = lows[0].occ if lows else {}
    free = H.FreeSpace(W4.rom, W4.cdl, out, W4.file_offset, reserve=(0x2A,),   # $AA: room blocks (rooms.py)
                       occ=lambda b: occ.get(0x80 | b))
    failures, total = {}, 0
    for n in sorted(hooked):
        ws = [W for W in lows if W.week in hooked[n] and n in W.shared]
        if not ws:
            continue
        k, why, bad = hook_bank(n, W4, ws, img4, imgs, out, free)
        if why:
            failures[n] = (why, bad)
        else:
            total += k
            print(f'  ${n | 0x80:02X}: shared by week ' + ', '.join(str(W.week) for W in ws) + f' with {k} hooks')
    # hooks on a low week's copy: weeks that use an earlier low week's copy of bank n
    groups = {}
    for W in lows:
        for n, S in W.lowhooked.items():
            groups.setdefault((S.week, n), (S, []))[1].append(W)
    low_fail = set()
    for (sw, n), (S, ws) in sorted(groups.items()):
        if not hasattr(S, 'free'):
            S.free = H.FreeSpace(S.rom, S.cdl, out, S.file_offset, reserve=[b for b in range(0x40) if b not in S.windows],
                                 occ=lambda b, S=S: S.occ.get(S.windows[b]))
        k, why, bad = hook_bank(n, S, ws, imgs[sw], imgs, out, free)
        if why:
            print(f'  ${n | 0x80:02X}: not on week {sw}\'s copy for week ' + ', '.join(str(w) for w in sorted(bad)) + f' ({why})')
            low_fail |= {(w, n) for w in bad}
        else:
            total += k
            print(f'  ${n | 0x80:02X}: week {sw}\'s copy shared by week ' + ', '.join(str(W.week) for W in ws) + f' with {k} hooks')
    for W in lows:
        if hasattr(W, 'free'):
            del W.free
    for W in [W4] + lows:                    # after the hooks, so their stubs stay where they were
        keep_scratch(W, out, free)
    if FASTROM:
        import fastrom

        def alloc(size):
            spc = free.alloc(size)
            return free.file_offset(spc), D.lorom_snes(spc)
        st = fastrom.patch(out, alloc)
        print(f'FastROM back on after the intro slideshow: {len(st)} return(s), stub at '
              + ' '.join(f'${x:06X}' for x in st))
    # week switching at run time (tools/weekswitch.py)
    import weekswitch as WS

    def alloc_ws(size):
        spc = free.alloc(size)
        return free.file_offset(spc), D.lorom_snes(spc)
    resets, nmis, irqs = {4: 0x808000}, {4: 0x80814A}, {4: 0x80835D}
    for W in lows:
        resets[W.week], nmis[W.week], irqs[W.week] = (W.address(a) for a in (0x808000, 0x80814A, 0x80835D))
    if DUB:                                  # Conn's: MSU-1 stopped at reset, the video's IRQ
        for W in [W4] + lows:
            resets[W.week], irqs[W.week] = W.address(DUB.RESET), W.address(DUB.IRQ)
    ends = [W.file_offset(D.lorom_pc(WS.END_SITE)) for W in lows]
    default = 1 if any(W.week == 1 for W in lows) else (lows[0].week if lows else 4)
    import mascots as MC
    LANG_SETUP.clear()
    ws = WS.install(out, alloc_ws, resets, nmis, irqs, ends, default, len(lows) + 1, BOOT, MC.available(ROOT))
    print('week switch: ' + ' '.join(f'{k} ${v:06X}' if v > 255 else f'{k} {v}' for k, v in ws.items())
          + (f'; always boots week {BOOT}' if BOOT else f'; new game: week {default}'))
    # eight player characters, chosen on the new-game menu (tools/mascots.py)
    spare = [w for w in range(0x3F, 0, -1) if w not in taken]
    # the cartridge's settings (the OPTIONS page; tools/optionspage.py), read by tools/sword.py
    import optionspage as OPG
    fo, settings = alloc_ws(len(OPG.settings_stub(0x808000)))
    out[fo:fo + len(OPG.settings_stub(settings))] = OPG.settings_stub(settings)
    LANG_SETUP['settings'] = settings
    if MC.available(ROOT):
        if len(spare) < MC.NEW_SHEETS:
            sys.exit(f'mascots: {MC.NEW_SHEETS} free windows needed, {len(spare)} left')
        draw, report = MC.install(out, alloc_ws, spare, D.load(f'{ROOT}/bszelda_ast4.smc', [])[0], ROOT, OPTIONS)
        print(report)
        import newgame as NG
        import lang as LG
        LANGS = ['en'] + [l for l in LG.SUPPORTED if l in LG.load(ROOT)]
        read_lang = OPG.make_read(out, alloc_ws, LANGS, LANGS.index(PICTURES.lang) if PICTURES else 0)
        print(f'new-game options page: menu loop hook ${NG.install(out, alloc_ws, draw, read_lang, LANGS):06X}')
        # the OPTIONS page on the saved-file menu, and the cartridge's language (tools/optionspage.py)
        lang_change = OPG.install(out, alloc_ws, LANGS, settings, read_lang)
        LANG_SETUP.update(read=read_lang, langs=LANGS, change=lang_change)
        print(f"options page: languages {' '.join(LANGS)}; language read ${read_lang:06X}, change slot ${lang_change:06X}")
    else:
        print('mascots: patches/mascots/ not found, left out')
    # the witch's line at the end of weeks 1-3 (tools/text.py)
    import text as TX
    done = set()
    for W in lows:
        base0, fe = D.lorom_pc(0xBC8000), W.rom[D.lorom_pc(0x9CC016):D.lorom_pc(0x9CC016) + 0x101]
        starts = TX.messages(bytes(W.rom[base0:base0 + 0x8000]), fe)
        old = bytes(W.rom[base0 + starts[WITCH_MSG]:base0 + starts[WITCH_MSG + 1]])
        assert old.startswith(TX.encode("There's still a long way to go.")), f'week {W.week}: message {WITCH_MSG}'
        i = out.find(old)
        while i >= 0:
            base = i - starts[WITCH_MSG]
            if base not in done:
                TX.replace_message(out, base, fe, old, TX.encode(WITCH_LINE) + bytes([TX.EOM]))
                done.add(base)
            i = out.find(old, i + 1)
    assert done or not lows, "the witch's message was not found"
    print(f"witch's line replaced in {len(done)} text bank(s)")
    cpu, n = WS.results_blank(out, alloc_ws, len(lows) + 1)
    print(f'results screen: tilemap cleared before the fade, {n} site(s), stub ${cpu:06X}')
    if QUICK:
        cpu, n = WS.quick_end(out, alloc_ws, len(lows) + 1)
        print(f'quick end (testing): clock to minute $37 at its first tick, {n} sites, stub ${cpu:06X}')
    return out, failures, bad_alias, total, nwin, low_fail


VERSION = 'Prerelease 6'


def weeks_arg(a):
    if not a.weeks and not a.week:
        a.weeks = '3,1,2'                   # the release layout
    return [int(x) for x in a.weeks.split(',')] if a.weeks else [a.week]


def main():
    ap = argparse.ArgumentParser(description=f'AST Combined {VERSION}: builds one ROM holding all four weeks '
                                 'from the four Official version ROMs (see README.md).')
    ap.add_argument('--version', action='version', version=f'AST Combined {VERSION}')
    ap.add_argument('--week', type=int, help='one low week (same as --weeks N)')
    ap.add_argument('--weeks', help='low weeks in placement order (default 3,1,2)')
    ap.add_argument('--out')
    ap.add_argument('--no-hooks', action='store_true', help='share only identical data banks')
    ap.add_argument('--only', help='hook only these banks, e.g. 81,86 (for testing)')
    ap.add_argument('--boot', type=int, help='always start this week (testing); default: the save decides (tools/weekswitch.py)')
    ap.add_argument('--quick-end', action='store_true', help='testing: every week ends about a minute into play (tools/weekswitch.py)')
    ap.add_argument('--options', help='testing: options a new file starts with, e.g. mq,bosses (tools/options.py)')
    ap.add_argument('--slow-rom', action='store_true', help='leave FastROM off after the intro, as in the originals (tools/fastrom.py)')
    ap.add_argument('--msu', choices=['spc', 'dub'], help="MSU-1: Conn's SPC replacement or English dub (tools/msu.py)")
    ap.add_argument('--pictures', choices=['fr', 'de', 'ja-conn', 'ja-darkshade'], help="one language's slideshows, end-of-week screens and week card, or a Japanese title screen, and that language by default (tools/pictures.py)")
    ap.add_argument('--sweep', action='store_true', help='testing: also write IMAGE.sweep, the hook addresses tools/mesen/verify.sh needs')
    ap.add_argument('--no-pack-slides', action='store_true', help='keep each slide\'s banks as they are (no tools/slides.py)')
    a = ap.parse_args()
    print(f'AST Combined {VERSION}')
    import patchfiles
    problems = patchfiles.roms(ROOT)
    if problems:
        sys.exit('\n'.join(problems) + f'\nfolder: {ROOT}\n(the four Official version ROMs from bszelda.zeldalegends.net; see README.md)')
    patchfiles.unpack(ROOT)
    global FASTROM, BOOT, QUICK, OPTIONS, PICTURES, MSU, DUB
    import options as OP
    OPTIONS = OP.parse(a.options)
    QUICK = a.quick_end
    FASTROM = not a.slow_rom
    BOOT = a.boot
    if BOOT and BOOT != 4 and BOOT not in weeks_arg(a):
        sys.exit(f'--boot {BOOT}: not a week in this image')
    weeks = weeks_arg(a)
    if None in weeks or len(set(weeks)) != len(weeks) or not all(w in (1, 2, 3) for w in weeks) or len(weeks) > 3:
        sys.exit('give --week N or --weeks N,M,... (weeks 1-3, each once)')
    pack = not a.no_pack_slides
    MSU = a.msu
    if MSU and a.pictures and a.pictures.startswith('ja-'):
        sys.exit('--msu: not with a Japanese title screen (both change the title routine in $A8)')
    if MSU == 'dub':
        import msu as MS
        import optionspage as OPG
        DUB = MS.Dub(ROOT)
        OPG.configure(hide=OPG.NOMUSIC, default=OPG.NOSUBS)   # the broadcast's track has the music; subtitles off as Conn's
    if a.pictures:
        import pictures as PIC
        PICTURES = PIC.Overlay(a.pictures, ROOT)
    if not pack and len(weeks) > 1:
        sys.exit('--no-pack-slides works with one low week only')
    W4 = Week(4, False)
    lows = [Week(w, True, k) for k, w in enumerate(weeks)]
    move_tables(W4, lows)
    for k, W in enumerate(lows):
        share(W, W4)
        if os.environ.get('NO_SHARE'):
            W.shared = set()
        W.identical = set(W.shared)
        W.dropped = (DROPPED - W.identical) if pack else set()
        # banks byte-identical to an earlier low week's (checked again after rewriting)
        W.alias_cand = {}
        for n in range(1, 0x40):
            if n in W.identical or n in W.dropped:
                continue
            for src in ([] if os.environ.get('NO_ALIAS') else lows[:k]):
                if W.rom[n * 0x8000:(n + 1) * 0x8000] == src.rom[n * 0x8000:(n + 1) * 0x8000]:
                    W.alias_cand[n] = src
                    break
        # banks within 600 bytes of an earlier low week's: that week's copy, hooked ($80 excepted:
        # each week's broadcast call and interrupt code are patched in its own copy)
        W.lowhook_cand = {}
        for n in range(1, 0x40):
            if n in W.identical or n in W.dropped or n in W.alias_cand or os.environ.get('NO_LOWHOOK'):
                continue
            best = None
            for src in lows[:k]:
                d = sum(x != y for x, y in zip(W.rom[n * 0x8000:(n + 1) * 0x8000], src.rom[n * 0x8000:(n + 1) * 0x8000]))
                if d < 600 and (best is None or d < best[0]):
                    best = (d, src)
            if best:
                W.lowhook_cand[n] = best[1]
    # hook candidates: banks that differ from week 4 in fewer than 600 bytes (except $80, which
    # holds the vectors' window and the interrupt handlers)
    hooked = {}
    if not a.no_hooks:
        for W in lows:
            for n in range(1, 0x40):
                if n in W.identical or n in W.dropped:
                    continue
                d = sum(x != y for x, y in zip(W.rom[n * 0x8000:(n + 1) * 0x8000], W4.rom[n * 0x8000:(n + 1) * 0x8000]))
                if d < 600:
                    hooked.setdefault(n, set()).add(W.week)
        if a.only:
            keep = {int(x, 16) & 0x3F for x in a.only.split(',') if x}
            hooked = {n: ws for n, ws in hooked.items() if n in keep}
    while True:
        out, failures, bad_alias, total, nwin, low_fail = build(W4, lows, hooked, pack)
        if not failures and not bad_alias and not low_fail:
            break
        for wk, n in sorted(low_fail):
            W = next(W for W in lows if W.week == wk)
            del W.lowhook_cand[n]
        for n, (why, bad) in sorted(failures.items()):
            print(f'  ${n | 0x80:02X}: not shared by week ' + ', '.join(str(w) for w in sorted(bad)) + f' ({why})')
            hooked[n] -= bad
            if not hooked[n]:
                del hooked[n]
        for wk, n in sorted(bad_alias):
            print(f'  ${n | 0x80:02X}: week {wk} differs from the earlier copy after rewriting; kept apart')
            W = next(W for W in lows if W.week == wk)
            del W.alias_cand[n]
    # The jump-table helpers read their table after the caller's JSL: a call moved into a hook
    # stub would read the stub instead ($8A:A12B, the dungeon map, 2026-12-18). Every call must
    # still be a JSL where each week runs it.
    for W in [W4] + lows:
        for pc, f, op, m, mode, length, operand in W.ins:
            if m == 'JSL' and operand is not None and (operand | 0x800000) in E.JUMP_TABLES and pc >> 15 < 0x40:
                o = W.image_offset(pc) if W.low else W.file_offset(pc)
                if o is None or out[o] != 0x22:
                    sys.exit(f'week {W.week}: the jump-table call at {D.lorom_snes(pc):06X} is not a JSL in the image')
    sweep = [(4, 0x808136, 0x82D00A)]
    for W in lows:
        sweep.append((W.week, W.address(0x808136), W.address(0x82D00A)))
        nh = sum(1 for ws in hooked.values() if W.week in ws)
        print(f'week {W.week}: week 4\'s copy of {len(W.shared)} banks ({len(W.identical)} identical, '
              f'{len(W.dropped)} moved out, {nh} hooked), {len(W.alias)} shared with an earlier low week, '
              f'{len(W.windows)} own windows; dispatcher ${W.address(0x808136):06X}, '
              f'room hook ${W.address(0x82D00A):06X}')
        if True:
            print(f'  week {W.week} windows: ' + ' '.join(f'${n | 0x80:02X}>{w:02X}' for n, w in sorted(W.windows.items()))
                  + ' | from week ' + ' '.join(f'${n | 0x80:02X}>{w:02X}' for n, w in sorted(W.alias.items())))
    print(f'{nwin} of 64 windows used; {total} hooks')
    if nwin > 64:
        sys.exit('too many windows')

    if pack:
        import slides as SL
        import looks as LK
        no_green = []
        st = SL.pack(out, [('4', W4.rom, W4.file_offset)] + [(str(W.week), W.rom, W.file_offset) for W in lows],
                     variants=LK.aginah_slides([W4] + lows, ROOT, bool(PICTURES), no_green))
        if no_green:
            print(f'pictures: {PICTURES.choice}; green Aginah left out of {len(no_green)} translated slides '
                  '(the picture doesn\'t line up with the English one): '
                  + ' '.join(f'{w}:${b | 0x80:02X}' for w, b in no_green))
        # graphics sheets: each low week uses week 4's copy of every identical sheet; its banks
        # $91-$96 are then unused (tools/gfxsheets.py)
        import gfxsheets as G
        moved4, nm, nb = G.move_week4(out, W4, st['store'], SL.cpu, SHEETS_FREED)
        print(f'week 4: {nm} graphics sheets moved to the slide area ({nb // 1024} KB), freeing '
              + ' '.join(f'${b | 0x80:02X}' for b in sorted(SHEETS_FREED)) + ' for other weeks\' banks')
        for W in lows:
            sh, sd, nb = G.relocate(out, W4, W, st['store'], SL.cpu, moved4)
            print(f'week {W.week}: {sh} graphics sheets shared with week 4, {sd} stored apart '
                  f'({nb // 1024} KB); banks $91-$96 freed')
        # indoor rooms: the low weeks read week 4's block dictionary (extended) and one copy of
        # the 16x16 table, and week 4's room layers wherever they decode the same
        import rooms as RM
        mq_dir = f'{ROOT}/patches/mq'
        mq_roms = None
        off_dir = f'{ROOT}/patches/indoors'
        if all(os.path.exists(f'{mq_dir}/indoors_w{W.week}_MQ.ips') for W in [W4] + lows):
            if not all(os.path.exists(f'{off_dir}/AST_indoors_w{W.week}.ips') for W in [W4] + lows):
                sys.exit('Master Quest: patches/indoors/AST_indoors_w1-4.ips (the official indoors '
                         'patch, which MQ replaces) are needed too')
            mq_roms = [RM.mq_rom(W.rom, f'{mq_dir}/indoors_w{W.week}_MQ.ips', f'{off_dir}/AST_indoors_w{W.week}.ips')
                       for W in lows + [W4]]
        rs, mq = RM.relocate(out, W4, lows, st['store'], SL.cpu, mq_roms)
        if mq:
            print(f"Master Quest rooms: their own dictionary (week 4's + {mq['blocks']} blocks), "
                  f"+{mq['tiles']} tiles in the low weeks' 16x16 table, {mq['own']} own layers ({mq['own_kb']} KB)")
        else:
            print('Master Quest rooms: patches/mq/ not found, left out')
        # per-file options (tools/options.py): stubs and tables in the slide area's free space
        import options as OP
        import bosses as BS

        overflow = []

        def alloc_st(size):
            f = st['store'].alloc(size)
            if f is not None:
                return f, SL.cpu(f)
            # the slide area is full (a picture build's slides take more room): go on in the
            # lowest free window (still all STP; the modules that take a whole window look
            # for one from the top), reached at $00-$3F:8000
            for r in overflow:
                if r[1] - r[0] >= size:
                    f = r[0]
                    r[0] += size
                    return f, ((f - 0x400000) >> 16) << 16 | (f & 0xFFFF)
            for w in range(1, 0x40):
                o = 0x400000 + w * 0x10000 + 0x8000
                if out[o:o + 0x8000] == b'\xdb' * 0x8000 and size <= 0x8000:
                    out[o:o + 0x8000] = bytes(0x8000)
                    overflow.append([o, o + 0x8000])
                    STORE_WINDOWS.append(w)
                    return alloc_st(size)
            sys.exit('options: no free space in the slide area or a free window')
        fo, read = alloc_st(len(OP.read_stub(0x808000)))
        out[fo:fo + len(OP.read_stub(read))] = OP.read_stub(read)
        if mq:
            # the dictionary in a free window (still all STP)
            spare = [w for w in range(0x3F, 0, -1) if out[0x400000 + w * 0x10000 + 0x8000:0x400000 + w * 0x10000 + 0x10000] == b'\xdb' * 0x8000]
            if not spare:
                sys.exit('Master Quest: no free window for the dictionary')
            stubs = RM.install_mq(out, mq, [W.file_offset(D.lorom_pc(RM.LOADER)) for W in lows + [W4]],
                                  spare[0], alloc_st, read, OP.MQ)
            print(f'Master Quest rooms: dictionary in window ${spare[0]:02X}, room setups ' + ' '.join(f'${x:06X}' for x in stubs))
            ev = RM.install_mq_events(out, read, OP.MQ)
            print('Master Quest: event tile drawing ($A0:86F0) checks the file in ' + ' '.join(f'${x:06X}' for x in ev))
            bad = RM.check_mq(out, mq, mq_roms)
            if bad:
                sys.exit(f'Master Quest rooms: {bad} layers decode differently')
        rep = BS.install(out, [W4] + lows, alloc_st, read, ROOT)
        if rep is None:
            print('stronger bosses: patches/strong_bosses/ not found, left out')
        for line in rep or []:
            print('stronger bosses: ' + line)
        import timeless as TLS
        rep = TLS.install(out, [W4] + lows, alloc_st, read, ROOT, W4.address)
        timeless_opts = read if rep is not None else None
        if rep is None:
            print('timeless: patches/timeless/ not found, left out')
        for line in rep or []:
            print('timeless: ' + line)
        if rep is not None:
            import hud as HUD
            for line in HUD.install(out, [W4] + lows, alloc_st, read):
                print('timeless hud: ' + line)
        import itemfix as IF
        P_IF = IF.load(ROOT)
        if P_IF is None:
            print('item fix: patches/itemfix/ not found, left out')
        else:
            if os.environ.get('IF_INVENTORY'):
                for line in IF.inventory(out, [W4] + lows, P_IF):
                    print('item fix: ' + line)
            for line in IF.install_text(out, [W4] + lows, P_IF, alloc_st, read):
                print('item fix: ' + line)
            for line in IF.install_sites(out, [W4] + lows, P_IF, alloc_st, read):
                print('item fix: ' + line)
            if mq:
                for line in IF.install_rooms(out, W4, P_IF, mq_roms[-1], st['store'], SL.cpu, alloc_st, read):
                    print('item fix: ' + line)
            else:
                print('item fix: rooms need patches/mq/ too, left out')
        # cancel flute transport, always on (tools/flute.py)
        import flute as FL
        rep = FL.install(out, [W4] + lows, alloc_st, ROOT)
        if rep is None:
            print(f'cancel flute: {FL.ZIP} not found, left out')
        for line in rep or []:
            print('cancel flute: ' + line)
        # the sword picks up items and smashes pots: settings on the OPTIONS page (tools/sword.py)
        import sword as SW
        SW.CHAINED.clear()
        for line in SW.install(out, [W4] + lows, alloc_st, LANG_SETUP['settings'], ROOT):
            print('sword: ' + line)
        # the 1/4 magic meter, a new-game option (tools/magic.py)
        import magic as MG
        import optionspage as OPG
        for line in MG.install(out, [W4] + lows, alloc_st, read, ROOT):
            print('magic upgrade: ' + line)
        # translations, by the cartridge's language (tools/lang.py)
        if len(LANG_SETUP.get('langs', [])) > 1:
            import lang as LG
            for line in LG.install(out, [W4] + lows, alloc_st, LANG_SETUP['read'], LANG_SETUP['langs'], LANG_SETUP['change'],
                                timeless_opts, itemfix_opts=read if P_IF is not None else None,
                                subs=(LANG_SETUP['settings'], OPG.NOSUBS), chained=SW.CHAINED):
                print('languages: ' + line)
        # Maple, green Aginah, subtitles, music: settings on the OPTIONS page (tools/looks.py)
        send = None
        if MSU == 'spc':                     # MSU-1 songs (tools/msu.py)
            import msu as MS
            send, lines = MS.install(out, [W4] + lows, alloc_st, ROOT, st)
            for line in lines:
                print('msu: ' + line)
        import looks as LK
        for line in LK.install(out, [W4] + lows, alloc_st, LANG_SETUP['settings'], ROOT, st, send, music_gate=not DUB):
            print('looks: ' + line)
        if STORE_WINDOWS:
            print('slide area full: the store went on in window(s) ' + ' '.join(f'${w:02X}' for w in STORE_WINDOWS)
                  + f", {sum(r[1] - r[0] for r in overflow) // 1024} KB left there")
        free_windows = [w for w in range(1, 0x40) if out[0x400000 + w * 0x10000 + 0x8000:0x400000 + w * 0x10000 + 0x10000] == b'\xdb' * 0x8000]
        print(f"space left: {st['store'].free() // 1024} KB in the slide area, {len(free_windows)} free windows")
        for W in [W4] + lows:
            bad = RM.check(out, W)
            if bad:
                sys.exit(f'rooms: {bad} of week {W.week}\'s room layers decode differently')
        for W, r in zip(lows, rs):
            print(f"week {W.week}: rooms use week 4's dictionary (+{r['blocks']} blocks) and a "
                  f"{r['table_kb']} KB 16x16 table (+{r['tiles']} tiles) at ${r['tab']:06X}; "
                  f"{r['layers'] - r['own']} of {r['layers']} layers shared, {r['own']} own "
                  f"({r['own_kb']} KB)")

    if PICTURES:
        n, bad = PICTURES.check(out, [W4] + lows)
        print(f'pictures: {n} bytes of end-of-week screens and the week card in place'
              + (f'; {len(bad)} differ: ' + ' '.join(f'{w}:${a:06X}={g:02X}/{e:02X}' for w, a, g, e in bad[:40]) if bad else ''))
        if bad:
            sys.exit('pictures: bytes differ')
    # a slice assignment of the wrong length shifts everything after it
    assert len(out) == (0xC00000 if os.environ.get('OVERFLOW') else 0x800000), f'image size {len(out):X}'
    # header: CPU $00:FFC0 (ExHiROM) and the old LoROM spot in week 4's bank $80
    for base in (0x40FFC0, 0x00FFC0):
        out[base + 0x15] = 0x35
        out[base + 0x17] = 0x0D
        out[base + 0x1C:base + 0x20] = b'\xff\xff\x00\x00'
    s = sum(out) & 0xFFFF
    for base in (0x40FFC0, 0x00FFC0):
        out[base + 0x1C:base + 0x20] = (s ^ 0xFFFF).to_bytes(2, 'little') + s.to_bytes(2, 'little')
    tag = '' if weeks == [3, 1, 2] else '_w' + ''.join(str(w) for w in weeks)
    path = a.out or os.path.join(paths.BUILD, 'ast-combined' + tag + (f'_boot{BOOT}' if BOOT else '') + ('_quick' if QUICK else '') + (f'_{a.pictures}' if a.pictures else '') + (f'_msu{a.msu}' if a.msu else '') + '.sfc')
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    open(path, 'wb').write(out)
    if a.sweep:
        # sidecar for the test sweeps: each week's mode dispatcher and room hook in this image
        # (they move whenever the window banks are reassigned)
        with open(path + '.sweep', 'w') as f:
            f.write('# week dispatch roomhook\n')
            for wk, d, r in sorted(sweep):
                f.write(f'{wk} 0x{d:06X} 0x{r:06X}\n')
    print(f'wrote {path} (checksum {s:04X})')


if __name__ == '__main__':
    main()
