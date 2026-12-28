"""MSU-1 builds (build_merged.py --msu spc): Conn's MSU-1 SPC replacement
(patches/ast_msu_spc_rep.zip, ast{N}_msu_spc_rep.ips; the Master Quest zip's are the same
bytes), which plays each song as an MSU-1 track (track number = song number) where the
emulator or cartridge has MSU-1, and the sound chip's songs where it hasn't.

The patch's routines (its source is compatibility_files/w{N}/ast{N}_spc_replacement_msu.asm in
the zip) sit at $FB:F300 of each week, a slide program bank in week 4 only, so they are written
here instead, once, with long addressing for the MSU-1 registers and RAM (the data bank differs
between the callers in the merged image):
- newTrack: the NMI's song request ($80:8174, STA $2140 : STA $0133). Reached through
  tools/looks.py's MUSIC gate, whose send path jumps here. With MSU-1: the song becomes the MSU-1
  track (volume 0 until the track is ready; the sound chip gets fade-out $F1), commands $F0 and
  up the sound chip's $F1 and an MSU-1 fade ($F1 out, $F2 half, $F3 up). Week 4 only: song 2 at
  minute $38 is the fade instead (the patch's week 4 code).
- msuBusy: each NMI ($80:8158, SEP #$30 : LDA $4210): once the track is ready, plays it (loop
  or not from the patch's table, $FB:F500) at full volume, or steps a fade.
- t{song}: the songs the title, file menu and slideshows send themselves (LDA #song : STA $2140
  at $A8:82A6, $A4:8378 and in some slide programs, which the patch lists per week): with MSU-1,
  plays that track (waiting until it is ready) instead; song $F1 (a fade) also silences MSU-1.
  A ends as the original's left it (the patch's left $FF there).
- The title's two waits ($A8:86D9: CPX #$90 -> #$FF; $A8:88F8: wait while MSU-1 audio plays
  instead of $F0 frames) as the patch has them.
"""
import dis65816 as D
import paths
from bosses import cpu
from sword import ips, only, Sites
from weekswitch import Asm, BEQ, BNE, BRA, BCC, BCS, BMI

ZIP = 'patches/ast_msu_spc_rep.zip'
NAME = 'ast{}_msu_spc_rep.ips'
CODE = 0xFBF300                          # the patch's routines, per week (written here instead)
LOOPS = (0xFBF500, 0x30)                 # loop table: $03 loop, $01 once, by track
NMI_BUSY = (0x808158, bytes.fromhex('e230ad1042'))       # SEP #$30 : LDA $4210
NMI_SONG = 0x808174                                      # looks.MUSIC_NMI
SELF = (0xA48378, 0xA882A6)                              # file menu, title: LDA #song : STA $2140
WAITS = ((0xA886D9, 1), (0xA888F8, 15))
WEEK, MINUTE = 0x7FFFF9, 0x7FFFFF
BVC = 0x50
MSU_STATUS, MSU_ID, MSU_TRACK, MSU_VOL, MSU_CTRL, APU0 = 0x002000, 0x002002, 0x002004, 0x002006, 0x002007, 0x002140
TRACK, BUSY, FADE, SENT = 0x7E0127, 0x7E0129, 0x7E012B, 0x7E0133


def load(root, weeks):
    """{week: patch} for weeks, or None if the zip is missing."""
    P = {W.week: ips(root, ZIP, NAME.format(W.week)) for W in weeks}
    return None if any(p is None for p in P.values()) else P


def slide_sites(P, rom, week):
    """[(slide bank P, offset in its program, song)] from week's patch: its 5-byte JSLs over
    LDA #song : STA $2140 in the slide program areas ($F000-$FFFF of banks $40-$7F)."""
    out = []
    for o in sorted(P):
        if not 0x200000 <= o < 0x400000 or o - 1 in P or D.lorom_snes(o) >> 8 >= CODE >> 8:
            continue
        old = rom[o:o + 5]
        assert old[0] == 0xA9 and old[2:] == b'\x8d\x40\x21' and P[o] == 0x22 and (o & 0x7FFF) >= 0x7000, \
            f'msu: week {week}: unexpected bytes at ${D.lorom_snes(o):06X}'
        out.append((o >> 15, (o & 0x7FFF) - 0x7000, old[1]))
    return out


