"""Week switching at run time: one image plays every week in turn.

Three pieces, all in free space in week 4's banks (fast ROM):

- Reset ($00:FFA5) runs a selector before any week's code. It picks week 1 unless save RAM
  holds a file ($0412/$0413 = $55 $55, the identifiers every week writes) of week 1-4 at
  $0414. Then it runs the save's week, or the week after it when the finish marker says the
  file has finished that week. The marker is 4 bytes at $1FF0 ($0F00-$1FFF is never used):
  'W' 'K' week ~week. It stores the week in $7FFFF9 and jumps to that week's own reset code
  (which stores the same number again at $80:8041).
- NMI ($00:FFA1) and IRQ ($00:FFA9) go to the running week's handler, by $7FFFF9.
- Weeks 1-3 end on a still picture ($B3:F1B7 starts an endless loop, the music still playing).
  As it appears, the finish marker for the running week is written, so switching off there
  also leads to the next week. The picture then stays until any button is pressed (all
  released first); the picture and the music fade out, the sound driver goes back to its IPL
  loader ($FF, as the game sends before each later upload) and the CPU resets into the
  selector. The next week loads the file through the game's own path for a save from another
  week (checked at its file screen: the backup at $0500 is made and the file restored with
  progress kept, as when a save was copied between the original ROMs).

The game saves when the week's time runs out (minute $38), before the ending, so the file is
current when the marker is written. Week 4 ends as before (no next week).
"""

SRAM = 0xA06000          # save RAM offset 0 in the merged image ($70:0000 in the originals)
MARK = SRAM + 0x1FF0     # save RAM $0F00-$1FFF: never used by any week ($0A00-$0EFF is a scratch copy)
WEEK = 0x7FFFF9
END_SITE = 0xB3F1B7      # weeks 1-3: CLI : LDX #$0030, then the endless loop at $F1BB
END_BYTES = bytes.fromhex('58a23000')


class Asm:
    """Just enough of an assembler: bytes, labels, 8-bit branches, absolute JSR."""

    def __init__(self, org):
        self.org, self.b, self.labels, self.fix = org, bytearray(), {}, []

    def __call__(self, *items):
        for x in items:
            if isinstance(x, str) and x.endswith(':'):
                self.labels[x[:-1]] = self.org + len(self.b)
            elif isinstance(x, tuple):            # (opcode, label): branch or JSR to label
                op, lab = x
                self.b.append(op)
                self.fix.append((len(self.b), op, lab))
                self.b += b'\0\0' if op == 0x20 else b'\0'
            else:
                self.b += bytes(x) if isinstance(x, (bytes, list)) else bytes([x])
        return self

    def long(self, op, addr):
        self.b += bytes([op]) + addr.to_bytes(3, 'little')

    def done(self):
        for at, op, lab in self.fix:
            t = self.labels[lab]
            if op == 0x20:
                assert t >> 16 == self.org >> 16
                self.b[at:at + 2] = (t & 0xFFFF).to_bytes(2, 'little')
            else:
                d = t - (self.org + at + 1)
                assert -128 <= d <= 127, lab
                self.b[at] = d & 0xFF
        return bytes(self.b)


BNE, BEQ, BCC, BCS, BMI, BPL, JSR = 0xD0, 0xF0, 0x90, 0xB0, 0x30, 0x10, 0x20


def selector(org, resets, default):
    """resets: week -> CPU address of its reset code."""
    a = Asm(org)
    a(0x78, 0x38, 0xFB)                       # SEI : SEC : XCE (emulation: 8-bit A, X, Y)
    a(0xA2, default)                          # LDX #default
    a.long(0xAF, SRAM + 0x412); a(0xC9, 0x55, (BNE, 'go'))
    a.long(0xAF, SRAM + 0x413); a(0xC9, 0x55, (BNE, 'go'))
    a.long(0xAF, SRAM + 0x414)
    a(0xC9, 0x01, (BCC, 'go'), 0xC9, 0x05, (BCS, 'go'))
    a(0xAA)                                   # TAX: the save's week
    a.long(0xCF, MARK + 2); a((BNE, 'go'))    # finished week = the save's week?
    a(0xC9, 0x04, (BCS, 'go'))                # week 4 has no next week
    a.long(0xAF, MARK); a(0xC9, ord('W'), (BNE, 'go'))
    a.long(0xAF, MARK + 1); a(0xC9, ord('K'), (BNE, 'go'))
    a.long(0xAF, MARK + 2); a(0x49, 0xFF); a.long(0xCF, MARK + 3); a((BNE, 'go'))
    a(0xE8)                                   # INX: the next week
    a('go:', 0x8A); a.long(0x8F, WEEK)        # TXA : STA $7FFFF9
    for w, t in sorted(resets.items()):
        if w != default:
            a(0xC9, w, (BNE, f'n{w}')); a.long(0x5C, t); a(f'n{w}:')
    a.long(0x5C, resets[default])             # also any week not in this image
    return a.done()


def dispatch(org, handlers, default):
    """NMI or IRQ: PHP : SEP #$20 : PHA, pick by $7FFFF9, PLA : PLP : JML handler."""
    a = Asm(org)
    a(0x08, 0xE2, 0x20, 0x48); a.long(0xAF, WEEK)
    for w, t in sorted(handlers.items()):
        if w != default:
            a(0xC9, w, (BNE, f'n{w}'), 0x68, 0x28); a.long(0x5C, t); a(f'n{w}:')
    a(0x68, 0x28); a.long(0x5C, handlers[default])
    return a.done()


