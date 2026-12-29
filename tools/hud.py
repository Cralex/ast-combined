"""Timeless: the hidden clock (docs/merge-plan.md 5ad), per file (option bit TIMELESS).

The clockhide patch (patches/timeless/) hides the clock, the "-TIME-" text, and moves the magic
meter up to where the clock was. It rewrites about 20 places in the HUD code of bank $8A, which
is shared between weeks. Here the same picture comes from two hooks that run only for files with
the option:

- Play screen. The HUD strip is built in WRAM at $7E:C780-$C90D and uploaded to VRAM by the NMI
  ($80:8D29, one copy per week). The clock is a 6x3 cell block at $C78A and the magic meter a
  6x3 cell block at $C882 (the half magic tag and the meter's bar are the cells the game
  redraws). The hook replaces that upload: for a file with the option it copies the meter's
  block over the clock's, blanks the meter's own block (tile $207F), uploads, and puts the meter's
  block back, so the game keeps drawing the meter where it always did. Both the clock and "-TIME-"
  are in the covered block.
- Pause screen. The clock's tiles are the label $7E:16CA (4 cells) and the digits $170A and
  $174A (5 cells each), written by $8A:D6BA; its last store is `STA $174E : SEP #$30 : RTS`
  at $8A:D79D (weeks 3-4) or D79F (weeks 1-2). The hook blanks those cells (the patch's values)
  after it.
- The minute chime ($80:8AB3: LDA #$06 : STA $012E) is not played.
"""
import dis65816 as D
from weekswitch import Asm, BEQ, BNE, JMP, JSR
import options as OP
from bosses import cpu

BLANK = 0x207F
# The NMI's time: on a frame where the game also has an upload job due ($17, cleared by the NMI
# each frame; job 1 is the pause menu's 2 KB tilemap), the NMI ran past the end of vblank and
# the top lines of the screen stayed black (the originals too, a little less). The HUD upload
# ($16 stays set while the HUD is shown, the NMI doesn't clear it) waits for the next frame
# then, never two frames running. DEFER, the flag for that, is a spare byte of DMA channel 7
# ($43xF, read/write, unused by the hardware and by every week).
DEFER = 0x00437F
NMI_BLOCK = bytes.fromhex('a516f01cae19028e1621a280c78e0243a97e8d0443a28e018e0543a9018d0b42')
PAUSE_TAIL = bytes.fromhex('8d4e17e23060')
CHIME = bytes.fromhex('a9068d2e01')
WRAM = 0x7E0000
METER = 0xC882                                   # 3 rows x 6 cells, rows 64 bytes apart
CLOCK = 0xC78A
PAUSE_CELLS = [0x16CA + 2 * k for k in range(4)] + [0x170A + 2 * k for k in range(5)] + [0x174A + 2 * k for k in range(5)]


def find(W, pc_lo, pc_hi, pat):
    """File offsets in LoROM range [pc_lo, pc_hi) of W's ROM where pat is."""
    r, out, i = W.rom, [], pc_lo
    while True:
        i = r.find(pat, i, pc_hi)
        if i < 0:
            return out
        out.append(i); i += 1