def install(out, weeks, alloc, root, slides):
    """weeks: [W4] + lows; slides: slides.pack's statistics (where each program is). Returns
    (newTrack, report lines); newTrack goes to looks.music as its send routine."""
    P = load(root, weeks)
    if P is None:
        raise SystemExit(f'msu: {ZIP} not found')

    def put(make):
        n = len(make(0x808000))
        f, c = alloc(n)
        code = make(c)
        assert len(code) == n
        out[f:f + n] = code
        return c
    loops = {bytes(P[W.week][D.lorom_pc(LOOPS[0]) + k] for k in range(LOOPS[1])) for W in weeks}
    assert len(loops) == 1, 'msu: the weeks\' loop tables differ'
    loop_table = loops.pop()
    table = put(lambda org: loop_table)
    sites = {}
    for W in weeks:
        s = slide_sites(P[W.week], W.rom, W.week)
        spans = [(NMI_BUSY[0], 5), (NMI_SONG, 6)] + [(a, 5) for a in SELF] + list(WAITS) \
            + [(D.lorom_snes(b * 0x8000 + 0x7000 + r), 5) for b, r, _ in s] + [(CODE, 0x200), (LOOPS[0], LOOPS[1])]
        only(P[W.week], spans, f'msu week {W.week}')
        sites[W.week] = s

    def new_track(org):                     # JSL (via the MUSIC gate) from the NMI, 8-bit A = command
        a = Asm(org)
        a.long(0x8F, SENT); a(0x48)
        a.long(0xAF, MSU_ID); a(0xC9, 0x53, (BEQ, 'msu'))
        a(0x68); a.long(0x8F, APU0); a(0x6B)
        a('msu:', 0xA9, 0x01); a.long(0x8F, BUSY); a(0x68)
        a(0xC9, 0x02, (BNE, 'c1'))                              # week 4: song 2 at minute $38 fades
        a(0x48); a.long(0xAF, WEEK); a(0xC9, 0x04, (BNE, 'two'))
        a.long(0xAF, MINUTE); a(0xC9, 0x38, (BNE, 'two'))
        a(0x68, 0xA9, 0xF1, (BRA, 'c1'))
        a('two:', 0x68)
        a('c1:'); a.long(0x8F, TRACK); a(0x48, 0x29, 0xF0, 0xC9, 0xF0, (BEQ, 'end'))
        a(0x68); a.long(0x8F, MSU_TRACK); a(0x48, 0xA9, 0x00); a.long(0x8F, MSU_TRACK + 1); a.long(0x8F, MSU_VOL)
        a('end:', 0xA9, 0xF1); a.long(0x8F, APU0); a(0x68, 0x6B)
        return a.done()

    def busy(org):                          # JSL from the NMI's start (its SEP #$30 : LDA $4210 here)
        a = Asm(org)
        a(0xE2, 0x30); a.long(0xAF, 0x004210)
        a.long(0xAF, BUSY); a((BNE, 'on'))
        a('ret:', 0x6B)
        a('on:'); a.long(0xAF, TRACK)
        a(0xC9, 0xF1, (BEQ, 'f1'), 0xC9, 0xF2, (BEQ, 'f2'), 0xC9, 0xF3, (BEQ, 'f3'))
        a.long(0xAF, MSU_STATUS); a(0x29, 0x40, (BNE, 'ret'))  # track not ready
        a(0xA9, 0x00); a.long(0x8F, BUSY)
        a.long(0xAF, TRACK); a(0xAA); a.long(0xBF, table); a.long(0x8F, MSU_CTRL)
        a(0xA9, 0xFF); a.long(0x8F, MSU_VOL); a.long(0x8F, FADE); a(0x6B)
        a('f1:'); a.long(0xAF, FADE); a(0x3A, 0x3A, 0x3A, 0xC9, 0x10, (BCS, 'f1v'))
        a(0xA9, 0x00); a.long(0x8F, BUSY)
        a('f1v:'); a.long(0x8F, MSU_VOL); a.long(0x8F, FADE); a(0x6B)
        a('f2:'); a.long(0xAF, FADE); a(0x3A, 0x3A, 0x3A, 0xC9, 0x60, (BCS, 'f2v'))
        a(0x48, 0xA9, 0x00); a.long(0x8F, BUSY); a(0x68)
        a('f2v:'); a.long(0x8F, FADE); a.long(0x8F, MSU_VOL); a(0x6B)
        a('f3:'); a.long(0xAF, FADE); a(0x1A, 0x1A, 0x1A, 0xC9, 0xFB, (BCC, 'f3v'))
        a(0xA9, 0x00); a.long(0x8F, BUSY); a(0xA9, 0xFF)
        a('f3v:'); a.long(0x8F, MSU_VOL); a.long(0x8F, FADE); a(0x6B)
        return a.done()

    def play(org):                          # JML from t{song}: A = song, the song pushed, 8-bit A
        a = Asm(org)
        a.long(0xAF, MSU_ID); a(0xC9, 0x53, (BEQ, 'msu'))
        a(0x68); a.long(0x8F, APU0); a(0x6B)
        a('msu:', 0x68, 0x48, 0xDA, 0x08, 0xE2, 0x30)          # PLA : PHA : PHX : PHP : SEP #$30
        a.long(0x8F, MSU_TRACK); a(0x48, 0xA9, 0x00); a.long(0x8F, MSU_TRACK + 1)
        a('wait:'); a.long(0xAF, MSU_STATUS); a(0x29, 0x40, (BNE, 'wait'))
        a(0x68, 0xAA); a.long(0xBF, table); a.long(0x8F, MSU_CTRL)
        a(0xA9, 0xFF); a.long(0x8F, MSU_VOL)
        a(0x28, 0xFA, 0x68, 0x6B)                               # PLP : PLX : PLA : RTL
        return a.done()

    def mute(org):                          # JSL over LDA #$F1 : STA $2140
        a = Asm(org)
        a(0xA9, 0xF1); a.long(0x8F, APU0)
        a.long(0xAF, MSU_ID); a(0xC9, 0x53, (BNE, 'out'))
        a(0xA9, 0x00); a.long(0x8F, MSU_CTRL)
        a('out:', 0xA9, 0xF1, 0x6B)
        return a.done()

    nt, bz, pl, mu = put(new_track), put(busy), put(play), put(mute)
    stubs = {}

    def song(n):
        if n == 0xF1:
            return mu
        if n not in stubs:                  # LDA #n : PHA : JML play
            stubs[n] = put(lambda org, n=n: bytes([0xA9, n, 0x48, 0x5C]) + pl.to_bytes(3, 'little'))
        return stubs[n]

    S = Sites(out, weeks)
    jsl = lambda t, pad: b'\x22' + t.to_bytes(3, 'little') + b'\xea' * pad
    hooked = []
    for W in weeks:
        S.hook(W, NMI_BUSY[0], NMI_BUSY[1], jsl(bz, 1), 'msu')
        for a0 in SELF:
            o = D.lorom_pc(a0)
            old = W.rom[o:o + 5]
            assert old[0] == 0xA9 and old[2:] == b'\x8d\x40\x21', f'msu: week {W.week}: ${a0:06X}'
            S.hook(W, a0, old, jsl(song(old[1]), 1), 'msu')
        for a0, n in WAITS:
            o = D.lorom_pc(a0)
            S.hook(W, a0, W.rom[o:o + n], bytes(P[W.week][o + k] for k in range(n)), 'msu')
    progs = {(s['week'], s['P']): s['prog'] for s in slides['list']}
    done = set()
    for W in weeks:
        for b, r, n in sites[W.week]:
            # slides.pack's rewritten uploads can move the program's later code a little
            p, want = progs[(str(W.week), b)], bytes([0xA9, n, 0x8D, 0x40, 0x21])
            found = [k for k in range(0x1000) if out[p + k:p + k + 5] == want]
            assert found, f'msu: week {W.week} slide ${b | 0x80:02X}: no LDA #${n:02X} : STA $2140'
            at = p + min(found, key=lambda k: abs(k - r))
            assert abs(at - p - r) < 0x20, f'msu: week {W.week} slide ${b | 0x80:02X}: song start at +{at - p:X}, not near +{r:X}'
            new = jsl(song(n), 1)
            if at in done:
                continue
            assert len(new) == 5
            out[at:at + 5] = new
            done.add(at)
            hooked.append(f'{W.week}:${b | 0x80:02X}={n:02X}')
    return nt, [f'newTrack ${nt:06X}, NMI ${bz:06X}, play ${pl:06X}, mute ${mu:06X}, loop table ${table:06X}',
                f'slide songs: {" ".join(hooked)}']


