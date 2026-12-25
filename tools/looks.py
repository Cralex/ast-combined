"""Maple, green Aginah, subtitles and the music: cartridge settings on the OPTIONS page
(optionspage.MAPLE, AGINAH, NOSUBS, NOMUSIC; docs/merge-plan.md 5aj). Each reads its setting
where it acts; with a setting at its default, the original code runs.

- Maple (patches/ast_maple.zip, maple_w1..4.ips, headered): the witch's assistant drawn as Maple
  (as in the Game Boy Advance A Link to the Past). In the underworld's loading ($82:9BFC: JSL to
  a week's routine in $A0, with $11 = 7) the patch calls its routine ($8D:F000) first, which in
  the witch's hut (entrance $20, $7EF3C8 = 1) sends its 192 bytes of sprite tiles ($8D:F100) to
  VRAM $5400, $5500 and $5600, then calls the week's routine. Here the call goes to a gate per
  week's routine; with the setting on it runs a copy of the patch's routine (its DMA source moved
  to the tiles' copy).
- Green Aginah (patches/aginah.zip, aginah.ips, one byte for all weeks): sprite $16's OAM
  properties ($8D:B2B7 + $16) get palette 5 for 6. The byte is read when a sprite is set up
  ($8D:B7C1 LDA $B2B7,Y : STA $0E60,X); a gate gives sprite $16 the patch's value with the
  setting on. In the slideshows (aginah_cut1..4.ips: 2-3 colours in 11 slides a week, and in
  week 3 one ending slide redrawn): slides.pack stores the patched slides as second versions
  (aginah_slides) and aginah_gates puts gates over their uploads (palette; for the redrawn
  slide also its tilemap and first tile half) that take them with the setting on.
- Subtitles (ours, the wishlist's): off, the broadcast's subtitle schedule reads as blank. Its two
  reads ($B8:80A7 and $B8:80C9, LDA $8500,X : CMP #$9000, 16-bit) get gates that give $9000
  (no subtitle); the first wraps tools/lang.py's gate there if it has one, and lang.py's copies
  of the second check the setting themselves.
- Music (MUSIC OFF): no songs in play; sound effects as before. Real Hotdog's
  patches/ast_nomus11.zip only stops the overworld songs (it moves their upload, $80:895F, a byte
  on), from before the indoor songs were restored, so it isn't used. Here the songs aren't sent:
  the NMI's song request ($80:8174, STA $2140 : STA $0133, from $012C, which only gameplay code
  sets to a song) gets a gate that, with the setting on, records a song as sent without sending
  it (commands $F0 and up, fade, volume and bank loads, go as before). The file menu, the
  results and the slideshows send their songs to the sound chip themselves ($A4:8378,
  $A8:82A6, the slide programs): those still play.
"""
import dis65816 as D
import optionspage as OPG
from bosses import cpu
from sword import ips, pbytes, only, Sites
from weekswitch import Asm, BEQ, BNE, BRA, BCS

MAPLE_ZIP = 'patches/ast_maple.zip'
MAPLE_SITE = 0x829BFC                  # JSL (the week's routine in $A0)
MAPLE_CODE, MAPLE_GFX = (0x8DF000, 181), (0x8DF100, 192)
AGINAH_ZIP, AGINAH_IPS = 'patches/aginah.zip', 'aginah.ips'
AGINAH_SITE = (0x8DB7C1, bytes.fromhex('b9b7b29d600e'))            # LDA $B2B7,Y : STA $0E60,X
AGINAH_TABLE, AGINAH_SPRITE = 0x8DB2B7, 0x16
AGINAH_CUTS = 'aginah_cut{}.ips'                                    # the slideshows, per week
# The cutscene files predate DarkShade's 2020 clean-up of the intro screens (in our ROMs), so in the
# intro their palette changes miss Aginah, except in its last Aginah slide ($61). There the patch
# turns his three robe colours green; those colours are his alone in every intro slide, so each
# intro slide that has them gets the same three recolours instead of the patch's palette.
AGINAH_ROBE = {0x36F4: 0x332F, 0x2A90: 0x32A7, 0x29D3: 0x3736}       # English colour -> green
AGINAH_ROBE_FROM = 0x61                                             # the intro slide they come from