def install(out, weeks, alloc, read_opts):
    """Hooks for the play screen, the pause screen and the chime in every week. Returns report lines."""
    report = []

    def put(make):
        n = len(make(0x808000))
        f, c = alloc(n)
        out[f:f + n] = make(c)
        return c

    cells = [(METER + 64 * r + 2 * c, CLOCK + 64 * r + 2 * c) for r in range(3) for c in range(6)]

    def nmi_stub(org):                           # JSL from $80:8D29: M8 X16, replaces LDA $16 ... STA $420B
        a = Asm(org)
        a(0x08, 0xE2, 0x20)                      # PHP : SEP #$20
        a.long(0xAF, 0x000016); a((BNE, 'go'), (JMP, 'done'))   # LDA $0016 : BEQ done (as the original)
        a('go:'); a.long(0xAF, 0x000017); a((BEQ, 'now'))        # a job due this frame ($17)?
        a.long(0xAF, DEFER); a((BNE, 'now'))                    # ... and not delayed last frame:
        a(0xA9, 0x01); a.long(0x8F, DEFER); a((JMP, 'done'))    # delay the HUD to the next frame
        a('now:', 0xA9, 0x00); a.long(0x8F, DEFER)
        a.long(0x22, read_opts); a(0x29, OP.TIMELESS, (BNE, 'on'), (JMP, 'plain'))
        a('on:')
        a(0xC2, 0x30)                            # REP #$30
        for old, new in cells:                   # the meter's block over the clock's
            a.long(0xAF, WRAM | old); a.long(0x8F, WRAM | new)
        a(0xA2, BLANK & 0xFF, BLANK >> 8)        # LDX #$207F
        for old, _ in cells:                     # stash the meter's block on the stack, blank it
            a.long(0xAF, WRAM | old); a(0x48, 0x8A); a.long(0x8F, WRAM | old)
        a(0xE2, 0x20, (JSR, 'dma'))              # SEP #$20 : upload
        a(0xC2, 0x30)
        for old, _ in reversed(cells):
            a(0x68); a.long(0x8F, WRAM | old)
        a(0x28, 0x6B)                            # PLP : RTL
        a('plain:', (JSR, 'dma'), 'done:', 0x28, 0x6B)
        a('dma:', 0xC2, 0x10)                    # REP #$10 (M8 X16)
        a(0xAE, 0x19, 0x02, 0x8E, 0x16, 0x21)    # LDX $0219 : STX $2116
        a(0xA2, 0x80, 0xC7, 0x8E, 0x02, 0x43)    # LDX #$C780 : STX $4302
        a(0xA9, 0x7E, 0x8D, 0x04, 0x43)          # LDA #$7E : STA $4304
        a(0xA2, 0x8E, 0x01, 0x8E, 0x05, 0x43)    # LDX #$018E : STX $4305
        a(0xA9, 0x01, 0x8D, 0x0B, 0x42, 0x60)    # LDA #$01 : STA $420B : RTS
        return a.done()
    s = put(nmi_stub)
    for W in weeks:
        at = find(W, 0, 0x8000, NMI_BLOCK)
        assert len(at) == 1, f'hud: week {W.week}: NMI upload block'
        o = W.image_offset(at[0])
        if o is None or bytes(out[o:o + 32]) != NMI_BLOCK:
            raise SystemExit(f'hud: week {W.week}: NMI upload block not in the image')
        out[o:o + 6] = b'\x22' + s.to_bytes(3, 'little') + b'\x80\x1a'
        report.append(f'week {W.week}: play screen upload ${cpu(o):06X}')

    def pause_stub(org):                         # JSL from the routine's last store: M16 X16
        a = Asm(org)
        a(0x8D, 0x4E, 0x17)                      # STA $174E (DB as the caller's)
        a(0x08, 0x48, 0xE2, 0x20)                # PHP : PHA : SEP #$20
        a.long(0x22, read_opts); a(0x29, OP.TIMELESS, (BEQ, 'out'))
        a(0xC2, 0x30, 0xA9, BLANK & 0xFF, BLANK >> 8)
        for c in PAUSE_CELLS:
            a.long(0x8F, WRAM | c)
        a('out:', 0xC2, 0x20, 0x68, 0x28)        # REP #$20 : PLA : PLP
        a(0xE2, 0x30, 0x6B)                      # SEP #$30 : RTL
        return a.done()
    s = put(pause_stub)
    done = set()
    for W in weeks:
        at = find(W, 0x0A << 15, 0x0B << 15, PAUSE_TAIL)
        assert len(at) == 1, f'hud: week {W.week}: pause tail'
        o = W.image_offset(at[0])
        if o in done:                            # a shared copy, hooked already
            continue
        if o is None or bytes(out[o:o + 6]) != PAUSE_TAIL:
            raise SystemExit(f'hud: week {W.week}: pause tail not in the image')
        done.add(o)
        out[o:o + 6] = b'\x22' + s.to_bytes(3, 'little') + b'\x60\xea'
        report.append(f'week {W.week}: pause screen ${cpu(o):06X}')

    def chime_stub(org):                         # JSL from $80:8AB2: M8, replaces LDA #$06 : STA $012E
        a = Asm(org)
        a(0x08, 0xE2, 0x20)                      # PHP : SEP #$20
        a.long(0x22, read_opts); a(0x29, OP.TIMELESS, (BNE, 'quiet'))
        a(0x28, 0xA9, 0x06, 0x8D, 0x2E, 0x01, 0x6B)
        a('quiet:', 0x28, 0x6B)
        return a.done()
    s = put(chime_stub)
    for W in weeks:
        at = find(W, 0, 0x8000, CHIME)
        assert len(at) == 1, f'hud: week {W.week}: chime'
        o = W.image_offset(at[0])
        if o is None or bytes(out[o:o + 5]) != CHIME:
            raise SystemExit(f'hud: week {W.week}: chime not in the image')
        out[o:o + 5] = b'\x22' + s.to_bytes(3, 'little') + b'\xea'
        report.append(f'week {W.week}: minute chime ${cpu(o):06X}')
    return report