# ---------------------------------------------------------------------------------------------
# Conn's MSU-1 English dub (build_merged.py --msu dub): patches/ast_msu.zip, ast_w{N}_msu1.ips.
# No source: laid over each week's original before analysis (as tools/pictures.py does), so
# the builder relocates and shares the changed code like the week's own; its new code (in
# areas that were zeros, and the intro video player over slide $C1's program, $C1:F000-$F7FF)
# is traced afresh (Dub.mark_code). Changes to it:
# - track numbers: week w's track t is w*10+t (one image, one set of files; tools/msu_pack.py
#   renames Conn's per-week files);
# - the video: one .msu file for all weeks (msu_pack.py writes 'ASTV' and each week's offset at
#   its start, then the weeks' videos); the player's seek ($C1:F41A, to 0) becomes a JSR to a
#   routine at $C1:F780 that seeks to the running week's video (offset 0 without the header);
# - left out, done by the builder instead: the vector stubs ($80:FFA6: reset to $A4:84F0, IRQ to
#   $C1:F640, set as the week's handlers), the subtitles switched off ($B8:8184: the SUBTITLES
#   setting, off by default in this build), and the NMI's song request ($80:8174: kept, the
#   MUSIC setting has no use with the broadcast's own track and isn't offered).
DUB_ZIP, DUB_NAME = 'patches/ast_msu.zip', 'ast_w{}_msu1.ips'
DUB_SKIP = ((0x80FFA6, 7), (0xB88184, 3))
DUB_VIDEO = (0xC1F000, 0x800)            # the player, over slide $C1's program
DUB_ENTRY = 0xC1F015                     # $A8:8138's JML, the intro (was $C1:F000)
DUB_SEEK = (0xC1F41A, bytes.fromhex('a200008e00208e0220'))     # LDX #0 : STX $2000 : STX $2002
DUB_SEEK_AT = 0xC1F780
DUB_RESET, DUB_IRQ = 0xA484F0, 0xC1F640
# The patch's IRQ handler: LDA $7FFFD4 : CMP #$02 : BEQ video : JML $80835D (the game's) : RTI,
# then the video's: PHA : SEP #$20 : LDA #$01 : STA $0012 : LDA $4211 : PLA : JML $8083A3 (RTI).
# It sets no register size: an IRQ in play (the IRQ thread of week 2's $82:9949 sequence, or the
# HUD split, $0128) landing in code with 16-bit A decodes CMP #$02 as three bytes, runs on into
# ORA $5C : EOR $8083,X : RTI without reading $4211, and the IRQ fires again at once, forever:
# the game hangs. With 8-bit A it changes A before the game's handler saves it. Replaced by
# irq_routine (the same paths, P and A kept).
DUB_IRQ_ORIG = bytes.fromhex('afd4ff7fc902f0055c5d83804048e220a9018d1200ad1142685ca3838040')
TRACK_BASE = 10                          # week w's track t: w*10+t
TRACK_STUB_BANK = 0xA4
UNION_DATA_BANK = 0xBE


