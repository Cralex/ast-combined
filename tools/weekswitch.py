"""Week switching at run time: one image plays every week in turn.

All in free space in week 4's banks (fast ROM); see docs/merge-plan.md 5n-5p.

- Reset ($00:FFA5) runs a selector before any week's code: a week requested by the day select,
  else week 1 with no file ($0412/$0413 = $55 $55 and $0414 = 1-4 mark one), else the save's
  week, the next week when the finish marker says it is done, or the furthest week reached if
  that is later. It stores the week in $7FFFF9 and jumps to that week's reset code.
- NMI ($00:FFA1) and IRQ ($00:FFA9) go to the running week's handler, by $7FFFF9.
- The finish marker ('W' 'K' week ~week at save RAM $1FF0) is written at the week-end save,
  on the first frame of the ending. Weeks 1-3 end on a still picture ($B3:F1B7): it now waits
  for a button, fades the picture and music, returns the sound driver to its IPL loader and
  resets into the selector. The next week loads the file through the game's own path for a
  save from another week (progress kept).
- The autosave waits for a loaded file and the file menus move on Up/Down. Select + START on
  the file menu (with a save) opens the day select; choosing another week, or a new game
  outside week 1, restarts straight into play in that week (intro and menu skipped).
"""

SRAM = 0xA06000          # save RAM offset 0 in the merged image ($70:0000 in the originals)
MARK = SRAM + 0x1FF0     # save RAM $0F00-$1FFF: never used by any week ($0A00-$0EFF is a scratch copy)
REQ = SRAM + 0x1FF4      # week request from the week select: 'R' 'Q' week ~week (one shot)
FAR = SRAM + 0x1FF8      # furthest week the file has reached: 'F' 'W' week ~week
VARS = SRAM + 0x1C00     # week select: $1C00-$1DFF saved menu rows, $1E00 cursor, $1E02/4 pad
AUTO = SRAM + 0x1E08     # 'A' 'S' week ~week: this boot came from a request, go straight into play
NEWF = SRAM + 0x1E0C     # 1: a file was just made on the BOY / GIRL menu (cleared at reset)
GEN = SRAM + 0x1E0D      # the file's boy/girl byte ($001C), kept across a restart
PICK = SRAM + 0x1E0E     # the week select's result: 0 = back, else the week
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
    """Just enough of an assembler: bytes, labels, 8-bit branches, absolute JSR and JMP."""

    def __init__(self, org):
        self.org, self.b, self.labels, self.fix = org, bytearray(), {}, []

    def __call__(self, *items):
        for x in items:
            if isinstance(x, str) and x.endswith(':'):
                assert x[:-1] not in self.labels, f'label {x[:-1]} twice'
                self.labels[x[:-1]] = self.org + len(self.b)
            elif isinstance(x, tuple):            # (opcode, label): branch or JSR to label
                op, lab = x
                self.b.append(op)
                self.fix.append((len(self.b), op, lab))
                self.b += b'\0\0' if op in (0x20, 0x4C) else b'\0'
            else:
                self.b += bytes(x) if isinstance(x, (bytes, list)) else bytes([x])
        return self

    def long(self, op, addr):
        self.b += bytes([op]) + addr.to_bytes(3, 'little')

    def done(self):
        for at, op, lab in self.fix:
            t = self.labels[lab]
            if op in (0x20, 0x4C):
                assert t >> 16 == self.org >> 16
                self.b[at:at + 2] = (t & 0xFFFF).to_bytes(2, 'little')
            else:
                d = t - (self.org + at + 1)
                assert -128 <= d <= 127, lab
                self.b[at] = d & 0xFF
        return bytes(self.b)


BNE, BEQ, BCC, BCS, BMI, BPL, BRA, JSR, JMP = 0xD0, 0xF0, 0x90, 0xB0, 0x30, 0x10, 0x80, 0x20, 0x4C


def valid(a, at, k1, k2, fail):
    """Check a 4-byte record k1 k2 week ~week at save RAM address `at`; leaves A = week."""
    a.long(0xAF, at); a(0xC9, ord(k1), (BNE, fail))
    a.long(0xAF, at + 1); a(0xC9, ord(k2), (BNE, fail))
    a.long(0xAF, at + 2); a(0x49, 0xFF); a.long(0xCF, at + 3); a((BNE, fail))
    a.long(0xAF, at + 2)


