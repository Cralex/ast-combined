"""The new-game options page (docs/merge-plan.md, section 5ab).

On the new-game menu ($A4), START on the character row (tools/mascots.py) no longer makes the
file at once: it opens this page, on the same screen:

        MASTER QUEST          OFF
        STRONGER BOSSES       OFF
        TIMELESS              OFF
        EXTRA ITEMS           OFF
        MAGIC UPGRADE         OFF
        START

The words are in the cartridge's language (tools/uitext.py).

Up/Down move the fairy, Left/Right or A switch the option under it, START (or A on START)
makes the file with these options (tools/options.py: SEL, written by weekswitch.new_stub),
B goes back to the character row. These options are locked once the file exists.

The menu loop ($A4:8569 JSR $8800, the tilemap upload, then $856C: START?) gets a hook at
$856C that runs this page while it is open (PAGE != 0), else goes on as before.
The menu font gains H, J, Q and Z in blank tiles $37-$3A, and Ä, Ö and Ü (the German patch's
letters, for every build) in $3D-$3F.
"""
from weekswitch import Asm, BEQ, BNE, BMI, BPL, BRA, JMP, FONT
import options as OP
import uitext as UT

PAGE = 0x7EFFF3          # 0: the character row; n: this page, the fairy on item n - 1
ITEMS = [('MASTER QUEST', OP.MQ), ('STRONGER BOSSES', OP.BOSSES), ('TIMELESS', OP.TIMELESS),
         ('EXTRA ITEMS', OP.ITEMFIX), ('MAGIC UPGRADE', OP.MAGIC)]
ROW0, ROW_STEP, START_GAP = 11, 2, 0     # first item's row; START (row 21) as the items
FAIRY_COL, LABEL_COL, VALUE_COL = 5, 8, 25
CLEAR_ROWS, CLEAR_COLS = range(10, 23), range(3, 29)   # 22: the fairy's lower half on START
LOOP_HOOK = 0x856C       # LDA $0021 : AND #$0010 (6 bytes) : BEQ : JMP $8610 (START)
NEW_START = 0x8610       # START: weekswitch's new-file stub, then the file is made
KEY_TEST = 0x8577        # the character row's direction test (tools/mascots.py)
LOOP = 0x8569            # JSR $8800 (tilemap upload, frame wait)
MENU_BASE = None         # file offset of $A4:8000, set by install (its hook hides find_menus' bytes)
MENU_BASES = []          # every copy's (MENU_BASE is the first)

# 6 wide, 1 inside, 7 outline, like the font's other letters
GLYPHS = {
    'H': ['777777..', '717717..', '717717..', '711117..', '717717..', '717717..', '717717..', '777777..'],
    'J': ['...777..', '...717..', '...717..', '...717..', '777717..', '717717..', '771177..', '.7777...'],
    'Q': ['.7777...', '771177..', '717717..', '717717..', '717717..', '717117..', '771117..', '.77777..'],
    'Z': ['777777..', '711117..', '777717..', '..7177..', '.7177...', '717777..', '711117..', '777777..'],
}
GLYPH_TILE = 0x37
UMLAUTS = {     # the German patch's menu letters
    'Ä': ['777777..', '717717..', '771177..', '717717..', '711117..', '717717..', '717717..', '777777..'],
    'Ö': ['777777..', '717717..', '771177..', '717717..', '717717..', '717717..', '771177..', '.7777...'],
    'Ü': ['777777..', '717717..', '777777..', '717717..', '717717..', '717717..', '771177..', '.7777...'],
}
UMLAUT_TILE = 0x3D       # after tools/optionspage.py's tilde and cedilla ($3B, $3C)
DASH = 0x2C              # the menu font's '-'


def font():
    f = dict(FONT)
    f.update({c: GLYPH_TILE + i for i, c in enumerate(GLYPHS)})
    f.update({c: UMLAUT_TILE + i for i, c in enumerate(UMLAUTS)})
    f['-'] = DASH
    return f


def lang_x(a, read, offs):
    """8-bit M/X in; out 8-bit M, 16-bit X = the language's block in a uitext.table (offs: its
    offsets' address; read: the language read routine, or None: English only)."""
    if read is None:
        a(0xC2, 0x10, 0xA2, 0x00, 0x00)
        return
    a.long(0x22, read); a(0xC2, 0x30, 0x29, 0xFF, 0x00, 0x0A, 0xAA)
    a.long(0xBF, offs); a(0xAA, 0xE2, 0x20)


