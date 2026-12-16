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
MINUTE = 0x7FFFFF        # the clock's minute; $7FFFFA counts the frames left in it
# CLEAR_MINUTE: the autosave ($80:F760) runs at the start of every minute once the minute is 7
# or more. The reset code starts a minute ($7FFFFA = $0E10) but leaves the minute as it was, so
# after a reset past minute 7 the autosave ran on the title screen, with the game's RAM just
# cleared, and stored 0 health over the file (the originals do it too). The selector sets the
# minute to 0; loading the file sets it from the save.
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
    a(0xA9, 0x00); a.long(0x8F, MINUTE)       # minute 0 until a file is loaded (see CLEAR_MINUTE)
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


def frame_sub(a):
    """JSR frame: wait for the next vblank and the joypad read that follows it."""
    a('frame:', 0xAD, 0x12, 0x42, (BMI, 'frame'))               # out of vblank
    a('f2:', 0xAD, 0x12, 0x42, (BPL, 'f2'))                     # into the next vblank
    a('f3:', 0xAD, 0x12, 0x42, 0x4A, (BCS, 'f3'))               # joypad read done
    a(0x60)


def restart(org, select):
    """Fade the picture and the music out and reset into the selector. Any CPU mode; NMI is
    turned off here (the picture is faded directly through $2100)."""
    a = Asm(org)
    a(0x78, 0xE2, 0x30)                       # SEI : SEP #$30
    a(0xA9, 0x01, 0x8D, 0x00, 0x42)           # NMI off, joypad auto-read on
    a(0x9C, 0x0C, 0x42)                       # STZ $420C: no HDMA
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
    frame_sub(a)
    return a.done()


def mark(a):
    """Write the finish marker for the running week (8-bit A)."""
    a(0xA9, ord('W')); a.long(0x8F, MARK)
    a(0xA9, ord('K')); a.long(0x8F, MARK + 1)
    a.long(0xAF, WEEK); a.long(0x8F, MARK + 2)
    a(0x49, 0xFF); a.long(0x8F, MARK + 3)


def end_screen(org, leave):
    """Entered from the end picture with M 8-bit, X 16-bit, NMI off, joypad auto-read on."""
    a = Asm(org)
    a(0xE2, 0x30)                             # SEP #$30
    mark(a)                                   # (already written at the week-end save)
    a(0xA2, 0x20, 'w0:', (JSR, 'frame'), 0xCA, (BNE, 'w0'))     # half a second first
    a('rel:', (JSR, 'frame'), 0xAD, 0x18, 0x42, 0x0D, 0x19, 0x42, (BNE, 'rel'))   # all released
    a('prs:', (JSR, 'frame'), 0xAD, 0x18, 0x42, 0x0D, 0x19, 0x42, (BEQ, 'prs'))   # then any press
    a.long(0x5C, leave)
    frame_sub(a)
    return a.done()


# The week-end save: when the clock reaches minute $38 ($80:F930), the game stores minute 6 for
# the next week (to save RAM, then to $7EF4FF) and the ending starts. The finish marker is
# written there too, so a reset during the ending, the results or the end picture still leads
# to the next week. One copy per week (one runs in 8-bit mode and goes on to copy $635A).
WEEK_END = rb'\xa9\x06(?:\x00)?\x8f\xff\x64\xa0(\x8f\xff\xf4\x7e)'


def week_end_stub(org):
    """JSL here instead of STA $7EF4FF: does it, then writes the marker; keeps A and P."""
    a = Asm(org)
    a(0x8F, 0xFF, 0xF4, 0x7E)                 # STA $7EF4FF (as replaced)
    a(0x08, 0xC2, 0x20, 0x48, 0xE2, 0x20)     # PHP : REP #$20 : PHA : SEP #$20
    mark(a)
    a(0xC2, 0x20, 0x68, 0x28, 0x6B)           # REP #$20 : PLA : PLP : RTL
    return a.done()


# The file menu (A4:8569 new file: boy or girl; A4:899E saved file: START or ERASE) moves its
# cursor on Select ($0021 & $20, new presses). Up or Down ($08, $04) do it instead.
MENU_KEY = bytes.fromhex('ad2100292000d00280e8')

# ERASE ($A4:8A40 with the cursor on it) clears save RAM $0002-$1001 and returns to the file
# screen (JML $8C:E75A). The stub also clears the finish marker; outside week 1 it then
# restarts, and with no file the selector starts week 1, where a new game begins.
ERASE = rb'\x9f\x00\x60\xa0\xca\xca\xe0\x00\x00\xd0\xf5\x5c(...)'


def erase_stub(org, back, leave):
    a = Asm(org)
    a(0xE2, 0x30, 0xA9, 0x00)                 # SEP #$30 : LDA #0
    for k in range(4):
        a.long(0x8F, MARK + k)
    a.long(0xAF, WEEK); a(0xC9, 0x01, (BEQ, 'stay'))
    a.long(0x5C, leave)
    a('stay:', 0xC2, 0x30); a.long(0x5C, back)   # REP #$30 : JML (as replaced)
    return a.done()


