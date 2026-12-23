"""Per-file options (docs/merge-plan.md, section 5ab).

The options live in save RAM next to the week switch's bytes ($0F00-$1FFF is never used by
any week, tools/weekswitch.py), not in the file's $500-byte block: a week change runs the
game's "new week" path, which resets parts of the file. There is one file, so these bytes
belong to it.

    OPTS = 'O' 'P' bits ~bits      (anything else reads as 0: every option off)

Saves from before the options have random bytes there, so they read as all off.
The bits are picked on the new-game menus (held in SEL until START) and written when START
makes the file (weekswitch.new_stub). Game code reads them with the routine read_stub
installs: JSL to it, and A (low byte) holds the bits; P is kept.
"""
from weekswitch import Asm, BNE, SRAM

OPTS = SRAM + 0x1E10
SEL = 0x7EFFF4          # the bits being picked on the menus (no week uses $7EFFF3-$7EFFF5)
MQ = 0x01               # Master Quest indoors (tools/rooms.py)
BOSSES = 0x02           # stronger bosses (tools/bosses.py)
TIMELESS = 0x04         # the last minute loops (tools/timeless.py)
ITEMFIX = 0x08          # Item Fix, weeks 3-4 (tools/itemfix.py)
MAGIC = 0x10            # the 1/4 magic meter, weeks 2-4 (tools/magic.py)
NAMES = {'mq': MQ, 'bosses': BOSSES, 'timeless': TIMELESS, 'itemfix': ITEMFIX, 'magic': MAGIC}


def write(a):
    """8-bit A: SEL -> OPTS (the file just made)."""
    a.long(0xAF, SEL); a.long(0x8F, OPTS + 2); a(0x49, 0xFF); a.long(0x8F, OPTS + 3)
    a(0xA9, ord('O')); a.long(0x8F, OPTS); a(0xA9, ord('P')); a.long(0x8F, OPTS + 1)


def read_stub(org):
    """JSL: A low byte = the file's option bits (0 unless OPTS checks out). P is kept; with
    16-bit A the high byte is 0."""
    a = Asm(org)
    a(0x08, 0xC2, 0x20, 0xA9, 0x00, 0x00, 0xE2, 0x20)       # PHP : A = 0 (both bytes) : SEP #$20
    a.long(0xAF, OPTS); a(0xC9, ord('O'), (BNE, 'off'))
    a.long(0xAF, OPTS + 1); a(0xC9, ord('P'), (BNE, 'off'))
    a.long(0xAF, OPTS + 3); a(0x49, 0xFF); a.long(0xCF, OPTS + 2); a((BNE, 'off'))
    a(0x28, 0x6B)                                            # A = ~~bits = bits : PLP : RTL
    a('off:', 0xA9, 0x00, 0x28, 0x6B)
    return a.done()


def parse(s):
    """'mq,bosses' -> bits (build option --options, for testing before the menu pages)."""
    bits = 0
    for k in filter(None, (s or '').split(',')):
        if k not in NAMES:
            raise SystemExit(f'--options: unknown option {k!r} (known: {", ".join(NAMES)})')
        bits |= NAMES[k]
    return bits