def put_record(a, at, k1, k2):
    """Write k1 k2 X ~X at `at` (8-bit)."""
    a(0xA9, ord(k1)); a.long(0x8F, at)
    a(0xA9, ord(k2)); a.long(0x8F, at + 1)
    a(0x8A); a.long(0x8F, at + 2); a(0x49, 0xFF); a.long(0x8F, at + 3)


# When a week's file screen gets a file from another week (the next week after a week ends, or
# a week chosen in the week select), it copies the main copy ($0000-$04FF) to the backup
# ($0500-$09FF), clears the main copy and loads the file from the backup into RAM ($7EF000).
# The main copy is written again when play starts. Until then the file is only in the backup
# and in RAM, so the menu looks at RAM. After a reset in that window, or a restart from the day
# select on that menu, the file screen would copy the empty main copy over the backup and lose
# the file, so the selector first copies the backup back to the main copy (the state the file
# screen saw the first time).
BACKUP = 0x500
FILE = 0x7EF000                            # the loaded file in RAM ($7EF412: identifiers)


def selector(org, resets, default):
    """resets: week -> CPU address of its reset code. In order: a week request from the week
    select (used once); no file: `default`; else the save's week, or when the marker says it is
    finished the next week, or the furthest week reached if that is later (after a replay).
    The furthest week is then raised to the week chosen (direct page $00 is scratch: D = 0 at
    reset, and the reset code clears that RAM)."""
    a = Asm(org)
    a(0x78, 0x38, 0xFB)                       # SEI : SEC : XCE (emulation: 8-bit A, X, Y)
    a(0xA9, 0x00); a.long(0x8F, MINUTE)       # minute 0 until a file is loaded (see CLEAR_MINUTE)
    a.long(0x8F, NEWF)
    # the file only in the backup (see BACKUP): copy it back first, for a request too
    a.long(0xAF, SRAM + 0x412); a(0xC9, 0x55, (BNE, 'bak'))
    a.long(0xAF, SRAM + 0x413); a(0xC9, 0x55, (BNE, 'bak'))
    a.long(0xAF, SRAM + 0x414); a(0xC9, 0x01, (BCC, 'bak'), 0xC9, 0x05, (BCC, 'req'))
    a('bak:'); a.long(0xAF, SRAM + BACKUP + 0x412); a(0xC9, 0x55, (BNE, 'req'))
    a.long(0xAF, SRAM + BACKUP + 0x413); a(0xC9, 0x55, (BNE, 'req'))
    a.long(0xAF, SRAM + BACKUP + 0x414); a(0xC9, 0x01, (BCC, 'req'), 0xC9, 0x05, (BCS, 'req'))
    a(0x18, 0xFB, 0xC2, 0x10, 0xA2, 0x00, 0x00)   # CLC : XCE : REP #$10 : LDX #0
    a('cp:'); a.long(0xBF, SRAM + BACKUP); a.long(0x9F, SRAM)  # backup -> main, as before the
    a(0xE8, 0xE0, 0x00, 0x05, (BNE, 'cp'))                      # file screen cleared it
    a(0xE2, 0x10, 0x38, 0xFB)                 # SEP #$10 : SEC : XCE
    a('req:')
    valid(a, REQ, 'R', 'Q', 'noreq')
    a(0xC9, 0x01, (BCC, 'noreq'), 0xC9, 0x05, (BCS, 'noreq'))
    a(0xAA, 0xA9, 0x00); a.long(0x8F, REQ)    # TAX : clear the request
    put_record(a, AUTO, 'A', 'S')             # ... and go straight into play
    a((JMP, 'far'))
    a('noreq:', 0xA9, 0x00); a.long(0x8F, AUTO)
    a(0xA2, default)                          # LDX #default
    a.long(0xAF, SRAM + 0x412); a(0xC9, 0x55, (BNE, 'nofile'))
    a.long(0xAF, SRAM + 0x413); a(0xC9, 0x55, (BNE, 'nofile'))
    a.long(0xAF, SRAM + 0x414)
    a(0xC9, 0x01, (BCC, 'nofile'), 0xC9, 0x05, (BCC, 'file'))
    a('nofile:', (JMP, 'go'))                 # no file: the default week, furthest unchanged
    a('file:', 0xAA)                          # TAX: the save's week
    a.long(0xCF, MARK + 2); a((BNE, 'far'))   # finished week = the save's week?
    a(0xC9, 0x04, (BCS, 'far'))               # week 4 has no next week
    valid(a, MARK, 'W', 'K', 'far')
    a.long(0xAF, SRAM + 0x4FF); a(0xC9, 0x06, (BNE, 'far'))   # ... and the file's minute is the
                                              # 6 the week-end save stores (else a stray marker)
    a(0xE8)                                   # INX: the next week
    valid(a, FAR, 'F', 'W', 'far')            # back to the furthest week if that is later
    a(0xC9, 0x05, (BCS, 'far'))
    a(0x85, 0x00, 0xE4, 0x00, (BCS, 'far'), 0xA6, 0x00)   # STA $00 : CPX $00 : BCS : LDX $00
    a('far:')                                 # furthest = max(furthest, X)
    valid(a, FAR, 'F', 'W', 'setfar')
    a(0xC9, 0x05, (BCS, 'setfar'))
    a(0x85, 0x00, 0xE4, 0x00, (BCC, 'go'))    # X < furthest: keep it
    a('setfar:')
    put_record(a, FAR, 'F', 'W')
    a('go:', 0x8A); a.long(0x8F, WEEK)       # TXA : STA $7FFFF9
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
# The hook replaces the save RAM store right after LDA #6, which only the minute-$38 path runs:
# $80:F930 runs at every minute, and in week 1 its BCC (minute < $38) lands on the following
# STA $7EF4FF, so a marker there was written from minute 7 on and a reset moved to the next week.
# The stub also checks the minute ($7FFFFF, stored before the game's own CMP #$38) and does
# nothing below $38: in play testing (2026-12-19) a week 1 file got the marker at minute $0F or
# earlier, with no known path there; a stray jump into the zero fill before the stub would run
# BRKs (each RTI resumes two bytes on) into it.
WEEK_END = rb'\xa9\x06(?:\x00)?(\x8f\xff\x64\xa0)\x8f\xff\xf4\x7e'


