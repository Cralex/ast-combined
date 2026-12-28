"""The OPTIONS page on the saved-file menu, and the cartridge's language (docs/merge-plan.md 5af).

The saved-file menu ($A4:8900, one copy) gets a third item:

        START               row 17
        ERASE               row 19 (was 20)
        OPTIONS             row 21

Up/Down move the fairy over the three (wrapping); START on START or ERASE goes on as before
(tools/weekswitch.py's menu stub, the week select with Select held); START on OPTIONS opens
the page in the menu box:

        OPTIONS              row 8, in place of the box's MENU title
        LANGUAGE     ENGLISH row 10
        SUBTITLES    ON      rows 12-19
        MUSIC        ON
        GRAB ITEMS   ON
        SMASH POTS   ON
        HURRICANE    OFF
        LAMP BURNS   OFF
        MAPLE        OFF
        GREEN AGINAH OFF

        BACK                 row 21

Up/Down move the fairy (wrapping); Left/Right or A change the line under it; B, START or A on
BACK go back to the menu. The menu rows are saved in save RAM while the page is open and put
back after. The words (OPTIONS in the menu too) are in the cartridge's language
(tools/uitext.py), redrawn when it changes.

The language is one setting for the whole cartridge, not part of the file (it changes no save
data, and ERASE leaves it):  LANG = 'L' 'G' n ~n  in save RAM ($1E14, next to the options;
$0F00-$1FFF is never used by any week). Anything else reads as 0, English. Game code reads it
with the routine read_stub installs (JSL; A low byte = the language; P kept).
A change calls the routine at CHANGE (an RTL until tools/lang.py puts its JML there).

Every setting on this page belongs to the cartridge in the same way. The others are bits in
SETTINGS = 'C' 'S' bits ~bits  ($1E18); anything else reads as DEFAULT (the sword's grab and
pots on, the others 0; a record saved before a bit existed has it 0). SUBTITLES and
MUSIC show ON when their bit is 0 (the bits mean "off"), so they start on. Game code reads
them with the routine settings_stub makes (JSL; A low byte = the bits; P kept; with 16-bit A
the high byte is 0). They take effect at once (tools/sword.py and tools/looks.py read them
where they act).
"""
from weekswitch import Asm, BEQ, BNE, BPL, BRA, BCS, JMP, SRAM
import newgame as NG
import options as OP
import uitext as UT

LANG = SRAM + 0x1E14
SETTINGS = SRAM + 0x1E18
GRAB = 0x01              # the sword picks up items (tools/sword.py)
POTS = 0x02              # the sword smashes pots, from the second sword on (tools/sword.py)
HURRICANE = 0x04         # the hurricane spin, week 4, with the Master Sword (tools/sword.py)
LAMP = 0x08              # the lamp's flame burns enemies (tools/sword.py)
MAPLE = 0x10             # Maple as the witch's assistant (tools/looks.py)
AGINAH = 0x20            # Aginah in green (tools/looks.py)
NOSUBS = 0x40            # no broadcast subtitles (tools/looks.py)
NOMUSIC = 0x80           # no music in play (tools/looks.py)
DEFAULT = GRAB | POTS
TOGGLES = (('SUBTITLES', NOSUBS, True), ('MUSIC', NOMUSIC, True),     # (label, bit, ON when 0)
           ('GRAB ITEMS', GRAB, False), ('SMASH POTS', POTS, False), ('HURRICANE', HURRICANE, False),
           ('LAMP BURNS', LAMP, False), ('MAPLE', MAPLE, False), ('GREEN AGINAH', AGINAH, False))
STATE = 0x7EFFF5         # 0: the menu; n: the page, fairy on its line n (LANGUAGE, the TOGGLES, BACK)
CURSOR = 0x7EFFFF        # the menu's cursor (0 START, 1 ERASE; 2 OPTIONS added here)
BACKUP = SRAM + 0x1800   # rows 8-22 while the page is open ($3C0 bytes, to $1BBF)
PAGE_ROWS = range(8, 23)           # the box's rows (8: MENU; 22: the lower half of the fairy on OPTIONS)
ITEM_ROWS = (17, 19, 21)             # START, ERASE, OPTIONS
TEXT_COL, CURSOR_COL = 16, 13
DRAW_ERASE = 0x8950      # 8 x (LDA #t : STA $7F0520+2k): ERASE on row 20
INIT_END = 0x8998        # LDA #$00 : STA $7EFFFF (6 bytes): the cursor on START
KEYS = 0x89A1            # LDA $0021 : AND #$0010 : BEQ : JMP $8A40 (11 bytes, 16-bit M/X)
LOOP, START = 0x899E, 0x8A40
TITLE_ROW, LANG_ROW, BACK_ROW = 8, 10, 21
TOGGLE_ROWS = tuple(range(12, 20))
LINES = (LANG_ROW,) + TOGGLE_ROWS + (BACK_ROW,)
LABEL_COL, VALUE_COL, FAIRY_COL = 6, 21, 3
LABEL_W, TITLE_COL, WORD_W = VALUE_COL - LABEL_COL - 1, 12, 8     # WORD_W: OPTIONS, the title and the menu item
TILDE, CEDILLA = 0x3B, 0x3C          # menu tiles (blank in the original)