# The autosave ($80:F760, at the start of each minute from minute 7) copies health, rupees and
# a few more values from the loaded file in RAM to save RAM. Right after a reset the game has
# cleared that RAM, and if the minute was 7 or more by then (the reset code sets it to 6 only
# when $7FFFEC is nonzero; the quick-end build raises it at once) the autosave stored 0 health
# over the file. Its read of the minute (F771: LDA $7FFFFF) now reads 0 while no file is
# loaded (max health $7EF36E = 0), so it waits for the file. One copy per week.
AUTOSAVE = bytes.fromhex('c230affaff7fc9100ef006e230ad2a0160afffff7f29ff00c90700')


def autosave_stub(org):
    a = Asm(org)
    a.long(0xAF, 0x7EF36E); a(0x29, 0xFF, 0x00, (BEQ, 'none'))   # LDA $7EF36E : AND #$00FF
    a.long(0xAF, MINUTE); a(0x6B)                                 # LDA $7FFFFF : RTL
    a('none:', 0xA9, 0x00, 0x00, 0x6B)                             # LDA #$0000 : RTL
    return a.done()


def install(out, alloc, resets, nmis, irqs, end_sites, default, weeks, fixed=None):
    """alloc(size) -> (file offset, CPU address). resets/nmis/irqs: week -> CPU address.
    end_sites: file offsets of the low weeks' END_SITE. weeks: how many weeks the image has.
    fixed: always boot this week (testing). Returns a dict of the CPU addresses used."""
    import re

    def put(make, *args):
        size = len(make(0x808000, *args))     # same size wherever it goes (in one bank)
        o, cpu = alloc(size)
        code = make(cpu, *args)
        out[o:o + len(code)] = code
        return cpu
    sel = put(selector_fixed, resets[fixed], fixed) if fixed else put(selector, resets, default)
    nmi = put(dispatch, nmis, default)
    irq = put(dispatch, irqs, default)
    leave = put(restart, sel)
    end = put(end_screen, leave)
    for at, tgt in ((0xFFA1, nmi), (0xFFA5, sel), (0xFFA9, irq)):
        o = 0x400000 + at
        assert out[o] == 0x5C, f'unexpected vector stub at $00:{at:04X}'
        out[o + 1:o + 4] = tgt.to_bytes(3, 'little')
    for o in end_sites:
        assert bytes(out[o:o + 4]) == END_BYTES, f'end screen at {o:06X}: {bytes(out[o:o + 4]).hex()}'
        out[o] = 0x5C
        out[o + 1:o + 4] = end.to_bytes(3, 'little')
    wend = put(week_end_stub)
    sites = [m.start(1) for m in re.finditer(WEEK_END, out, re.S)]
    assert len(sites) == weeks, f'week-end save found {len(sites)} times, not {weeks}'
    for o in sites:
        out[o:o + 4] = b'\x22' + wend.to_bytes(3, 'little')
    save = put(autosave_stub)
    n, i = 0, out.find(AUTOSAVE)
    while i >= 0:
        out[i + 17:i + 21] = b'\x22' + save.to_bytes(3, 'little')   # JSL over LDA $7FFFFF
        n, i = n + 1, out.find(AUTOSAVE, i + 1)
    assert n == weeks, f'autosave found {n} times, not {weeks}'
    keys = 0
    i = out.find(MENU_KEY)
    while i >= 0:
        out[i + 4] = 0x0C
        keys, i = keys + 1, out.find(MENU_KEY, i + 1)
    assert keys >= 2 and keys % 2 == 0, f'file menu Select checks: {keys}'
    erases = list(re.finditer(ERASE, out, re.S))
    assert erases, 'erase not found'
    for m in erases:
        back = int.from_bytes(m.group(1), 'little')
        stub = put(erase_stub, back, leave)
        out[m.start(1):m.start(1) + 3] = stub.to_bytes(3, 'little')
    return {'select': sel, 'nmi': nmi, 'irq': irq, 'end': end, 'restart': leave, 'week_end': wend, 'autosave': save,
            'menus': keys, 'erases': len(erases)}


def selector_fixed(org, target, week):
    a = Asm(org)
    a(0x78, 0x38, 0xFB, 0xA9, 0x00); a.long(0x8F, MINUTE)
    a(0xA9, week); a.long(0x8F, WEEK); a.long(0x5C, target)
    return a.done()


TICK = bytes.fromhex('c220affaff7f3ad013afffff7f1a22')     # $80:F8E5 in every week: the clock


def quick_end(out, alloc, weeks):
    """Testing: the clock jumps to its last minute ($37) at its first tick, so every week ends
    within about a minute of play. The tick ($80:F8E7, LDA $7FFFFA : DEC, then the minute goes
    up when that count reaches 0) also runs in the reset code, before a file is loaded; the
    autosave waits for a file (AUTOSAVE), so that does no harm. Returns the stub's CPU address and the number of sites."""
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