def week_end_stub(org):
    """JSL here instead of STA $A064FF: from minute $38 on, writes the marker and does the
    store (with the caller's A and P); below it, nothing. Keeps A and P."""
    a = Asm(org)
    a(0x08, 0xC2, 0x20, 0x48, 0xE2, 0x20)     # PHP : REP #$20 : PHA : SEP #$20
    a.long(0xAF, MINUTE); a(0xC9, 0x38, (BCC, 'out'))   # LDA $7FFFFF : CMP #$38 : BCC out
    mark(a)
    a(0xC2, 0x20, 0x68, 0x28)                 # REP #$20 : PLA : PLP
    a(0x8F, 0xFF, 0x64, 0xA0, 0x6B)           # STA $A064FF (as replaced) : RTL
    a('out:', 0xC2, 0x20, 0x68, 0x28, 0x6B)   # REP #$20 : PLA : PLP : RTL
    return a.done()


# Game start ($8C:E85F on, one copy per week) copies the week to the file: LDA $7FFFF9 :
# STA $A06414 : STA $7EF414 (16-bit). From then on the file belongs to this week's play, so the
# finish marker (which says "the file's week has ended") is cleared there. Without that, a marker
# left from an earlier ending of a week stayed valid while that week was replayed with the day
# select, and a reset during the replay moved the file on as if the week had just ended: to the
# furthest week, whose file screen then carried the file over and cleared it.
GAME_START = bytes.fromhex('aff9ff7f8f1464a08f14f47e')


def game_start_stub(org):
    a = Asm(org)
    a(0xA9, 0x00, 0x00); a.long(0x8F, MARK); a.long(0x8F, MARK + 2)   # LDA #0 : clear the marker
    a.long(0xAF, WEEK); a(0x6B)                                        # LDA $7FFFF9 : RTL
    return a.done()


# The file menu (A4:8569 new file: boy or girl; A4:899E saved file: START or ERASE) moves its
# cursor on Select ($0021 & $20, new presses). Up or Down ($08, $04) do it instead.
MENU_KEY = bytes.fromhex('ad2100292000d00280e8')

# ERASE ($A4:8A40 with the cursor on it) clears save RAM $0002-$1001 and returns to the file
# screen (JML $8C:E75A). The stub also clears the finish marker, the week request, the
# furthest week and the just-made flag. A new game after it starts on week 1 (menu_stub).
ERASE = rb'\x9f\x00\x60\xa0\xca\xca\xe0\x00\x00\xd0\xf5\x5c(...)'


