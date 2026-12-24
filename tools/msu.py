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
from bosses import cpu
from sword import ips, only, Sites
from weekswitch import Asm, BEQ, BNE, BRA, BCC, BCS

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