def end_screen(org, select):
    """Entered from the end picture with M 8-bit, X 16-bit, NMI off, joypad auto-read on."""
    a = Asm(org)
    a(0xE2, 0x30)                             # SEP #$30
    a(0xA9, ord('W')); a.long(0x8F, MARK)     # finish marker first: switching off here counts
    a(0xA9, ord('K')); a.long(0x8F, MARK + 1)
    a.long(0xAF, WEEK); a.long(0x8F, MARK + 2)
    a(0x49, 0xFF); a.long(0x8F, MARK + 3)
    a(0xA2, 0x20, 'w0:', (JSR, 'frame'), 0xCA, (BNE, 'w0'))     # half a second first
    a('rel:', (JSR, 'frame'), 0xAD, 0x18, 0x42, 0x0D, 0x19, 0x42, (BNE, 'rel'))   # all released
    a('prs:', (JSR, 'frame'), 0xAD, 0x18, 0x42, 0x0D, 0x19, 0x42, (BEQ, 'prs'))   # then any press
    a(0xA9, 0xF1, 0x8D, 0x40, 0x21)           # LDA #$F1 : STA $2140 (music fade, as $012C does)
    a(0xA0, 0x0F)                             # LDY #$0F: brightness
    a('fd:', 0xA2, 0x04, 'fd1:', (JSR, 'frame'), 0xCA, (BNE, 'fd1'))
    a(0x88, 0x98, 0x8D, 0x00, 0x21, (BNE, 'fd'))                # DEY : TYA : STA $2100
    a(0xA9, 0x80, 0x8D, 0x00, 0x21)           # force blank
    a(0xA2, 0x50, 'w1:', (JSR, 'frame'), 0xCA, (BNE, 'w1'))     # let the music finish fading
    # sound driver back to the IPL loader: the reset code's upload waits for $BBAA
    a(0xA9, 0xFF, 0x8D, 0x40, 0x21, 0xA2, 0x00)
    a('ipl:', (JSR, 'frame'), 0xAD, 0x40, 0x21, 0xC9, 0xAA, (BNE, 'ipl2'))
    a(0xAD, 0x41, 0x21, 0xC9, 0xBB, (BEQ, 'ready'))
    a('ipl2:', 0xCA, (BNE, 'ipl'))
    a('ready:')
    a.long(0x5C, select)
    a('frame:', 0xAD, 0x12, 0x42, (BMI, 'frame'))               # out of vblank
    a('f2:', 0xAD, 0x12, 0x42, (BPL, 'f2'))                     # into the next vblank
    a('f3:', 0xAD, 0x12, 0x42, 0x4A, (BCS, 'f3'))               # joypad read done
    a(0x60)
    return a.done()


def install(out, alloc, resets, nmis, irqs, end_sites, default, fixed=None):
    """alloc(size) -> (file offset, CPU address). resets/nmis/irqs: week -> CPU address.
    end_sites: file offsets of the low weeks' END_SITE. fixed: always boot this week (testing).
    Returns a dict of the CPU addresses used."""
    def put(make, *args):
        size = len(make(0x808000, *args))     # same size wherever it goes (in one bank)
        o, cpu = alloc(size)
        code = make(cpu, *args)
        out[o:o + len(code)] = code
        return cpu
    sel = put(selector_fixed, resets[fixed], fixed) if fixed else put(selector, resets, default)
    nmi = put(dispatch, nmis, default)
    irq = put(dispatch, irqs, default)
    end = put(end_screen, sel)
    for at, tgt in ((0xFFA1, nmi), (0xFFA5, sel), (0xFFA9, irq)):
        o = 0x400000 + at
        assert out[o] == 0x5C, f'unexpected vector stub at $00:{at:04X}'
        out[o + 1:o + 4] = tgt.to_bytes(3, 'little')
    for o in end_sites:
        assert bytes(out[o:o + 4]) == END_BYTES, f'end screen at {o:06X}: {bytes(out[o:o + 4]).hex()}'
        out[o] = 0x5C
        out[o + 1:o + 4] = end.to_bytes(3, 'little')
    return {'select': sel, 'nmi': nmi, 'irq': irq, 'end': end}


def selector_fixed(org, target, week):
    a = Asm(org)
    a(0x78, 0x38, 0xFB, 0xA9, week); a.long(0x8F, WEEK); a.long(0x5C, target)
    return a.done()


TICK = bytes.fromhex('c220affaff7f3ad013afffff7f1a22')     # $80:F8E5 in every week: the clock


def quick_end(out, alloc, weeks):
    """Testing: the clock jumps to its last minute ($37) at its first tick, so every week ends
    within about a minute of play. The tick ($80:F8E7, LDA $7FFFFA : DEC, then the minute goes
    up when that count reaches 0) runs only while the clock runs, so the intro, slides and
    file screens are left alone. Returns the stub's CPU address and the number of sites."""
    a = Asm(0)
    a(0xE2, 0x20); a.long(0xAF, 0x7FFFFF)    # SEP #$20 : LDA $7FFFFF
    a(0xC9, 0x37, (BCS, 'late'), 0xA9, 0x37); a.long(0x8F, 0x7FFFFF)
    a('late:', 0xC2, 0x20); a.long(0xAF, 0x7FFFFA)   # REP #$20 : LDA $7FFFFA (as replaced)
    a(0x6B)                                   # RTL
    code = a.done()
    o, cpu = alloc(len(code))
    out[o:o + len(code)] = code
    n, i = 0, out.find(TICK)
    while i >= 0:
        out[i + 2:i + 6] = b'\x22' + cpu.to_bytes(3, 'little')   # JSL stub over LDA $7FFFFA
        n, i = n + 1, out.find(TICK, i + 1)
    assert n == weeks, f'clock tick found {n} times, not once in each of {weeks} weeks'
    return cpu, n