def erase_stub(org, back):
    a = Asm(org)
    a(0xE2, 0x30, 0xA9, 0x00)                 # SEP #$30 : LDA #0
    for at in (MARK, REQ, FAR, AUTO):
        for k in range(4):
            a.long(0x8F, at + k)
    a.long(0x8F, NEWF)
    a(0xC2, 0x30); a.long(0x5C, back)         # REP #$30 : JML (as replaced)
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

# Week select. On the file menu, START with Select held (cursor on START, or on the new-file
# menu) opens a list of the four weeks in the menu box; Up/Down choose, START or A confirm,
# B goes back. Confirming stores a request (REQ) and restarts: the selector runs that week,
# whose file screen loads the file (a save from another week keeps its progress) or, with no
# file, starts a new game there. The menu's 32x32 tilemap is built at $7F:0000 and uploaded
# every frame by $A4:8800 (DMA of $800 bytes to VRAM $0000); its font: digits at $01-$0A,
# A B C E G I K L M N O P R S T U W Y at $18-$29, V D F X at $33-$36, the cursor $14-$17
# (2x2), the box sides $30. NMI is off in the menu; it waits on $4212 itself.
LABEL = 'DAY'                              # what the list calls a week (the game says "today")
FONT = {**{c: 0x18 + i for i, c in enumerate('ABCEGIKLMNOPRSTUWY')},
        **{c: 0x33 + i for i, c in enumerate('VDFX')}, ' ': 0x00}
ROW0, ROWS = 15, 8                         # list rows 15, 17, 19, 21 (the cursor takes 2 rows)
COL = 16                                   # text column (as START); the cursor at 13-14
MENU_HOOK = 0x8A43                         # saved file: START, after its sound (7 NOPs)
MENU_BACK, MENU_LOOP = 0x8A4A, 0x899E      # ... the original continuation, the menu loop
NEW_HOOK = 0x8610                          # new file (BOY / GIRL): START (8 NOPs)
NEW_BACK, NEW_LOOP = 0x8618, 0x8569


