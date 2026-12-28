"""Mascots: eight player characters, chosen per file on the new-game menu.

The original game has two, the boy and the girl, chosen by the file's byte $001C (0 or 1). The
mascot patches (patches/mascots/, "ast_link_X": made for ROMs with a 512-byte copier header, so
every offset is $200 too high) each turn the boy into Link and the girl into another character.
Here every character is its own choice, and $001C holds 0-7:

    0 BOY   1 GIRL   2 LINK (the patches' boy)   3 IMPA   4 MALON   5 SARIA
    6 TERRA   7 TERRA 2 (the same with other colors)

The names are the ones the patches put on their menus (both Terra patches say TERRA).

What the byte chooses, and how each part is extended:
- Sprite sheet: at file load ($8C:E9DE in week 4, other addresses in weeks 1-3) LDA $70001C :
  TAX : LDA table,X : STA $1E7E; the NMI handler DMAs the player's tiles from bank $1E7E. The
  table ($90 $98) becomes 8 entries; the six new sheets (the patch's bank over the original)
  fill free windows (DMA reads a window as fast as any bank).
- Body palette: $82:F495 (file load) and $9B:E60B (later) take a pointer from $9B:E605,X
  (boy $CA6C, girl $E326; 5 rows of 15 colors, one per armor). Both now read an 8-entry table
  into a copy of the palettes in fast space. $82:F4C0 reads [$00] with the bank in $02, so the
  first lookup's stub sets $02; $9B:E799 forces bank $9B, so its call is replaced by a stub
  that does the same 15-color copy.
- Icons: the file menu ($A4) and the continue screen ($A6) draw a 2x2 head (front in $A4,
  side view in $A6) as BG tiles, from $0B-$0E (boy) or $0F-$12 (girl), all in palette 0, whose
  colors 8-14 each patch recolors ($A4:8F10). At each screen's setup (screen off) a stub
  uploads all eight heads to tiles $60-$7F and the five patches' palettes to palettes 3-7
  (the screens load only 0-2), and the icon code draws the file's head from there.
- New-game menu ($A4:8521 on): one row, < head NAME >, centred (columns 9-22); Up/Left and Down/Right cycle through the
  eight (the menu's key test takes all four directions). START stores the choice as before
  ($7EFFFE to $001C).
"""
import os

from weekswitch import Asm, BEQ, BPL, BRA, FONT

HEADER = 0x200
# (name, patch or None, sheet bank in the patch: $90 = the boy's slot, $98 = the girl's)
CHARS = [('BOY', None, 0x10), ('GIRL', None, 0x18), ('LINK', 'impa', 0x10), ('IMPA', 'impa', 0x18),
         ('MALON', 'malon', 0x18), ('SARIA', 'saria', 0x18), ('TERRA', 'terra', 0x18),
         ('TERRA 2', 'terra2', 0x18)]
PATCHES = {'impa': 'ast_link_impa.ips', 'malon': 'ast_link_malon.ips', 'saria': 'ast_link_saria.ips',
           'terra': 'ast_link_terra.ips', 'terra2': 'ast_link_terra2.ips'}
ORDER = ['impa', 'malon', 'saria', 'terra', 'terra2']     # icon palettes 3-7
NEW_SHEETS = 6
BODY = {0x10: 0x9BCA6C, 0x18: 0x9BE326}                 # body palette blocks (5 x 15 colors)
BODY_LEN = 150
ICON_TILE = 0x60                                          # heads at $60-$7F, arrows at $5E/$5F
ARROW_TILE = 0x5E
NAME_ROW, NAME_COL, HEAD_COL, LEFT_COL, RIGHT_COL = 16, 14, 11, 9, 22   # centred: columns 9-22
CLEAR_COLS = range(9, 25)                                 # rows 16-17: also where the game's BOY and cursor were
NAME_LEN = 7
DRAW = {}                # set by install: the draw routine and its name tables
SRAM_SEX = 0xA0601C                                       # the file's $001C in the merged image


def lorom(a):
    return ((a >> 16) & 0x7F) * 0x8000 + (a & 0x7FFF)


def parse_ips(path):
    d = open(path, 'rb').read()
    assert d[:5] == b'PATCH', path
    i, recs = 5, []
    while d[i:i + 3] != b'EOF':
        o = int.from_bytes(d[i:i + 3], 'big') - HEADER
        n = int.from_bytes(d[i + 3:i + 5], 'big')
        i += 5
        if n == 0:
            recs.append((o, bytes([d[i + 2]]) * int.from_bytes(d[i:i + 2], 'big')))
            i += 3
        else:
            recs.append((o, d[i:i + n]))
            i += n
    return recs