def robe(slide):
    """A slide (tiles, block) with Aginah's robe colours green (AGINAH_ROBE), or None if it
    has none of them."""
    t, block = slide
    blk = bytearray(block)
    for i in range(256):
        c = blk[0x900 + 2 * i] | (blk[0x901 + 2 * i] & 0x7F) << 8
        if c in AGINAH_ROBE:
            blk[0x900 + 2 * i:0x902 + 2 * i] = AGINAH_ROBE[c].to_bytes(2, 'little')
    return None if blk == block else (t, bytes(blk))


SUB_READS = ((0xB880A7, 6), (0xB880C9, 6))
SUB_OLD = bytes.fromhex('bd0085c90090')                             # LDA $8500,X : CMP #$9000
SUB_NONE = 0x9000
MUSIC_NMI = (0x808174, bytes.fromhex('8d40218d3301'))             # STA $2140 : STA $0133 (the NMI)


def aginah_slides(weeks, root, pictures=False, skipped=None):
    """The slides as aginah_cut1..4.ips have them, for slides.pack's variants: {(week name,
    P): (tiles, tilemap block)} for each slide the patch changes. weeks: [W4] + lows.
    pictures: the weeks' slides are a translation's (tools/pictures.py); a translated slide
    gets green's recolours where they can be placed (slideimg.compose), and is left out (its
    (week, P) appended to skipped) where they can't."""
    import slides as SL
    import slideimg as SI
    skipped = [] if skipped is None else skipped
    v = {}
    for W in weeks:
        P = ips(root, AGINAH_ZIP, AGINAH_CUTS.format(W.week))
        if P is None:
            return {}
        r = W.rom
        g = bytearray(r)
        for o, x in P.items():
            g[o] = x
        progs = SL.slide_programs(r)
        assert all((o >> 15) in progs and (o & 0x7FFF) < 0x6D00 or (o >> 15) + 1 in progs for o in P), \
            f'aginah: week {W.week}: the cutscene patch changes more than slides'
        en, ge = r, g
        if pictures:
            en = D.load(f'{root}/bszelda_ast{W.week}.smc', [])[0]
            ge = bytearray(en)
            for o, x in P.items():
                ge[o] = x
        assert robe(slide_of(en, AGINAH_ROBE_FROM)) == slide_of(ge, AGINAH_ROBE_FROM), \
            f'aginah: week {W.week}: slide {AGINAH_ROBE_FROM:02X} is not the robe recolour'
        for b in progs:
            t0, t1, m = (b - 1) * 0x8000, b * 0x8000, b * 0x8000 + 0x6100
            if g[t0:t0 + 0x8000] + g[t1:t1 + 0x6000] + g[m:m + 0xC00] == r[t0:t0 + 0x8000] + r[t1:t1 + 0x6000] + r[m:m + 0xC00]:
                continue
            # the English slide's green version: Aginah's robe recoloured where he's in it (the
            # intro), otherwise the patch's slide (the endings)
            green = robe(slide_of(en, b)) or slide_of(ge, b)
            if pictures and slide_of(r, b) != slide_of(en, b):
                # a picture build: the translated slide (W.rom) with Aginah's robe recoloured
                # where it has his colours (French intro), otherwise with green's recolours
                # where the translation's picture lines up with the English one (slideimg.py)
                if robe(slide_of(r, b)):
                    v[(str(W.week), b)] = robe(slide_of(r, b))
                    continue
                c = SI.compose(slide_of(en, b), green, slide_of(r, b))
                if c is None or (c[0], c[1]) == slide_of(r, b):
                    skipped.append((W.week, b))
                    continue
                green = (c[0], c[1])
            v[(str(W.week), b)] = green
    return v