def week_ui(org):
    """JSL with any mode. Returns with PICK = the week chosen, or 0 (menu redrawn) after B."""
    a = Asm(org)
    cur, old, new = VARS + 0x200, VARS + 0x202, VARS + 0x204
    base = 0x7F0000 + ROW0 * 64
    a(0x08, 0xE2, 0x20, 0xC2, 0x10)            # PHP : SEP #$20 : REP #$10
    a(0xA2, 0xFF, 0x01)                        # LDX #$01FF: save the rows, then clear them
    a('sv:'); a.long(0xBF, base); a.long(0x9F, VARS); a(0xA9, 0x00); a.long(0x9F, base)
    a(0xCA, (BPL, 'sv'))
    for r in range(ROWS):                      # the box's sides
        a(0xA9, 0x30); a.long(0x8F, base + r * 64 + 2 * 2); a.long(0x8F, base + r * 64 + 29 * 2)
    for k in range(4):
        for i, c in enumerate(f'{LABEL} {k + 1}'):
            t = FONT[c] if not c.isdigit() else int(c) + 1
            if t:
                a(0xA9, t); a.long(0x8F, base + k * 128 + (COL + i) * 2)
    a.long(0xAF, WEEK); a(0x3A, 0x29, 0x03); a.long(0x8F, cur)   # cursor on the running week
    a((JSR, 'cursor'))
    a(0xC2, 0x20, 0xAD, 0x18, 0x42); a.long(0x8F, old); a(0xE2, 0x20)   # held now: not new
    a('loop:', (JSR, 'frame'))
    a.long(0xAF, new + 1); a(0x29, 0x08, (BEQ, 'nup'))           # Up: cursor - 1
    a(0xA9, 0x00, (JSR, 'curs2')); a.long(0xAF, cur); a(0x3A, (BRA, 'moved'))
    a('nup:'); a.long(0xAF, new + 1); a(0x29, 0x04, (BEQ, 'ndn'))   # Down: cursor + 1
    a(0xA9, 0x00, (JSR, 'curs2')); a.long(0xAF, cur); a(0x1A)
    a('moved:', 0x29, 0x03); a.long(0x8F, cur)
    a((JSR, 'cursor'), (JSR, 'sound'), (JMP, 'loop'))
    a('ndn:'); a.long(0xAF, new + 1); a((BPL, 'nb'), (JMP, 'back'))   # B: back to the menu
    a('nb:', 0x29, 0x10, (BNE, 'go'))                             # Start
    a.long(0xAF, new); a((BMI, 'go'), (JMP, 'loop'))              # A
    a('go:')
    a.long(0xAF, cur); a(0x1A); a.long(0x8F, PICK); a(0x28, 0x6B)   # PICK = cursor + 1 : PLP : RTL
    a('back:', 0xA2, 0xFF, 0x01)                                  # restore the rows
    a('rs:'); a.long(0xBF, VARS); a.long(0x9F, base); a(0xCA, (BPL, 'rs'))
    # the START sound ($2C to port 2) plays again only if the port changes first
    a(0xA9, 0x00, 0x8D, 0x42, 0x21); a.long(0x8F, PICK)
    a(0x28, 0x6B)                                                 # PLP : RTL
    # cursor: draw ($14-$17) at the cursor's entry; curs2 with A = 0 erases (A = first tile)
    a('cursor:', 0xA9, 0x14)
    a('curs2:', 0x48)                                             # PHA
    a.long(0xAF, cur); a(0xC2, 0x20, 0x29, 0xFF, 0x00)
    a(0x0A, 0x0A, 0x0A, 0x0A, 0x0A, 0x0A, 0x0A)                   # * 128
    a(0x69, (ROW0 * 64 + 13 * 2) & 0xFF, (ROW0 * 64 + 13 * 2) >> 8, 0xAA, 0xE2, 0x20)   # (carry clear)
    a(0x68)                                                       # PLA: first tile or 0
    for k, off in enumerate((0, 2, 64, 66)):
        a.long(0x9F, 0x7F0000 + off)
        if k < 3:
            a(0xF0, 0x01, 0x1A)                                   # BEQ +1 : INC (0 stays 0)
    a(0x60)
    # sound: as $A4:8840 (the menu's cursor sound)
    a('sound:'); a.long(0xAF, 0x7FFFC3); a((BNE, 'so2'))
    a(0xA9, 0x20, 0x8D, 0x43, 0x21, 0xA9, 0x01); a.long(0x8F, 0x7FFFC3); a(0x60)
    a('so2:', 0xA9, 0x60, 0x8D, 0x43, 0x21, 0xA9, 0x00); a.long(0x8F, 0x7FFFC3); a(0x60)
    # frame: as $A4:8800 and $A4:F000 (upload the tilemap, then read the pad)
    a('frame:', 0xAD, 0x12, 0x42, (BMI, 'frame'))
    a('fv:', 0xAD, 0x12, 0x42, (BPL, 'fv'))                       # vblank
    a('fj:', 0xAD, 0x12, 0x42, 0x4A, (BCC, 'fj'))                 # joypad read starts
    a('fk:', 0xAD, 0x12, 0x42, 0x4A, (BCS, 'fk'))                 # ... and ends
    a(0xA9, 0x80, 0x8D, 0x15, 0x21, 0xC2, 0x20, 0x9C, 0x16, 0x21)  # $2115 = $80, $2116 = 0
    a(0xA9, 0x01, 0x18, 0x8D, 0x00, 0x43)                         # $4300/1 = $01 $18
    a(0x9C, 0x02, 0x43, 0xA9, 0x00, 0x08, 0x8D, 0x05, 0x43)       # from $0000, $800 bytes
    a(0xE2, 0x20, 0xA9, 0x7F, 0x8D, 0x04, 0x43, 0xA9, 0x01, 0x8D, 0x0B, 0x42)   # bank $7F, go
    a(0xC2, 0x20); a.long(0xAF, old); a(0x49, 0xFF, 0xFF, 0x2D, 0x18, 0x42); a.long(0x8F, new)
    a(0xAD, 0x18, 0x42); a.long(0x8F, old); a(0xE2, 0x20, 0x60)
    return a.done()