def available(root):
    d = os.path.join(root, 'patches', 'mascots')
    return all(os.path.exists(os.path.join(d, f)) for f in PATCHES.values())


def assets(rom4, root):
    """Per character: sheet (32 KB or None for the original two), body palette block, front and
    side head (4 tiles each), icon palette number. Plus the five icon palettes (32 bytes each)."""
    d = os.path.join(root, 'patches', 'mascots')
    roms = {None: bytes(rom4)}
    for k, f in PATCHES.items():
        r = bytearray(rom4)
        for o, b in parse_ips(os.path.join(d, f)):
            assert 0 <= o and o + len(b) <= len(r), f
            r[o:o + len(b)] = b
        roms[k] = bytes(r)
    out = []
    for name, p, bank in CHARS:
        r = roms[p]
        first = 0x0B if bank == 0x10 else 0x0F
        out.append({
            'name': name,
            'sheet': r[bank * 0x8000:(bank + 1) * 0x8000] if p else None,
            'body': r[lorom(BODY[bank]):lorom(BODY[bank]) + BODY_LEN],
            'front': r[lorom(0xA49000) + first * 32:lorom(0xA49000) + (first + 4) * 32],
            'side': r[lorom(0xA69000) + first * 32:lorom(0xA69000) + (first + 4) * 32],
            'pal': 0 if p is None else 3 + ORDER.index(p),
        })
    pals = b''.join(roms[k][lorom(0xA48F00):lorom(0xA48F00) + 32] for k in ORDER)
    # the original two must still be what the game shows
    assert out[0]['sheet'] is None and out[0]['body'] == rom4[lorom(0x9BCA6C):lorom(0x9BCA6C) + BODY_LEN]
    return out, pals


def arrow_tiles():
    """Left and right arrows in the font's colors (1 inside, 7 outline), 4bpp."""
    left = ['....77..', '...717..', '..7117..', '.71117..', '.71117..', '..7117..', '...717..', '....77..']
    tiles = b''
    for rows in (left, [r[::-1] for r in left]):
        t = bytearray(32)
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                v = 0 if ch == '.' else int(ch)
                for p in range(4):
                    if v >> p & 1:
                        t[(p >> 1) * 16 + 2 * y + (p & 1)] |= 0x80 >> x
        tiles += t
    return tiles


def name_tiles(name):
    s = name.ljust(NAME_LEN)
    return bytes(int(c) + 1 if c.isdigit() else FONT[c] for c in s)


def find_all(out, pat):
    import re
    return [m.start() for m in re.finditer(pat, out, re.S)]


def cpu_of(o):
    return ((0x80 | o >> 16) if o < 0x400000 else ((o - 0x400000) >> 16)) << 16 | (o & 0xFFFF)