def seek_routine(org):
    """JSR from the player's seek (X 16-bit): seek to the running week's video."""
    a = Asm(org)
    a(0x08, 0xE2, 0x20, 0xC2, 0x10, 0xA2, 0x00, 0x00)                  # PHP : SEP #$20 : REP #$10 : LDX #0
    a(0x8E, 0x00, 0x20, 0x8E, 0x02, 0x20)                               # STX $2000 : STX $2002
    a('w1:', 0xAD, 0x00, 0x20, (BMI, 'w1'))                             # data busy
    for i, c in enumerate(b'ASTV'):
        a(0xAD, 0x01, 0x20, 0xC9, c, (BNE, 'plain'))
    a.long(0xAF, WEEK); a(0x3A, 0x0A, 0x0A, 0xAA)                       # (week - 1) * 4
    a('skip:', 0xE0, 0x00, 0x00, (BEQ, 'rd'), 0xAD, 0x01, 0x20, 0xCA, (BRA, 'skip'))
    a('rd:')
    for r in range(4):
        a(0xAD, 0x01, 0x20, 0x8D, r, 0x20)                              # LDA $2001 : STA $2000+r
    a((BRA, 'w2'))
    a('plain:', 0xA2, 0x00, 0x00, 0x8E, 0x00, 0x20, 0x8E, 0x02, 0x20)  # no header: offset 0
    a('w2:', 0xAD, 0x00, 0x20, (BMI, 'w2'))
    a(0x28, 0x60)                                                       # PLP : RTS
    return a.done()