def menu_stub(org, ui, back, loop, leave, switch):
    """START on the saved-file menu (cursor on START). A save means the loaded file's identifiers
    ($7EF412/$7EF413 = $55, written when a game starts) or a file just made on BOY / GIRL.
    - Select held and a save: the week select. The running week starts at once; another week
      restarts straight into play there (request + AUTO).
    - No save (a new game) outside week 1: restart straight into play on week 1.
    - Otherwise: the game's own START. `switch` False (--boot builds): never restart."""
    a = Asm(org)
    a(0xE2, 0x30)                             # SEP #$30
    a.long(0xAF, 0x7EFFFF); a((BNE, 'normal'))   # cursor on ERASE
    a(0xA2, 0x01)                             # X = 1: a save
    a.long(0xAF, FILE + 0x412); a(0xC9, 0x55, (BNE, 'nosave'))   # the loaded file (BACKUP)
    a.long(0xAF, FILE + 0x413); a(0xC9, 0x55, (BEQ, 'saved'))
    a('nosave:'); a.long(0xAF, NEWF); a(0xAA)  # X = 1 only if just made (shortcut allowed)
    a(0xA0, 0x00, (BRA, 'sel'))               # Y = 0: no save (a new game)
    a('saved:', 0xA0, 0x01)
    a('sel:'); a.long(0xAF, 0x7E0023); a(0x29, 0x20, (BEQ, 'plain'))   # Select held? ($23: held)
    a(0x8A, (BEQ, 'plain'))                   # not allowed without a save
    a.long(0x22, ui); a.long(0xAF, PICK); a((BNE, 'picked'))
    a.long(0x5C, loop)                        # B: back to the menu loop
    a('picked:'); a.long(0xCF, WEEK); a((BEQ, 'normal'))   # the running week: start now
    a((BRA, 'go'))
    a('plain:', 0x98, (BNE, 'normal'))        # a save: the game's own START
    a.long(0xAF, WEEK); a(0xC9, 0x01, (BEQ, 'normal'))     # new game on week 1: here
    a(0xA9, 0x01)
    a('go:')
    if switch:
        a(0xAA); put_record(a, REQ, 'R', 'Q')
        a(0x98, (BEQ, 'newg')); a.long(0xAF, FILE + 0x1C); a((BRA, 'gen'))   # the file's boy/girl
        a('newg:'); a.long(0xAF, SRAM + 0x1C)                  # (just picked on BOY / GIRL)
        a('gen:'); a.long(0x8F, GEN)
        a.long(0x5C, leave)
    a('normal:'); a.long(0x5C, back)
    return a.done()


def new_stub(org, back, options):
    """START on the BOY / GIRL menu: the file it makes counts as a save for the week select,
    and gets its options (tools/options.py: the bits picked on the menus if options, else
    none)."""
    import options as OP
    a = Asm(org)
    a(0xE2, 0x30, 0xA9, 0x01); a.long(0x8F, NEWF)
    if not options:
        a(0xA9, 0x00); a.long(0x8F, OP.SEL)
    OP.write(a)
    a.long(0x5C, back)
    return a.done()


# Straight into play after a restart that a request asked for (AUTO = the running week):
# - the intro slideshow is skipped: $82:816A (JML $A8:8000, one copy per week) goes where the
#   intro ends (PLA : PLP : LDA #$81 : STA $4200 : JML, to the message index);
# - the file menu ($A4:8000 per copy, entered from the file screen once the save is checked)
#   is skipped: the game's START action ($A4:8B00) runs at once, with the file's boy/girl
#   byte as it was before the restart. In the MSU-1 dub, the patch's menu setup ($A4:826A,
#   JSR $8C00 : JSR $8BD0) also puts the clock at minute 5 with 384 frames left ($7EF4FF and
#   $7FFFFF = 5, $7FFFFA = $0180), so play starts 6.4 seconds before minute 6, and the dub starts
#   its broadcast track on the tick to minute 6. The restart sets the clock the same way where
#   that code is there (MENU_CLOCK): without it the file loaded at minute 6 (where the skipped
#   intro left the clock), the tick never came and the dub stayed silent for the hour (play
#   testing, 2026-12-28). The other images have no such setup and are left as they were.
INTRO = rb'\x22\xb0\xa7.\x5c\x00\x80(.)'      # $82:8166: JSL $8EA7B0 : JML $A88000 (banks relocated: a week can have its own $A8)
MENU_ENTRY = bytes.fromhex('9c1042eaeae230')  # $A4:8000: STZ $4210 : NOP : NOP : SEP #$30
MENU_START = 0x8B00
MENU_CLOCK = bytes.fromhex('a9058ffff47e8fffff7fa9808ffaff7fa9018ffbff7f')   # minute 5, 384 frames (the dub's menu)


