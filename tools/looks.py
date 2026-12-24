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
  setting on. The patch's aginah_cut1..4.ips (the slideshows' palettes and, in week 3, pictures)
  are not in.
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
SUB_READS = ((0xB880A7, 6), (0xB880C9, 6))
SUB_OLD = bytes.fromhex('bd0085c90090')                             # LDA $8500,X : CMP #$9000
SUB_NONE = 0x9000
MUSIC_NMI = (0x808174, bytes.fromhex('8d40218d3301'))             # STA $2140 : STA $0133 (the NMI)


def install(out, weeks, alloc, settings, root):
    """weeks: [W4] + lows; settings: optionspage.settings_stub's routine. Report lines."""
    def put(make):
        n = len(make(0x808000))
        f, c = alloc(n)
        code = make(c)
        assert len(code) == n
        out[f:f + n] = code
        return c
    S = Sites(out, weeks)
    return (maple(out, weeks, put, settings, root, S) + aginah(out, weeks, put, settings, root, S)
            + subtitles(out, weeks, put, settings) + music(out, weeks, put, settings, root, S))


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


def music(out, weeks, put, settings, root, S):
    # every song request that goes through $012C: the NMI's STA $2140 : STA $0133
    def nmi(org):                           # JSL from the NMI, 8-bit A = the command
        a = Asm(org)
        a(0x48); a.long(0x22, settings); a(0x29, OPG.NOMUSIC, (BEQ, 'play'))
        a(0x68, 0xC9, 0xF0, (BCS, 'send'))                  # fade, volume, bank load: as they are
        a.long(0x8F, 0x7E0133); a(0x6B)                     # a song: taken as sent, not sent
        a('play:', 0x68)
        a('send:'); a.long(0x8F, 0x002140); a.long(0x8F, 0x7E0133); a(0x6B)
        return a.done()
    g = put(nmi)
    a0, old = MUSIC_NMI
    where = [S.hook(W, a0, old, b'\x22' + g.to_bytes(3, 'little') + b'\xea\xea', 'music') for W in weeks]
    return [f'music: NMI hooks at ' + ' '.join(f'${x:06X}' for x in where if x) + f', gate ${g:06X}']