def irq_routine(org):
    """The dub's IRQ handler (see DUB_IRQ_ORIG), the same whatever the interrupted code's
    register sizes: P and A kept (B too), $4211 read on the video's path."""
    a = Asm(org)
    a(0x08, 0xE2, 0x20, 0x48)                           # PHP : SEP #$20 : PHA
    a.long(0xAF, 0x7FFFD4); a(0xC9, 0x02, (BEQ, 'video'))
    a(0x68, 0x28); a.long(0x5C, 0x80835D)               # PLA : PLP : JML the game's handler
    a('video:', 0xA9, 0x01, 0x8D, 0x12, 0x00)           # LDA #1 : STA $0012 (the player's frame flag)
    a(0xAD, 0x11, 0x42, 0x68, 0x28, 0x40)               # LDA $4211 : PLA : PLP : RTI
    return a.done()


def trace(rom, cdl, entries, inside):
    """Mark code reached from entries [(file offset, MX flags)] in cdl: both sides of branches,
    JSR/JSL (and on after them), JMP/JML/BRA targets, until RTS/RTL/RTI or an indirect jump;
    REP/SEP tracked. Only within inside (a set of offsets: the patch's new code; paths leaving it
    join logged code). Returns the offsets marked."""
    END = {'RTS', 'RTL', 'RTI', 'STP'}
    BR = {'BPL', 'BMI', 'BVC', 'BVS', 'BCC', 'BCS', 'BNE', 'BEQ'}
    seen, work, marked = set(), list(entries), set()
    while work:
        pc, fl = work.pop()
        while pc in inside and (pc, fl) not in seen:
            seen.add((pc, fl))
            op, m, mode, length, opd = D.decode(rom, pc, fl)
            assert m != '???' and op not in (0x00, 0x02, 0xDB, 0x42), \
                f'msu dub: tracing into ${D.lorom_snes(pc):06X} ({rom[pc]:02X})'
            for k in range(length):
                cdl[pc + k] = D.CODE | fl
                marked.add(pc + k)
            nxt = pc + length
            if m in BR or m == 'BRA':
                t = nxt + (opd - 256 if opd >= 128 else opd)
                work.append((t, fl))
            elif m == 'BRL':
                work.append((nxt + (opd - 65536 if opd >= 32768 else opd), fl))
            elif m in ('JSR', 'JMP') and mode == 'abs':
                work.append(((pc & ~0x7FFF) + (opd & 0x7FFF), fl))
            elif m in ('JSL', 'JML') and mode == 'long':
                if D.is_rom(opd):
                    work.append((D.lorom_pc(opd), fl))
            if m == 'REP':
                fl &= ~(opd & (D.MF | D.XF))
            elif m == 'SEP':
                fl |= opd & (D.MF | D.XF)
            if m in END or m in ('JMP', 'JML', 'BRA', 'BRL'):
                break
            pc = nxt
    return marked