def is_auto(a, fail):
    valid(a, AUTO, 'A', 'S', fail)
    a.long(0xCF, WEEK); a((BNE, fail))


def intro_stub(org, intro, done):
    a = Asm(org)
    a(0xE2, 0x30)
    is_auto(a, 'intro')
    a(0xA9, 0x81, 0x8D, 0x00, 0x42); a.long(0x5C, done)
    a('intro:'); a.long(0x5C, intro)
    return a.done()


def entry_stub(org, start, back, clock):
    a = Asm(org)
    a(0x9C, 0x10, 0x42, 0xE2, 0x30)           # STZ $4210 (as replaced) : SEP #$30
    is_auto(a, 'menu')
    a(0xA9, 0x00); a.long(0x8F, AUTO)         # used once
    a.long(0xAF, GEN); a.long(0x8F, SRAM + 0x1C)
    a(0xA9, 0x01); a.long(0x8F, SRAM + 0x4FA)   # a file (as the menu's BOY / GIRL START sets)
    if clock:                                 # the clock as the dub's menu sets it
        a(0xA9, 0x05); a.long(0x8F, 0x7EF4FF); a.long(0x8F, MINUTE)
        a(0xA9, 0x80); a.long(0x8F, MINUTE - 5); a(0xA9, 0x01); a.long(0x8F, MINUTE - 4)
    a.long(0x5C, start)
    a('menu:'); a.long(0x5C, back)
    return a.done()


def cpu_of(o):
    """CPU address of file offset o in the 8 MB image, as the game runs it (weeks' banks at
    $80-$BF for the first 4 MB, $00-$3F for the second)."""
    bank = 0x80 | (o >> 16) if o < 0x400000 else (o - 0x400000) >> 16
    return bank << 16 | (o & 0xFFFF)


def install(out, alloc, resets, nmis, irqs, end_sites, default, weeks, fixed=None, options=False):
    """alloc(size) -> (file offset, CPU address). resets/nmis/irqs: week -> CPU address.
    end_sites: file offsets of the low weeks' END_SITE. weeks: how many weeks the image has.
    fixed: always boot this week (testing). options: the new-game menus set
    tools/options.py's SEL (else new files get no options). Returns a dict of the CPU
    addresses used."""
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
    gs = put(game_start_stub)
    n, i = 0, out.find(GAME_START)
    while i >= 0:
        out[i:i + 4] = b'\x22' + gs.to_bytes(3, 'little')
        n, i = n + 1, out.find(GAME_START, i + 1)
    assert n == weeks, f'game start found {n} times, not {weeks}'
    keys, copies = 0, set()
    i = out.find(MENU_KEY)
    while i >= 0:
        out[i + 4] = 0x0C
        if i & 0xFFFF == 0x8577:
            copies.add(i - 0x8577)
        keys, i = keys + 1, out.find(MENU_KEY, i + 1)
    assert keys >= 2 and keys == 2 * len(copies), f'file menu Select checks: {keys}'
    ui = put(week_ui)
    clocks = []
    for c in sorted(copies):
        assert bytes(out[c + MENU_HOOK:c + MENU_HOOK + 7]) == b'\xea' * 7, f'menu copy {c:06X}'
        assert bytes(out[c + NEW_HOOK:c + NEW_HOOK + 8]) == b'\xea' * 8, f'menu copy {c:06X}'
        assert bytes(out[c + 0x8000:c + 0x8007]) == MENU_ENTRY, f'menu copy {c:06X}: entry'
        clock = out.count(MENU_CLOCK, c + 0x8000, c + 0x10000)
        assert clock <= 1, f'menu copy {c:06X}: clock {clock} times'
        clocks.append(clock)
        stub = put(menu_stub, ui, cpu_of(c + MENU_BACK), cpu_of(c + MENU_LOOP), leave, not fixed)
        out[c + MENU_HOOK:c + MENU_HOOK + 4] = b'\x5c' + stub.to_bytes(3, 'little')
        stub = put(new_stub, cpu_of(c + NEW_BACK), options)
        out[c + NEW_HOOK:c + NEW_HOOK + 4] = b'\x5c' + stub.to_bytes(3, 'little')
        stub = put(entry_stub, cpu_of(c + MENU_START), cpu_of(c + 0x8005), clock)
        out[c + 0x8000:c + 0x8004] = b'\x5c' + stub.to_bytes(3, 'little')
    import fastrom
    intros = [m for m in re.finditer(INTRO, out, re.S)]
    # (a stray copy at $A2:8166 is reused later; the JML's bank: $A8 or a window's)
    intros = [m for m in intros if m.start() & 0xFFFF == 0x8166 and (m[1][0] == 0xA8 or m[1][0] < 0x40)]
    assert len(intros) >= weeks, f'intro jump: {[hex(m.start()) for m in intros]}'
    stubs = {}
    for m in intros:
        bank = m[1][0]
        if bank not in stubs:
            # the intro's return (fastrom.RETURN, its JML already pointed at fastrom's stub)
            # in that copy of $A8: week 4's bank, or a window
            lo = (bank & 0x3F) << 16 if bank >= 0x80 else 0x400000 + (bank << 16)
            rs = list(fastrom.RETURN.finditer(out, lo + 0x8000, lo + 0x10000))
            assert len(rs) == 1, f'intro return in ${bank:02X}'
            done = int.from_bytes(out[rs[0].end():rs[0].end() + 3], 'little')
            stubs[bank] = put(intro_stub, bank << 16 | 0x8000, done)
        out[m.start() + 5:m.start() + 8] = stubs[bank].to_bytes(3, 'little')
    erases = list(re.finditer(ERASE, out, re.S))
    assert erases, 'erase not found'
    for m in erases:
        back = int.from_bytes(m.group(1), 'little')
        stub = put(erase_stub, back)
        out[m.start(1):m.start(1) + 3] = stub.to_bytes(3, 'little')
    return {'select': sel, 'nmi': nmi, 'irq': irq, 'end': end, 'restart': leave, 'week_end': wend, 'autosave': save, 'game_start': gs,
            'week_select': ui, 'menus': len(copies), 'menu_clocks': sum(clocks), 'erases': len(erases)}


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