def slide_of(rom, b):
    """A slide's 896 tiles and its $C00-byte tilemap block (bank b: the program's bank)."""
    import slides as SL
    t0, t1, m = (b - 1) * 0x8000, b * 0x8000, b * 0x8000 + 0x6100
    t = bytes(rom[t0:t0 + 0x8000] + rom[t1:t1 + 0x6000])
    return [t[i:i + SL.TILE] for i in range(0, SL.TILES * SL.TILE, SL.TILE)], bytes(rom[m:m + 0xC00])


def install(out, weeks, alloc, settings, root, slides=None, send=None, music_gate=True):
    """weeks: [W4] + lows; settings: optionspage.settings_stub's routine; slides: slides.pack's
    statistics (the second versions to gate); send: a routine the NMI's song requests go to
    instead of the sound chip (tools/msu.py's newTrack); music_gate: False where the MUSIC
    setting isn't offered (the MSU-1 dub). Report lines."""
    def put(make):
        n = len(make(0x808000))
        f, c = alloc(n)
        code = make(c)
        assert len(code) == n
        out[f:f + n] = code
        return c
    S = Sites(out, weeks)
    return (maple(out, weeks, put, settings, root, S) + aginah(out, weeks, put, settings, root, S)
            + subtitles(out, weeks, put, settings)
            + (music(out, weeks, put, settings, root, S, send) if music_gate else [])
            + aginah_gates(out, put, settings, slides))


def aginah_gates(out, put, settings, st):
    """In each slide with a second version (green Aginah), JSL gates over its uploads that
    take the second version's palette, tilemap and tile lists with the setting on. In the slide
    programs: 8-bit A, 16-bit X, the data bank one that reaches the DMA registers."""
    if not st or not st.get('green'):
        return []
    from slides import cpu as scpu
    gates, n = {}, 0

    def source(off, on):                    # LDX #lo : STX $4302 : LDA #bank (8 bytes)
        def make(org):
            a = Asm(org)
            a.long(0x22, settings); a(0x29, OPG.AGINAH, (BNE, 'on'))
            a(0xA2, off & 0xFF, off >> 8 & 0xFF, 0x8E, 0x02, 0x43, 0xA9, off >> 16, 0x6B)
            a('on:', 0xA2, on & 0xFF, on >> 8 & 0xFF, 0x8E, 0x02, 0x43, 0xA9, on >> 16, 0x6B)
            return a.done()
        return make

    def tiles(t, on, loader):               # LDX #table : JSL loader (7 bytes)
        def make(org):
            a = Asm(org)
            a.long(0x22, settings); a(0x29, OPG.AGINAH, (BNE, 'on'))
            a(0xA2, t & 0xFF, t >> 8 & 0xFF); a.long(0x5C, loader)
            a('on:', 0xA2, on & 0xFF, on >> 8 & 0xFF); a.long(0x5C, loader)
            return a.done()
        return make

    def hook(at, old, key, make, pad):
        nonlocal n
        assert bytes(out[at:at + len(old)]) == old, f'aginah slides: {at:06X} holds {bytes(out[at:at + len(old)]).hex()}'
        if key not in gates:
            gates[key] = put(make)
        out[at:at + len(old)] = b'\x22' + gates[key].to_bytes(3, 'little') + b'\xea' * pad
        n += 1
    ld = st['loader']
    for s in st['list']:
        g = s.get('green')
        if not g:
            continue
        for what, off, on in (('map', s['map_at'], g.get('map_at')), ('pal', s['map_at'] + 0x900, g.get('pal_at'))):
            if on is not None:
                old = bytes([0xA2, off & 0xFF, off >> 8 & 0xFF, 0x8E, 0x02, 0x43, 0xA9, off >> 16])
                hook(s['at'][what], old, ('s', off, on), source(off, on), 4)
        if 'table' in g:
            for what, t, on in (('t1', s['table'], g['table']), ('t2', s['table2'], g['table2'])):
                if t != on:
                    old = bytes([0xA2, t & 0xFF, t >> 8]) + b'\x22' + ld.to_bytes(3, 'little')
                    hook(s['at'][what], old, ('t', t, on), tiles(t, on, ld), 3)
    return [f'green Aginah in the slideshows: {st["green"]} slides, {n} uploads gated, {len(gates)} gates']