class Dub:
    """The dub laid over each week (build_merged.Week, as pictures.Overlay)."""
    VIDEO, RESET, IRQ = DUB_VIDEO, DUB_RESET, DUB_IRQ

    def __init__(self, root):
        import glob
        self.root = root
        self.P, orig, cdls = {}, {}, {}
        for w in (1, 2, 3, 4):
            P = ips(root, DUB_ZIP, DUB_NAME.format(w))
            if P is None:
                raise SystemExit(f'msu: {DUB_ZIP} not found')
            for a, n in DUB_SKIP:
                for k in range(n):
                    P.pop(D.lorom_pc(a) + k, None)
            o = D.lorom_pc(DUB_IRQ)
            assert bytes(P.get(o + k) for k in range(len(DUB_IRQ_ORIG))) == DUB_IRQ_ORIG, f'msu dub: week {w}: the IRQ handler'
            code = irq_routine(DUB_IRQ)
            assert len(code) <= len(DUB_IRQ_ORIG)
            for k in range(len(DUB_IRQ_ORIG)):
                P[o + k] = code[k] if k < len(code) else 0
            self.P[w] = P
            orig[w], cdls[w] = D.load(f'{root}/bszelda_ast{w}.smc', paths.cdl(w))
        # each week's new bytes in an area that is zero in every week, where no other week's patch
        # writes, go into every week (unused there): banks the weeks share stay alike (week 4's
        # credit letters in $BE, its routines in $A4); in $BE (the dialogue font) also where the
        # weeks' data is alike (the new letters' widths, $BE:8C5A)
        weeks = (4, 1, 2, 3)
        self.union = 0
        for w in weeks:
            for o, b in list(self.P[w].items()):
                same = all(orig[v][o] == 0 for v in weeks) or (D.lorom_snes(o) >> 16 == UNION_DATA_BANK
                       and all(orig[v][o] == orig[4][o] and not cdls[v][o] & D.CODE for v in weeks))
                if o < 0x200000 and same \
                        and all(o not in self.P[v] or self.P[v][o] == b for v in weeks if v != w):
                    for v in weeks:
                        if o not in self.P[v]:
                            self.P[v][o] = b
                            self.union += 1
        # track numbers at run time: LDA #t : STA $2004 -> JSL to t's entry of a stub in $A4 that
        # stores week * 10 + t (the same bytes in every week); not in the video (each week's own
        # slide bank) or $A0 (each week's own): those get the number itself
        sites = {w: [o for o in sorted(self.P[w]) if self.P[w][o] == 0xA9 and o + 4 in self.P[w]
                     and bytes(self.P[w].get(o + k) for k in (2, 3, 4)) == b'\x8d\x04\x20'] for w in weeks}
        tracks = sorted({self.P[w][o + 1] for w in weeks for o in sites[w]})
        used = set().union(*self.P.values())
        lo = D.lorom_pc(TRACK_STUB_BANK << 16 | 0x8000)
        need = 32 + 4 * len(tracks)
        at = next(o for o in range(lo + 0x8000 - need, lo, -1)
                  if all(orig[v][k] == 0 and not cdls[v][k] for v in weeks for k in range(o - 8, o + need + 8))
                  and not any(k in used for k in range(o - 8, o + need + 8)))
        org = D.lorom_snes(at)
        a = Asm(org)
        for t in tracks:
            a(0xA9, t, (BRA, 'common'))
        a('common:', 0x48); a.long(0xAF, WEEK); a(0x0A, 0x48, 0x0A, 0x0A, 0x18, 0x63, 0x01, 0x63, 0x02)
        a.long(0x8F, MSU_TRACK); a(0x68, 0x68, 0x6B)          # PHA : 2w : PHA : 8w : +2w +t : STA : PLA : PLA
        code = a.done()
        self.track_stub = org
        for v in weeks:
            for k, b in enumerate(code):
                self.P[v][at + k] = b
        for w in weeks:
            for o in sites[w]:
                b = D.lorom_snes(o) >> 16
                t = self.P[w][o + 1]
                if b == 0xA0 or o in range(D.lorom_pc(DUB_VIDEO[0]), D.lorom_pc(DUB_VIDEO[0]) + DUB_VIDEO[1]):
                    self.P[w][o + 1] = w * TRACK_BASE + t
                else:
                    e = org + 4 * tracks.index(t)
                    for k, x in enumerate(b'\x22' + e.to_bytes(3, 'little') + b'\xea'):
                        self.P[w][o + k] = x

    def apply(self, week, rom):
        rom = bytearray(rom)
        P = self.P[week]
        for o, b in P.items():
            rom[o] = b
        # the video's track: LDA #$01 : JSR $F5A0 (STA $2004) in its own slide bank
        n = 0
        for o in sorted(P):
            if rom[o:o + 1] == b'\xa9' and rom[o + 2:o + 5] == b'\x20\xa0\xf5':
                rom[o + 1] = week * TRACK_BASE + rom[o + 1]
                n += 1
        assert n == 1, f'msu dub: week {week}: {n} video tracks'
        o = D.lorom_pc(DUB_SEEK[0])
        assert rom[o:o + 9] == DUB_SEEK[1], f'msu dub: week {week}: the seek'
        at = D.lorom_pc(DUB_SEEK_AT)
        code = seek_routine(DUB_SEEK_AT)
        assert at + len(code) <= D.lorom_pc(DUB_VIDEO[0]) + DUB_VIDEO[1]
        rom[at:at + len(code)] = code
        rom[o:o + 9] = b'\x20' + (DUB_SEEK_AT & 0xFFFF).to_bytes(2, 'little') + b'\xea' * 6
        return bytes(rom)

    def mark_code(self, week, rom, orig, cdl):
        """Trace the patch's code afresh: its new code (areas that were zeros or $FF, and the
        video player) and every logged instruction it changes, from the logged instruction
        holding each change (with its logged flags), the patch's jumps into new code, the
        player's entry and the IRQ and reset handlers. Returns (offsets marked, offsets of
        changed non-zero bytes outside logged code that nothing reached)."""
        P = self.P[week]
        v0 = D.lorom_pc(DUB_VIDEO[0])
        video = set(range(v0, v0 + DUB_VIDEO[1]))
        starts = sorted(pc for pc, *_ in D.sweep(orig, cdl))
        import bisect
        inside, entries = set(P) | video, []
        for o in sorted(P):
            if o - 1 in P or not cdl[o] & D.CODE:
                continue
            i = bisect.bisect_right(starts, o) - 1
            if i < 0 or starts[i] < o - 3:
                continue
            s0 = starts[i]
            op, m, mode, length, opd = D.decode(orig, s0, cdl[s0])
            if s0 + length <= o:
                continue
            entries.append((s0, cdl[s0] & (D.MF | D.XF)))
            e = o
            while e in P:
                e += 1
            # the logged instructions the change overlaps, to where they end
            k = s0
            while k < e:
                op, m, mode, length, opd = D.decode(orig, k, cdl[k])
                inside.update(range(k, k + length))
                k += length
        for o in video:
            cdl[o] = 0
        flags = {o: cdl[o] for o in inside}
        for o in inside:
            if cdl[o] & D.CODE:
                cdl[o] = 0
        entries += [(D.lorom_pc(DUB_ENTRY), D.MF | D.XF), (D.lorom_pc(DUB_IRQ), D.MF | D.XF),
                    (D.lorom_pc(DUB_RESET), D.MF | D.XF)]
        marked = trace(rom, cdl, sorted(set(entries)), inside)
        lost = sorted(o for o in inside if flags[o] & D.CODE and o not in marked)
        left = sorted(o for o in P if o not in marked and not flags.get(o, 0) & D.CODE
                      and rom[o] not in (0x00, 0xEA) and o not in video)
        return marked, left, lost