def install(out, alloc, windows, rom4, root, options=0):
    """windows: free windows ($00-$3F) for the new sheets. alloc(size) -> (file offset, CPU
    address) in fast free space. options: the option bits a new file starts with
    (tools/options.py; set at the new-game menu's start). Returns a short report."""
    import options as OP
    import newgame as NG
    chars, pals = assets(rom4, root)
    assert len(windows) >= NEW_SHEETS

    def put(data):
        o, cpu = alloc(len(data))
        out[o:o + len(data)] = data
        return cpu

    def put_code(make, *args):
        size = len(make(0x808000, *args))
        o, cpu = alloc(size)
        code = make(cpu, *args)
        assert len(code) == size
        out[o:o + size] = code
        return cpu

    # sheets
    banks = []
    w = iter(windows)
    for c in chars:
        if c['sheet'] is None:
            banks.append(None)
            continue
        win = next(w)
        o = 0x400000 + win * 0x10000 + 0x8000
        out[o:o + 0x8000] = c['sheet']
        banks.append(win)
    sites = find_all(out, rb'\xaf\x1c\x60\xa0\xaa\xbf(...)\x8d\x7e\x1e')
    assert len(sites) >= 1, 'sheet lookup not found'
    tables = {}
    for s in sites:
        t = int.from_bytes(out[s + 6:s + 9], 'little')
        to = file_offset(t)
        orig = bytes(out[to:to + 2])
        if orig not in tables:
            tables[orig] = put(orig + bytes(banks[2:]))
        out[s + 6:s + 9] = tables[orig].to_bytes(3, 'little')

    # body palettes: one block per distinct palette, then the 8 pointers (same bank)
    blocks, ptr = [], []
    for c in chars:
        if c['body'] not in blocks:
            blocks.append(c['body'])
        ptr.append(blocks.index(c['body']))
    data_len = len(blocks) * BODY_LEN + 16
    o, base = alloc(data_len)
    pal_bank = base >> 16
    for i, b in enumerate(blocks):
        out[o + i * BODY_LEN:o + (i + 1) * BODY_LEN] = b
    table = base + len(blocks) * BODY_LEN
    for i, k in enumerate(ptr):
        a = (base + k * BODY_LEN) & 0xFFFF
        out[o + len(blocks) * BODY_LEN + 2 * i:o + len(blocks) * BODY_LEN + 2 * i + 2] = a.to_bytes(2, 'little')

    assert (base + data_len - 1) >> 16 == pal_bank

    def lookup(org):                 # M 16-bit, X = character * 2
        a = Asm(org)
        a.long(0xBF, table); a(0x6B)
        return a.done()

    def copy(org, keep):
        """M/X 16-bit, A = the row's address: 15 colors to $7EC300/$7EC500 + $01E2, as $82:F4C0
        and $9B:E799, read from the palettes' bank. keep: put $02 back (the first caller set it);
        otherwise leave $02 = $009B, as $9B:E799 does."""
        a = Asm(org)
        a(0x85, 0x00)
        if keep:
            a(0xA5, 0x02, 0x48)
        a(0xA9, pal_bank, 0x00, 0x85, 0x02, 0xA2, 0xE2, 0x01, 0xA0, 0x0E, 0x00)
        a('lp:', 0xA7, 0x00); a.long(0x9F, 0x7EC300); a.long(0x9F, 0x7EC500)
        a(0xE6, 0x00, 0xE6, 0x00, 0xE8, 0xE8, 0x88, (BPL, 'lp'))
        a(0x68) if keep else a(0xA9, 0x9B, 0x00)
        a(0x85, 0x02, 0x6B)
        return a.done()

    s1 = find_all(out, rb'\xaf\x1c\x60\xa0\x29\xff\x00\x0a\xaa\xbf\x05\xe6.')
    s2 = find_all(out, rb'\xaf\xc0\xff\x7f\x29\xff\x00\x0a\xaa\xbf\x05\xe6.')
    c1 = find_all(out, rb'\xa2\xe2\x01\xa0\x0e\x00\x20\xc0\xf4')
    c2 = find_all(out, rb'\xa9\xe2\x01\xa2\x0e\x00\x20\x99\xe7')
    n = len(sites)
    assert len(s1) == len(s2) == len(c1) == len(c2) == n, (len(s1), len(s2), len(c1), len(c2), n)
    f = put_code(lookup)
    for x in s1 + s2:
        out[x + 9:x + 13] = b'\x22' + f.to_bytes(3, 'little')
    for sites_, keep in ((c1, True), (c2, False)):
        f = put_code(copy, keep)
        for x in sites_:
            out[x:x + 9] = b'\x22' + f.to_bytes(3, 'little') + b'\xea' * 5

    # icons: tiles $5E-$7F (arrows, then the eight heads) and palettes 3-7, at screen setup
    front = put(arrow_tiles() + b''.join(c['front'] for c in chars))
    side = put(arrow_tiles() + b''.join(c['side'] for c in chars))
    icon_pals = put(pals)

    def upload(org, tiles):          # any M/X; screen off
        a = Asm(org)
        a(0x08, 0xE2, 0x20, 0xC2, 0x10)                     # PHP : SEP #$20 : REP #$10
        a(0xA9, 0x80, 0x8D, 0x15, 0x21)                     # VRAM increment after $2119
        a(0xA2, *((0x1000 + ARROW_TILE * 16).to_bytes(2, 'little')), 0x8E, 0x16, 0x21)
        a(0xA2, 0x01, 0x18, 0x8E, 0x00, 0x43)               # DMA 0: mode 1 to $2118
        a(0xA2, *(tiles & 0xFFFF).to_bytes(2, 'little'), 0x8E, 0x02, 0x43, 0xA9, tiles >> 16, 0x8D, 0x04, 0x43)
        a(0xA2, *((34 * 32).to_bytes(2, 'little')), 0x8E, 0x05, 0x43, 0xA9, 0x01, 0x8D, 0x0B, 0x42)
        a(0xA9, 0x30, 0x8D, 0x21, 0x21)                     # CGRAM color 48: palette 3
        a(0xA2, 0x00, 0x22, 0x8E, 0x00, 0x43)               # DMA 0: mode 0 to $2122
        a(0xA2, *(icon_pals & 0xFFFF).to_bytes(2, 'little'), 0x8E, 0x02, 0x43, 0xA9, icon_pals >> 16, 0x8D, 0x04, 0x43)
        a(0xA2, *len(pals).to_bytes(2, 'little'), 0x8E, 0x05, 0x43, 0xA9, 0x01, 0x8D, 0x0B, 0x42)
        a(0x28, 0x6B)                                       # PLP : RTL
        return a.done()

    # every copy of each screen's setup: the low weeks keep their own $A4 where it differs
    # (tools/msu.py's dub), with their window's bank in LDA #$18xx (the menu's tiles)
    s = find_all(out, rb'\xa9\x18.\xa2\x00\xa0\xa0\x00\x08\x20\x40\x80\xc2\x30\xea{6}')
    assert s, '$A4 setup'
    f_front = put_code(upload, front)
    for x in s:
        out[x + 14:x + 20] = b'\x22' + f_front.to_bytes(3, 'little') + b'\xea\xea'
    s = find_all(out, rb'\xa0\x00\x10\x20\x40\x80\xe2\x30\xa9\x80\x8d\x00\x21\xc2\x30\xea{11}')
    assert s, '$A6 setup'
    f_side = put_code(upload, side)
    for x in s:
        out[x + 15:x + 26] = b'\x22' + f_side.to_bytes(3, 'little') + b'\xea' * 7

    # per character: first tile and the tilemap attribute byte (palette << 2)
    attr = put(bytes(b for c in chars for b in (ICON_TILE + 4 * chars.index(c), c['pal'] << 2)))
    names = put(b''.join(name_tiles(c['name']) for c in chars))
    name_at = put(bytes(NAME_LEN * i for i in range(len(chars))))

    def head(a, cell):
        """8-bit M and X, A = character: the 2x2 head at tilemap buffer address `cell`."""
        a(0x0A, 0xAA)                                       # ASL : TAX
        a.long(0xBF, attr); a.long(0x8F, cell); a(0x1A); a.long(0x8F, cell + 2)
        a(0x1A); a.long(0x8F, cell + 64); a(0x1A); a.long(0x8F, cell + 66)
        a.long(0xBF, attr + 1)
        for d in (1, 3, 65, 67):
            a.long(0x8F, cell + d)

    def file_icon(org, cell, src):   # the file's head
        a = Asm(org)
        a(0x08, 0xE2, 0x30); a.long(0xAF, src); a(0x29, 0x07)
        head(a, cell)
        a(0x28, 0x6B)
        return a.done()

    row = 0x7F0000 + NAME_ROW * 64

    def draw(org):                   # A (low byte) = character: < head NAME > on the BOY row
        a = Asm(org)
        a(0x08, 0xE2, 0x30, 0x29, 0x07, 0x48)
        a(0xA9, 0x00)
        for r in (NAME_ROW, NAME_ROW + 1):
            for c in CLEAR_COLS:
                a.long(0x8F, 0x7F0000 + r * 64 + c * 2)
        a(0x68, 0x48)                                       # A = character again
        head(a, row + HEAD_COL * 2)
        a(0xFA); a.long(0xBF, name_at); a(0xAA)             # X = character * NAME_LEN
        for i in range(NAME_LEN):
            a.long(0xBF, names + i); a.long(0x8F, row + (NAME_COL + i) * 2)
        a(0xA9, ARROW_TILE); a.long(0x8F, row + LEFT_COL * 2)
        a(0xA9, ARROW_TILE + 1); a.long(0x8F, row + RIGHT_COL * 2)
        a(0xA9, 0x00)                                       # the GIRL row (19) and the old cursor
        for r, cols in ((19, range(16, 20)), (20, (13, 14)), (19, (13, 14))):
            for c in cols:
                a.long(0x8F, 0x7F0000 + r * 64 + c * 2)
        a(0x28, 0x6B)
        return a.done()

    f_draw = put_code(draw)
    DRAW.update(draw=f_draw, name_at=name_at, names=names)       # for tools/lang.py's names

    def init(org):                   # 8-bit: draw character 0 (the menu then sets $7EFFFE = 0)
        a = Asm(org)
        a(0x08, 0xE2, 0x20, 0xA9, options); a.long(0x8F, OP.SEL)
        a(0xA9, 0x00); a.long(0x8F, NG.PAGE)                # the options page is closed
        a(0xA9, 0x00); a.long(0x22, f_draw); a(0x28, 0x6B)
        return a.done()

    def cycle(org, back):            # from $A4:8581 (a direction pressed)
        a = Asm(org)
        a(0xE2, 0x30)
        a.long(0xAF, 0x7EFFFE); a(0xAA)
        a.long(0xAF, 0x7E0021); a(0x29, 0x0A, (BEQ, 'next'))   # Up or Left: back
        a(0xCA, (BRA, 'set'))
        a('next:', 0xE8)
        a('set:', 0x8A, 0x29, 0x07); a.long(0x8F, 0x7EFFFE)
        a.long(0x22, f_draw)
        a.long(0x5C, back)                                  # JSR $8840 (sound) : JMP $856C
        return a.done()

    # each copy of the new-game page's code (the low weeks keep their own $A4 where it differs:
    # tools/msu.py's dub)
    s = find_all(out, rb'\xa9\x19\x8f\x20\x04\x7f\xa9\x22\x8f\x22\x04\x7f')
    assert s, 'BOY / GIRL drawing'
    for x in s:
        org = cpu_of(x)
        assert out[x + 0x42:x + 0x48] == b'\xa9\x00\x8f\xfe\xff\x7e', 'LDA #0 : STA $7EFFFE'
        out[x:x + 7] = b'\x22' + put_code(init).to_bytes(3, 'little') + b'\x4c' + ((org + 0x42) & 0xFFFF).to_bytes(2, 'little')
    s = find_all(out, rb'\xe2\x30\xaf\xfe\xff\x7e\xc9\x00\xd0\x07\x1a')
    assert s, 'BOY / GIRL toggle'
    for x in s:
        back = out.find(b'\x20\x40\x88\x4c\x6c\x85', x)
        assert 0 < back - x < 0x50, 'toggle exit'
        out[x:x + 4] = b'\x5c' + put_code(cycle, cpu_of(back)).to_bytes(3, 'little')
    s = [x for x in find_all(out, rb'\xad\x21\x00\x29.\x00\xd0\x02\x80') if cpu_of(x) & 0xFFFF == 0x8577]
    assert s, 'BOY / GIRL key test'
    for x in s:
        out[x + 4] = 0x0F                                     # Up, Down, Left, Right

    # the file's head: file menu ($A4:8714), continue screen ($A6:8516, $A6:8ED0)
    for pat, cell, skip, what in ((rb'\xaf\x1c\x60\xa0\xc9\x00\xf0\x1a\xa9\x0f\x8f\x48\x03\x7f', 0x7F0348, 0x3A, '$A4:8714'),
                                  (rb'\xaf\x1c\x60\xa0\xc9\x01\xf0\x1a\xa9\x0b\x8f\x58\x03\x7f', 0x7F0358, 0x3A, '$A6:8516'),
                                  (rb'\xaf\x1c\x60\xa0\xc9\x01\xf0\x1a\xa9\x0b\x8f\x18\x04\x7f', 0x7F0418, 0x3A, '$A6:8ED0')):
        s = find_all(out, pat)
        assert s, what
        for x in s:
            org = cpu_of(x)
            out[x:x + 7] = b'\x22' + put_code(file_icon, cell, SRAM_SEX).to_bytes(3, 'little') \
                + b'\x4c' + ((org + skip) & 0xFFFF).to_bytes(2, 'little')
    return f_draw, (f'mascots: {len(chars)} characters, {NEW_SHEETS} sheets in windows '
            + ' '.join(f'${x:02X}' for x in windows[:NEW_SHEETS])
            + f', {n} sheet lookups, {2 * n} palette lookups and copies')


def file_offset(cpu):
    b = cpu >> 16
    return ((b & 0x3F) << 16 | (cpu & 0xFFFF)) if b >= 0x80 else 0x400000 + ((b & 0x3F) << 16) + (cpu & 0xFFFF)