def maple(out, weeks, put, settings, root, S):
    code = gfx = None
    for W in weeks:
        P = ips(root, MAPLE_ZIP, f'maple_w{W.week}.ips')
        if P is None:
            return [f'{MAPLE_ZIP} not found: Maple left out']
        only(P, ((MAPLE_SITE + 1, 3), MAPLE_CODE, MAPLE_GFX), 'maple')
        assert pbytes(P, MAPLE_SITE + 1, 3) == MAPLE_CODE[0].to_bytes(3, 'little'), f'maple: week {W.week}'
        p = D.lorom_pc(MAPLE_SITE)
        old = bytes(W.rom[p:p + 4])
        assert old[0] == 0x22, f'maple: week {W.week}: ${MAPLE_SITE:06X}'
        body = pbytes(P, *MAPLE_CODE)
        assert body.count(old) == 3, f'maple: week {W.week}: its calls of the original'
        body = body.replace(old, b'\x22\0\0\0')            # the same routine in every week
        assert code in (None, body) and gfx in (None, pbytes(P, *MAPLE_GFX)), f'maple: week {W.week} differs'
        code, gfx = body, pbytes(P, *MAPLE_GFX)
    g = put(lambda org: gfx)
    assert (g & 0xFFFF) + len(gfx) <= 0x10000
    fix = {}                                                # offset in the routine -> new bytes
    for old, new, n in ((b'\xa9\x00\xf1', g, 1), (b'\xa9\x40\xf1', g + 0x40, 1), (b'\xa9\x80\xf1', g + 0x80, 1)):
        assert code.count(old) == n
        fix[code.index(old) + 1] = (new & 0xFFFF).to_bytes(2, 'little')         # LDA #source : STA $4302
    for k, d in enumerate((0x00, 0x40, 0x80)):              # LDA #$xx18 : STA $4301 also writes $4302
        old = bytes([0xA9, 0x18, d])
        assert code.count(old) == 1
        fix[code.index(old) + 2] = bytes([(g + d) & 0xFF])
    i = -1
    for _ in range(3):                                      # LDA #$008D : STA $4304
        i = code.index(b'\xa9\x8d\x00', i + 1)
        fix[i + 1] = bytes([g >> 16])
    assert code.count(b'\xa9\x8d\x00') == 3
    gates, where = {}, []
    for W in weeks:
        o = W.image_offset(D.lorom_pc(MAPLE_SITE))
        cur = bytes(out[o:o + 4])
        if cur[0] != 0x22:
            raise SystemExit(f'maple: week {W.week}: ${MAPLE_SITE:06X} holds {cur.hex()}')
        if cur not in gates:
            b = bytearray(code)
            for at, v in fix.items():
                b[at:at + len(v)] = v
            assert bytes(b).count(b'\x22\0\0\0') == 3
            b = bytes(b).replace(b'\x22\0\0\0', cur)

            def gate(org, b=b, t=int.from_bytes(cur[1:4], 'little')):     # JSL from the site, 8-bit A
                a = Asm(org)
                a(0x08, 0x48); a.long(0x22, settings); a(0x29, OPG.MAPLE, (BNE, 'on'))
                a(0x68, 0x28); a.long(0x5C, t)
                a('on:', 0x68, 0x28, b)
                return a.done()
            gates[cur] = put(gate)
        x = S.hook(W, MAPLE_SITE, cur, b'\x22' + gates[cur].to_bytes(3, 'little'), 'maple')
        if x:
            where.append(x)
    return [f'Maple: hooks at ' + ' '.join(f'${x:06X}' for x in where) + ', gates '
            + ' '.join(f'${x:06X}' for x in gates.values()) + f', tiles ${g:06X}']