def glyph(inner, rows):
    """A mark in the menu font's style: inner pixels 1, an outline of 7 around them."""
    g = [['.'] * 8 for _ in range(8)]
    for x, y in inner:
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if 0 <= x + dx < 8 and 0 <= y + dy < 8 and (x + dx, y + dy) not in inner:
                    g[y + dy][x + dx] = '7'
        g[y][x] = '1'
    assert all(y in rows for _, y in inner)
    return [''.join(r) for r in g]


MARKS = {
    TILDE: glyph({(1, 6), (2, 5), (3, 6), (4, 5)}, range(4, 8)),     # above the N, bottom rows
    CEDILLA: glyph({(3, 1), (4, 2), (3, 3), (2, 3)}, range(0, 5)),   # below the C, top rows
}
NAMES = {'en': 'ENGLISH', 'es': 'ESPAN~OL', 'fr': 'FRANC,AIS', 'de': 'DEUTSCH', 'ja': 'NIHONGO'}


def name_tiles(s, fnt):
    """'ESPAN~OL' -> three 8-tile rows (above, the name, below): '~' puts a tilde over the
    letter before it, ',' a cedilla under it."""
    above, mid, below = [0] * 8, [], [0] * 8
    for c in s:
        if c == '~':
            above[len(mid) - 1] = TILDE
        elif c == ',':
            below[len(mid) - 1] = CEDILLA
        else:
            mid.append(fnt[c] if c != ' ' else 0)
    assert len(mid) <= 8, s
    return above + mid + [0] * (8 - len(mid)) + below


def write(a):
    """8-bit A = the language: store the record."""
    a.long(0x8F, LANG + 2); a(0x49, 0xFF); a.long(0x8F, LANG + 3)
    a(0xA9, ord('L')); a.long(0x8F, LANG); a(0xA9, ord('G')); a.long(0x8F, LANG + 1)


def write_settings(a):
    """8-bit A = the bits: store the record."""
    a.long(0x8F, SETTINGS + 2); a(0x49, 0xFF); a.long(0x8F, SETTINGS + 3)
    a(0xA9, ord('C')); a.long(0x8F, SETTINGS); a(0xA9, ord('S')); a.long(0x8F, SETTINGS + 1)


def settings_stub(org):
    """JSL: A low byte = the cartridge's settings bits (DEFAULT unless SETTINGS checks out); P
    kept; with 16-bit A the high byte is 0, with 8-bit A it is kept (options.reader)."""
    a = Asm(org)

    def body(a):
        a.long(0xAF, SETTINGS); a(0xC9, ord('C'), (BNE, 'off'))
        a.long(0xAF, SETTINGS + 1); a(0xC9, ord('S'), (BNE, 'off'))
        a.long(0xAF, SETTINGS + 3); a(0x49, 0xFF); a.long(0xCF, SETTINGS + 2); a((BNE, 'off'))
        a((BRA, 'ret'))
        a('off:', 0xA9, DEFAULT)
    OP.reader(a, body)
    return a.done()


def read_stub(org, count, default=0):
    """JSL: A low byte = the language (default unless LANG checks out and is below count); P kept;
    with 16-bit A the high byte is 0, with 8-bit A it is kept (options.reader)."""
    a = Asm(org)

    def body(a):
        a.long(0xAF, LANG); a(0xC9, ord('L'), (BNE, 'off'))
        a.long(0xAF, LANG + 1); a(0xC9, ord('G'), (BNE, 'off'))
        a.long(0xAF, LANG + 3); a(0x49, 0xFF); a.long(0xCF, LANG + 2); a((BNE, 'off'))
        a(0xC9, count, (BCS, 'off'))
        a((BRA, 'ret'))
        a('off:', 0xA9, default)
    OP.reader(a, body)
    return a.done()