# The continue/results screen ($A6:8000, after the week's ending or a game over) uploads its font
# and palette with the screen off, then fades in (brightness 0 to 15, $A6:837D) before it builds
# its tilemap ($7F0000, copied to VRAM $0000 every frame from then on): during the fade BG1 (its
# only layer) shows the tilemap left in VRAM by the game, with the new font, as garbage. Before the
# fade, in the 5 NOPs after its wait for vblank (screen still off), the tilemap is cleared to
# $0000 (tile 0 of the font is empty, colour 0 black), so the fade shows a black screen.
RESULTS_FADE = rb'\xad\x12\x42\x29\x80\xf0\xf9\xea{5}\xa2\x00\x8e\x00\x21'


def results_blank(out, alloc, weeks):
    """Install the tilemap clear before the results screen's fade in every copy of it. Returns the
    stub's CPU address and the number of sites."""
    import re
    zo, zero = alloc(1)
    out[zo] = 0
    a = Asm(0)
    a(0x08, 0xE2, 0x20, 0xC2, 0x10)                     # PHP : SEP #$20 : REP #$10
    a(0xA9, 0x80, 0x8D, 0x15, 0x21)                     # VRAM increment after $2119
    a(0xA2, 0x00, 0x00, 0x8E, 0x16, 0x21)               # VRAM $0000 (BG1's tilemap)
    a(0xA2, 0x09, 0x18, 0x8E, 0x00, 0x43)               # DMA 0: fixed source, mode 1, to $2118
    a(0xA2, *(zero & 0xFFFF).to_bytes(2, 'little'), 0x8E, 0x02, 0x43)
    a(0xA9, zero >> 16, 0x8D, 0x04, 0x43)
    a(0xA2, 0x00, 0x08, 0x8E, 0x05, 0x43)               # 32x32 entries
    a(0xA9, 0x01, 0x8D, 0x0B, 0x42)
    a(0x28, 0x6B)                                       # PLP : RTL
    code = a.done()
    o, cpu = alloc(len(code))
    out[o:o + len(code)] = code
    sites = [m.start() for m in re.finditer(RESULTS_FADE, out, re.S)]
    for i in sites:
        out[i + 7:i + 12] = b'\x22' + cpu.to_bytes(3, 'little') + b'\xea'
    assert 1 <= len(sites) <= weeks, f'results fade found {len(sites)} times'
    return cpu, len(sites)