def aginah(out, weeks, put, settings, root, S):
    P = ips(root, AGINAH_ZIP, AGINAH_IPS)
    if P is None:
        return [f'{AGINAH_ZIP} not found: green Aginah left out']
    at = AGINAH_TABLE + AGINAH_SPRITE
    only(P, ((at, 1),), 'aginah')
    new = pbytes(P, at, 1)[0]
    a0, old = AGINAH_SITE
    for W in weeks:
        p = D.lorom_pc(a0)
        assert W.rom[p:p + len(old)] == old and W.rom[D.lorom_pc(at)] == 0x4D, f'aginah: week {W.week}'

    def gate(org):                          # JSL from the site, 8-bit M/X, DB = the site's bank
        a = Asm(org)
        a(0xC0, AGINAH_SPRITE, (BNE, 'orig'))
        a.long(0x22, settings); a(0x29, OPG.AGINAH, (BEQ, 'orig'))
        a(0xA9, new, (BRA, 'st'))
        a('orig:', old[:3])
        a('st:', old[3:], 0x6B)
        return a.done()
    g = put(gate)
    where = [S.hook(W, a0, old, b'\x22' + g.to_bytes(3, 'little') + b'\xea\xea', 'aginah') for W in weeks]
    return [f'green Aginah: hooks at ' + ' '.join(f'${x:06X}' for x in where if x) + f', gate ${g:06X}']


def subtitles(out, weeks, put, settings):
    done, where = set(), []
    for W in weeks:
        for a0, n in SUB_READS:
            o = W.image_offset(D.lorom_pc(a0))
            if o in done:
                continue
            done.add(o)
            cur, back = bytes(out[o:o + n]), cpu(o + n)
            if cur == SUB_OLD:
                on = lambda a, back=back: (a(SUB_OLD), a.long(0x5C, back))
            elif cur[0] == 0x5C and cur[4:] == b'\xea\xea':     # tools/lang.py's gate (it returns to back)
                on = lambda a, t=int.from_bytes(cur[1:4], 'little'): a.long(0x5C, t)
            else:
                raise SystemExit(f'subtitles: week {W.week}: ${a0:06X} holds {cur.hex()}')

            def gate(org, on=on, back=back):        # JML from the site, 16-bit A and X
                a = Asm(org)
                a.long(0x22, settings); a(0x29, OPG.NOSUBS, 0x00, (BEQ, 'on'))
                a(0xA9, SUB_NONE & 0xFF, SUB_NONE >> 8, 0xC9, SUB_NONE & 0xFF, SUB_NONE >> 8); a.long(0x5C, back)
                a('on:'); on(a)
                return a.done()
            g = put(gate)
            out[o:o + n] = b'\x5c' + g.to_bytes(3, 'little') + b'\xea' * (n - 4)
            where.append(cpu(o))
    return ['subtitles: schedule reads at ' + ' '.join(f'${x:06X}' for x in where)]


def music(out, weeks, put, settings, root, S, send=None):
    # every song request that goes through $012C: the NMI's STA $2140 : STA $0133 (or, in an
    # MSU-1 build, send: tools/msu.py's newTrack, which stores $0133 itself)
    def nmi(org):                           # JSL from the NMI, 8-bit A = the command
        a = Asm(org)
        a(0x48); a.long(0x22, settings); a(0x29, OPG.NOMUSIC, (BEQ, 'play'))
        a(0x68, 0xC9, 0xF0, (BCS, 'send'))                  # fade, volume, bank load: as they are
        a.long(0x8F, 0x7E0133); a(0x6B)                     # a song: taken as sent, not sent
        a('play:', 0x68)
        a('send:')
        if send:
            a.long(0x5C, send)
        else:
            a.long(0x8F, 0x002140); a.long(0x8F, 0x7E0133); a(0x6B)
        return a.done()
    g = put(nmi)
    a0, old = MUSIC_NMI
    where = [S.hook(W, a0, old, b'\x22' + g.to_bytes(3, 'little') + b'\xea\xea', 'music') for W in weeks]
    return [f'music: NMI hooks at ' + ' '.join(f'${x:06X}' for x in where if x) + f', gate ${g:06X}']