def cell(row, col):
    return 0x7F0000 + row * 64 + col * 2


def make_read(out, alloc, langs, default=0):
    """The language read routine (read_stub) for langs, placed: its address. default: the
    language of a fresh cartridge (an index into langs; a picture build's language)."""
    code = read_stub(0x808000, len(langs), default)
    fo, org = alloc(len(code))
    out[fo:fo + len(code)] = read_stub(org, len(langs), default)
    return org


def install(out, alloc, langs, settings, read):
    """langs: the language codes built in, English first; settings: settings_stub's routine;
    read: make_read's routine. Returns the CHANGE slot."""
    fnt = NG.font()
    assert NG.MENU_BASES, 'newgame.install first'
    bank = lambda base: (((0x80 | base >> 16) if base < 0x400000 else ((base - 0x400000) >> 16)) << 16)
    for base in NG.MENU_BASES:            # every copy of the menu bank (one per week in the MSU-1 dub)
        tiles = base + 0x1000
        for t, rows in MARKS.items():
            o = tiles + 32 * t
            assert not any(out[o:o + 32]), f'tile ${t:02X} is not blank'
            out[o:o + 32] = NG.tile_4bpp(rows)
    n = len(langs)

    def put(make):
        size = len(make(0x808000))
        fo, org = alloc(size)
        code = make(org)
        assert len(code) == size
        out[fo:fo + size] = code
        return org
    change = put(lambda org: bytes([0x6B, 0xEA, 0xEA, 0xEA]))       # RTL until lang.py
    names = put(lambda org: bytes(b for c in langs for b in name_tiles(NAMES[c], fnt)))

    labels = ['LANGUAGE'] + [label for label, _, _ in TOGGLES] + ['BACK']
    parts = [('OPTIONS', WORD_W)] + [(w, LABEL_W) for w in labels] + [('ON', 3), ('OFF', 3)]
    data, starts = UT.table(langs, fnt, parts)
    words, offs = put(lambda org: data), put(lambda org: starts)
    at = {en: sum(w for _, w in parts[:k]) for k, (en, _) in enumerate(parts)}

    def item(org):                    # 8-bit M/X: OPTIONS in the menu
        a = Asm(org)
        NG.lang_x(a, read, offs)
        NG.copy(a, words + at['OPTIONS'], cell(ITEM_ROWS[2], TEXT_COL), WORD_W)
        a(0xE2, 0x30, 0x6B)
        return a.done()
    f_item = put(item)

    def sound(a):                     # the menu's cursor sound (as $A4:8840)
        a.long(0xAF, 0x7FFFC3); a((BNE, 's2'))
        a(0xA9, 0x20, 0x8D, 0x43, 0x21, 0xA9, 0x01); a.long(0x8F, 0x7FFFC3); a((BRA, 's3'))
        a('s2:', 0xA9, 0x60, 0x8D, 0x43, 0x21, 0xA9, 0x00); a.long(0x8F, 0x7FFFC3)
        a('s3:')

    def fairy(a, rows, col, at):
        """Erase the fairy beside each of rows, draw it beside rows[A] (8-bit A = index)."""
        a(0x48, 0xA9, 0x00)
        for r in rows:
            for d in (0, 2, 64, 66):
                a.long(0x8F, cell(r, col) + d)
        a(0x68, 0x0A, 0xC2, 0x30, 0x29, 0xFF, 0x00, 0xAA)         # X = index * 2 (16-bit)
        a.long(0xBF, at); a(0xAA, 0xE2, 0x20)                     # X = the fairy's cell
        for t, d in ((0x14, 0), (0x15, 2), (0x16, 64), (0x17, 66)):
            a(0xA9, t); a.long(0x9F, 0x7F0000 + d)
        a(0xE2, 0x10)
    menu_cells = put(lambda org: b''.join((cell(r, CURSOR_COL) & 0xFFFF).to_bytes(2, 'little') for r in ITEM_ROWS))
    page_cells = put(lambda org: b''.join((cell(r, FAIRY_COL) & 0xFFFF).to_bytes(2, 'little') for r in LINES))

    def menu_init(org):               # 8-bit M/X, from $A4:8998
        a = Asm(org)
        a(0xA9, 0x00)
        for r in (20, 21, 22):
            for c in range(CURSOR_COL, 28):
                a.long(0x8F, cell(r, c))
        a.long(0x22, f_item)
        a(0xA9, 0x00); a.long(0x8F, CURSOR); a.long(0x8F, STATE)
        a(0x6B)
        return a.done()
    f_init = put(menu_init)

    def draw_page(org):               # 8-bit M/X
        a = Asm(org)
        a.long(0x22, read); a(0xC2, 0x20, 0x29, 0xFF, 0x00)
        a(0x0A, 0x0A, 0x0A, 0x48, 0x0A, 0x18, 0x63, 0x01, 0xAA, 0x68, 0xE2, 0x20)   # X = language * 24
        for k, row in enumerate((LANG_ROW - 1, LANG_ROW, LANG_ROW + 1)):
            for i in range(8):
                a.long(0xBF, names + 8 * k + i); a.long(0x8F, cell(row, VALUE_COL + i))
        NG.lang_x(a, read, offs)                                    # 16-bit X from here
        NG.copy(a, words + at['OPTIONS'], cell(TITLE_ROW, TITLE_COL), WORD_W)
        for w, row in zip(labels, LINES):
            NG.copy(a, words + at[w], cell(row, LABEL_COL), LABEL_W)
        for (label, bit, inv), row in zip(TOGGLES, TOGGLE_ROWS):
            a.long(0x22, settings); a(0x29, bit, (BEQ, f'off{row}'))
            NG.copy(a, words + at['OFF' if inv else 'ON'], cell(row, VALUE_COL), 3); a((BRA, f'v{row}'))
            a(f'off{row}:'); NG.copy(a, words + at['ON' if inv else 'OFF'], cell(row, VALUE_COL), 3)
            a(f'v{row}:')
        a(0xE2, 0x30)
        a.long(0xAF, STATE); a(0x3A)
        fairy(a, LINES, FAIRY_COL, page_cells)
        a(0x6B)
        return a.done()
    f_page = put(draw_page)

    def keys(org, a4):                # from $A4:89A1 (the copy in bank a4), 16-bit M/X; every frame of the menu
        a = Asm(org)
        a(0xE2, 0x30)
        a.long(0xAF, STATE); a((BEQ, 'menu'), (JMP, 'page'))
        a('menu:'); a.long(0xAF, 0x7E0021)
        a(0x89, 0x10, (BNE, 'start'))
        a(0x89, 0x0C, (BNE, 'move'))
        a('loop:', 0xC2, 0x30); a.long(0x5C, a4 | LOOP)
        a('start:'); a.long(0xAF, CURSOR); a(0xC9, 0x02, (BNE, 'go'), (JMP, 'open'))
        a('go:', 0xC2, 0x30); a.long(0x5C, a4 | START)
        a('move:', 0x29, 0x08, (BNE, 'up'))
        a.long(0xAF, CURSOR); a(0x1A, 0xC9, 0x03, (BNE, 'set'), 0xA9, 0x00, (BRA, 'set'))
        a('up:'); a.long(0xAF, CURSOR); a(0x3A, (BPL, 'set'), 0xA9, 0x02)
        a('set:'); a.long(0x8F, CURSOR)
        fairy(a, ITEM_ROWS, CURSOR_COL, menu_cells)
        a('snd:'); sound(a); a((JMP, 'loop'))
        # open the page: save the box's rows, clear them, draw
        a('open:', 0xC2, 0x10, 0xA2, (len(PAGE_ROWS) * 64 - 1) & 0xFF, (len(PAGE_ROWS) * 64 - 1) >> 8)
        a('sv:'); a.long(0xBF, cell(PAGE_ROWS[0], 0)); a.long(0x9F, BACKUP); a(0xCA, (BPL, 'sv'))
        a(0xA9, 0x00)
        for r in PAGE_ROWS:                                        # the tiles of columns 3-28
            a(0xA2, 6, 0x00)
            a(f'c{r}:'); a.long(0x9F, cell(r, 0)); a(0xE8, 0xE8, 0xE0, 58, 0x00, (BNE, f'c{r}'))
        a(0xE2, 0x10)
        a(0xA9, 0x01); a.long(0x8F, STATE)
        a('redraw:'); a.long(0x22, f_page); a((JMP, 'snd'))
        # the page
        a('page:'); a.long(0xAF, 0x7E0021)
        a(0x89, 0x90, (BEQ, 'nc'), (JMP, 'close'))                      # START or B
        a('nc:', 0x89, 0x0C, (BEQ, 'nm'), (JMP, 'pmove'))
        a('nm:')
        a(0x89, 0x01, (BNE, 'next'))                                    # Right
        a(0x89, 0x02, (BNE, 'prev'))                                    # Left
        a.long(0xAF, 0x7E0020); a(0x89, 0x80, (BNE, 'abtn'), (JMP, 'loop'))   # A
        last = len(LINES)                                               # BACK's line
        a('abtn:'); a.long(0xAF, STATE); a(0xC9, last, (BNE, 'next'), (JMP, 'close'))
        a('next:'); a.long(0xAF, STATE); a(0xC9, 0x01, (BEQ, 'nx'), (JMP, 'tog'))
        a('nx:'); a.long(0x22, read); a(0x1A, 0xC9, n, (BNE, 'chg'), 0xA9, 0x00, (BRA, 'chg'))
        a('prev:'); a.long(0xAF, STATE); a(0xC9, 0x01, (BEQ, 'pv'), (JMP, 'tog'))
        a('pv:'); a.long(0x22, read); a(0x3A, (BPL, 'chg'), 0xA9, n - 1)
        a('chg:'); write(a); a.long(0x22, change); a(0xE2, 0x30, (JMP, 'redraw'))
        a('tog:', 0xC9, last, (BNE, 'tg'), (JMP, 'loop'))                # Left/Right on BACK
        a('tg:'); a.long(0x22, settings); a(0x48)
        for k, (label, bit, inv) in enumerate(TOGGLES):
            a.long(0xAF, STATE); a(0xC9, 2 + k, (BNE, f'tn{k}'), 0x68, 0x49, bit, (JMP, 'tw'))
            a(f'tn{k}:')
        a(0x68)
        a('tw:'); write_settings(a); a((JMP, 'redraw'))
        a('pmove:', 0x89, 0x08, (BNE, 'pup'))                               # Down
        a.long(0xAF, STATE); a(0x1A, 0xC9, last + 1, (BNE, 'pset'), 0xA9, 0x01, (BRA, 'pset'))
        a('pup:'); a.long(0xAF, STATE); a(0x3A, (BNE, 'pset'), 0xA9, last)
        a('pset:'); a.long(0x8F, STATE); a((JMP, 'redraw'))
        a('close:', 0xC2, 0x10, 0xA2, (len(PAGE_ROWS) * 64 - 1) & 0xFF, (len(PAGE_ROWS) * 64 - 1) >> 8)
        a('rs:'); a.long(0xBF, BACKUP); a.long(0x9F, cell(PAGE_ROWS[0], 0)); a(0xCA, (BPL, 'rs'))
        a(0xE2, 0x10, 0xA9, 0x00); a.long(0x8F, STATE)
        a.long(0x22, f_item)                                            # in the language now
        a(0xA9, 0x02); a.long(0x8F, CURSOR)
        fairy(a, ITEM_ROWS, CURSOR_COL, menu_cells)
        a((JMP, 'snd'))
        return a.done()
    for base in NG.MENU_BASES:
        f_keys = put(lambda org, a4=bank(base): keys(org, a4))
        # ERASE one row up (row 19), OPTIONS under it, and the hooks
        o = base + (DRAW_ERASE - 0x8000)
        for k in range(8):
            ins = out[o + 6 * k:o + 6 * k + 6]
            assert ins[0] == 0xA9 and ins[2] == 0x8F and ins[3:6] == bytes([0x20 + 2 * k, 0x05, 0x7F]), f'ERASE {k}'
            out[o + 6 * k + 3:o + 6 * k + 5] = (cell(ITEM_ROWS[1], TEXT_COL + k) & 0xFFFF).to_bytes(2, 'little')
        o = base + (INIT_END - 0x8000)
        assert bytes(out[o:o + 6]) == bytes.fromhex('a9008fffff7e'), 'menu init'
        out[o:o + 6] = b'\x22' + f_init.to_bytes(3, 'little') + b'\xea\xea'
        o = base + (KEYS - 0x8000)
        assert bytes(out[o:o + 11]) == bytes.fromhex('ad2100291000f0034c408a'), 'menu keys'
        out[o:o + 11] = b'\x5c' + f_keys.to_bytes(3, 'little') + b'\xea' * 7
    return change


def configure(hide=0, default=0):
    """A build without some settings (hide: their bits; the page shows one line fewer each) or
    with other values on a fresh cartridge (default: bits set). Before the page is made."""
    global TOGGLES, TOGGLE_ROWS, LINES, DEFAULT
    TOGGLES = tuple(t for t in TOGGLES if not t[1] & hide)
    TOGGLE_ROWS = TOGGLE_ROWS[:len(TOGGLES)]
    LINES = (LANG_ROW,) + TOGGLE_ROWS + (BACK_ROW,)
    DEFAULT = (DEFAULT | default) & ~hide