def copy(a, src, dst, n):
    """8-bit A, 16-bit X: n tiles from src + X to the tilemap at dst."""
    for k in range(n):
        a.long(0xBF, src + k); a.long(0x8F, dst + 2 * k)


def tile_4bpp(rows):
    t = bytearray(32)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            v = 0 if ch == '.' else int(ch)
            for p in range(4):
                if v >> p & 1:
                    t[(p >> 1) * 16 + 2 * y + (p & 1)] |= 0x80 >> x
    return bytes(t)


def cell(row, col):
    return 0x7F0000 + row * 64 + col * 2


def find_menus(out):
    """File offsets of $A4:8000 in the image: one copy of the menu bank, or one per week where the
    weeks' copies differ (tools/msu.py's dub)."""
    loop = bytes.fromhex('200088ad2100291000f0034c1086')   # JSR $8800 : LDA $0021 : AND #$0010 : BEQ : JMP $8610
    found, i = [], out.find(loop)
    while i >= 0:
        assert i & 0xFFFF == LOOP, 'menu loop'
        found.append(i - (LOOP - 0x8000))
        i = out.find(loop, i + 1)
    assert found, 'menu loop'
    return found


def install(out, alloc, draw, read=None, langs=('en',)):
    """alloc(size) -> (file offset, CPU address); draw: tools/mascots.py's character row
    routine (JSL, A = character); read: the language read routine (tools/optionspage.py's
    make_read) and langs its languages. Returns the hook's CPU address."""
    global MENU_BASE, MENU_BASES
    fnt = font()
    MENU_BASES = find_menus(out)
    MENU_BASE = MENU_BASES[0]
    cpu = lambda o: ((0x80 | o >> 16) if o < 0x400000 else ((o - 0x400000) >> 16)) << 16 | (o & 0xFFFF)
    for base in MENU_BASES:
        tiles = base + 0x1000              # $A4:9000: the menu's tiles
        for i, c in enumerate(GLYPHS):
            o = tiles + 32 * (GLYPH_TILE + i)
            assert not any(out[o:o + 32]), f'tile ${GLYPH_TILE + i:02X} is not blank'
            out[o:o + 32] = tile_4bpp(GLYPHS[c])
        for i, c in enumerate(UMLAUTS):
            o = tiles + 32 * (UMLAUT_TILE + i)
            assert not any(out[o:o + 32]), f'tile ${UMLAUT_TILE + i:02X} is not blank'
            out[o:o + 32] = tile_4bpp(UMLAUTS[c])

    def put(make, *args):
        size = len(make(0x808000, *args))
        fo, org = alloc(size)
        code = make(org, *args)
        assert len(code) == size
        out[fo:fo + size] = code
        return org

    n = len(ITEMS)
    rows = [ROW0 + ROW_STEP * i for i in range(n)] + [ROW0 + ROW_STEP * n + START_GAP]

    width = VALUE_COL - LABEL_COL - 1
    parts = [(label, width) for label, _ in ITEMS] + [('START', width), ('ON', 3), ('OFF', 3)]
    data, starts = UT.table(langs if read else ('en',), fnt, parts)
    words, offs = put(lambda org: data), put(lambda org: starts)
    at = {en: sum(w for _, w in parts[:k]) for k, (en, _) in enumerate(parts)}

    def clear(org):                  # any mode: rows 10-22 blank, then 8-bit M/X
        a = Asm(org)
        a(0xC2, 0x30, 0xA9, 0x00, 0x00)
        for r in CLEAR_ROWS:
            a(0xA2, CLEAR_COLS[0] * 2 & 0xFF, 0x00)
            a(f'c{r}:'); a.long(0x9F, cell(r, 0)); a(0xE8, 0xE8, 0xE0, CLEAR_COLS[-1] * 2 + 2, 0x00, (BNE, f'c{r}'))
        a(0xE2, 0x30, 0x6B)
        return a.done()
    f_clear = put(clear)
    fairy = put(lambda org: bytes(b for r in rows for b in (cell(r, FAIRY_COL) & 0xFFFF).to_bytes(2, 'little')))

    def page(org):                   # 8-bit M/X: draw the page
        a = Asm(org)
        a.long(0x22, f_clear)
        lang_x(a, read, offs)
        for (label, bit), r in zip(ITEMS, rows):
            copy(a, words + at[label], cell(r, LABEL_COL), width)
            a.long(0xAF, OP.SEL); a(0x29, bit, (BEQ, f'off{r}'))
            copy(a, words + at['ON'], cell(r, VALUE_COL), 3); a((BRA, f'v{r}'))
            a(f'off{r}:'); copy(a, words + at['OFF'], cell(r, VALUE_COL), 3)
            a(f'v{r}:')
        copy(a, words + at['START'], cell(rows[-1], LABEL_COL), width)
        a(0xE2, 0x30)
        a.long(0xAF, PAGE); a(0x3A, 0x0A, 0xAA)                  # X = (PAGE - 1) * 2
        a(0xC2, 0x30); a.long(0xBF, fairy); a(0xAA, 0xE2, 0x20)  # X = the fairy's cell
        for t, d in ((0x14, 0), (0x15, 2), (0x16, 64), (0x17, 66)):
            a(0xA9, t); a.long(0x9F, 0x7F0000 + d)
        a(0xE2, 0x30, 0x6B)
        return a.done()
    f_page = put(page)

    def sound(a):                    # as $A4:8840, without its JSR $8800 (the loop does it)
        a.long(0xAF, 0x7FFFC3); a((BNE, 's2'))
        a(0xA9, 0x20, 0x8D, 0x43, 0x21, 0xA9, 0x01); a.long(0x8F, 0x7FFFC3); a((BRA, 's3'))
        a('s2:', 0xA9, 0x60, 0x8D, 0x43, 0x21, 0xA9, 0x00); a.long(0x8F, 0x7FFFC3)
        a('s3:')

    def hook(org, a4):               # from $A4:856C (the copy in bank a4), 16-bit M/X
        a = Asm(org)
        a(0xE2, 0x30)
        a.long(0xAF, PAGE); a((BNE, 'opts'))
        a.long(0xAF, 0x7E0021); a(0x29, 0x10, (BEQ, 'keys'))
        a(0xA9, 0x01); a.long(0x8F, PAGE)                        # START: open the page
        a('redraw:'); a.long(0x22, f_page)
        a('snd:'); sound(a)
        a('loop:', 0xC2, 0x30); a.long(0x5C, a4 | LOOP)
        a('keys:', 0xC2, 0x30); a.long(0x5C, a4 | KEY_TEST)
        a('opts:'); a.long(0xAF, 0x7E0021)
        a(0x89, 0x10, (BNE, 'start'))
        a(0x89, 0x80, (BNE, 'back'))
        a(0x89, 0x08, (BNE, 'up'))
        a(0x89, 0x04, (BNE, 'down'))
        a(0x89, 0x03, (BNE, 'toggle'))
        a.long(0xAF, 0x7E0020); a(0x89, 0x80, (BNE, 'abtn'), (JMP, 'loop'))   # A ($20: A X L R, new presses, from $A4:F000)
        a('abtn:')
        a.long(0xAF, PAGE); a(0xC9, n + 1, (BNE, 'toggle'))
        a('start:', 0xA9, 0x00); a.long(0x8F, PAGE)
        a.long(0x22, f_clear)          # the game draws the file row, START and ERASE over what is there
        a(0xC2, 0x30); a.long(0x5C, a4 | NEW_START)
        a('back:', 0xA9, 0x00); a.long(0x8F, PAGE); a.long(0x22, f_clear)
        a.long(0xAF, 0x7EFFFE); a.long(0x22, draw); a((JMP, 'snd'))
        a('up:'); a.long(0xAF, PAGE); a(0x3A, (BNE, 'set')); a(0xA9, n + 1, (BRA, 'set'))
        a('down:'); a.long(0xAF, PAGE); a(0x1A, 0xC9, n + 2, (BNE, 'set')); a(0xA9, 0x01)
        a('set:'); a.long(0x8F, PAGE); a((JMP, 'redraw'))
        a('toggle:'); a.long(0xAF, PAGE); a(0x3A, 0xAA, 0xE0, n, (BMI, 'flip'), (JMP, 'loop'))
        a('flip:')
        a.long(0xBF, bits); a.long(0x4F, OP.SEL); a.long(0x8F, OP.SEL); a((JMP, 'redraw'))
        return a.done()
    bits = put(lambda org: bytes(b for _, b in ITEMS))
    first = None
    for base in MENU_BASES:
        h = put(hook, cpu(base) & 0xFF0000)
        first = first or h
        o = base + (LOOP_HOOK - 0x8000)
        assert bytes(out[o:o + 6]) == bytes.fromhex('ad2100291000'), 'menu START test'
        out[o:o + 6] = b'\x5c' + h.to_bytes(3, 'little') + b'\xea\xea'
    return first
