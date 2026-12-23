"""The 1/4 magic meter: a new-game option (options.MAGIC, MAGIC UPGRADE; docs/merge-plan.md 5aj).

patches/ast_l3meter.zip (w2_l2meter.ips, W3_l2meter.ips, w4_l2meter.ips, headered). Magic use
is $7EF37D (0 full, 1 half, 2 quarter: the game's own table has the three). With the patch:
- The bat in weeks 2-4 asks "given yet?" with $7EF33E (the patch's flag) in place of the magic
  level ($85:DF87 LDA $7EF37D), and gives one level more in place of half ($85:E059 LDA #1 :
  STA $7EF37D): the level goes up by one, the flag is set, both also written to the file in save
  RAM, and at quarter the HUD's "1/2" tile (VRAM $77B8) becomes "1/4".
- Week 3: when the rescued follower (9) leaves ($85:FCF2 STA $7EF3CE, A = 0), the level goes up
  by one too, and message 265 says so ("...as reward I increase your magic...").
- Weeks 3-4: on loading ($82:81B0 JSL $8EAF6D) the "1/4" tile is sent at quarter.

Here each site gets a gate that reads the file's options (and the week where a shared copy could
run it elsewhere); off, the original instructions run. The patch's routines ($A2:9000-$91FF, the
same in weeks 3 and 4 at swapped places; week 2's is the first part of the bat's) are copied with
their save RAM addresses ($70:237D, $70:233E: the file's $37D, $33E) and the tile's address moved.
Message 265 in week 3 comes from the patch through the text hook (sword.chain_text); the other
languages' versions are ours (tools/lang.py, CHAINED_TEXT).
"""
import itemfix as IFX
import options as OP
import dis65816 as D
from bosses import cpu
from sword import ips, pbytes, only, Sites, changed_messages, chain_text
from weekswitch import Asm, BEQ, BNE, SRAM

ZIP = 'patches/ast_l3meter.zip'
FILES = {2: 'w2_l2meter.ips', 3: 'W3_l2meter.ips', 4: 'w4_l2meter.ips'}
LEVEL, FLAG, FOLLOWER = 0x7EF37D, 0x7EF33E, 0x7EF3CE
BAT_TEST = (0x85DF87, bytes.fromhex('af7df37e'))       # LDA $7EF37D (: CMP #1 : BCS)
BAT_GIVE = (0x85E059, bytes.fromhex('a9018f7df37e'))   # LDA #1 : STA $7EF37D
HUD = (0x8281B0, bytes.fromhex('226daf8e'))            # JSL $8EAF6D (weeks 3, 4)
RESCUE = (0x85FCF2, bytes.fromhex('8fcef37e'))         # STA $7EF3CE (A = 0; week 3)
# week 3's patch: the follower's routine with the tile upload at +$27, the HUD's, the bat's, the tile
W3_RESCUE, W3_HUD, W3_BAT, W3_TILE = (0xA29000, 97), (0xA29100, 75), (0xA29170, 36), (0xA29070, 16)
W4_SWAP = {0xA29000: 0xA29100, 0xA29100: 0xA29000, 0xA29170: 0xA29170, 0xA29070: 0xA29070}
UPLOAD = 0x27
MSG_WEEK, MSG = 3, 265
OLD_SAVE = (0x702000 + 0x37D, 0x702000 + 0x33E)        # the patch's save RAM addresses


def install(out, weeks, alloc, read_opts, root):
    """weeks: [W4] + lows; read_opts: options.read_stub's routine. Report lines."""
    P = {w: ips(root, ZIP, f) for w, f in FILES.items()}
    if any(p is None for p in P.values()):
        return [f'{ZIP} not found: the 1/4 magic meter left out']

    def put(make):
        n = len(make(0x808000))
        f, c = alloc(n)
        code = make(c)
        assert len(code) == n
        out[f:f + n] = code
        return c
    W = {x.week: x for x in weeks}
    rescue, hud, bat, tile = (pbytes(P[3], *x) for x in (W3_RESCUE, W3_HUD, W3_BAT, W3_TILE))
    # the three files: the same routines (week 4's at swapped places, week 2's the bat's first part)
    for a, n in (W3_RESCUE, W3_HUD, W3_TILE):
        assert pbytes(P[4], W4_SWAP[a], n) == pbytes(P[3], a, n).replace(b'\x22\x27\x90\xa2', b'\x22\x27\x91\xa2')
    assert pbytes(P[4], *W3_BAT) == bat.replace(b'\x22\x27\x90\xa2', b'\x22\x27\x91\xa2')
    assert pbytes(P[2], W3_BAT[0], 24) == bat[:23] + b'\x6b'
    only(P[2], ((W3_BAT[0], 24), (BAT_TEST[0] + 1, 1), (BAT_GIVE[0], 6)), 'magic: week 2')
    msgs = {}
    for w in (3, 4):
        r = W[w].rom if w in W else open(f'{root}/bszelda_ast{w}.smc', 'rb').read()[0x200:]
        tb = D.lorom_pc(0xBC8000)
        text = {D.lorom_snes(o) for o in P[w] if tb <= o < tb + 0x8000}
        code = (W3_RESCUE, W3_HUD) if w == 3 else ((W3_RESCUE[0], W3_HUD[1]), (W3_HUD[0], W3_RESCUE[1]))
        only(P[w], tuple((a, 1) for a in text) + code + (W3_BAT, W3_TILE, (BAT_TEST[0] + 1, 1),
                                                         (BAT_GIVE[0], 6), (HUD[0] + 1, 3))
             + (((RESCUE[0], 4),) if w == 3 else ()), f'magic: week {w}')
        msgs[w] = changed_messages(r, P[w])
    assert list(msgs[3]) == [MSG] and not msgs[4], 'magic: messages'
    for w in (2, 3, 4):
        assert pbytes(P[w], BAT_TEST[0] + 1, 1) == bytes([FLAG & 0xFF])
        assert pbytes(P[w], BAT_GIVE[0], 6) == b'\x22' + (0xA29170).to_bytes(3, 'little') + b'\xea\xea'
    assert pbytes(P[3], RESCUE[0], 4) == b'\x22' + (0xA29000).to_bytes(3, 'little')

    # copies: the tile, the follower's routine (with the upload), the bat's
    t = put(lambda org: tile)
    old_src = bytes.fromhex('a9708d0243a9908d0343a9a28d0443')                   # $A2:9070
    new_src = bytes([0xA9, t & 0xFF, 0x8D, 0x02, 0x43, 0xA9, t >> 8 & 0xFF, 0x8D, 0x03, 0x43, 0xA9, t >> 16, 0x8D, 0x04, 0x43])

    def moved(b):
        assert b.count(old_src) == 1
        b = b.replace(old_src, new_src)
        for old in OLD_SAVE:
            o = b'\x8f' + old.to_bytes(3, 'little')
            b = b.replace(o, b'\x8f' + (SRAM + (old & 0x1FFF)).to_bytes(3, 'little'))
        assert b'\x23\x70' not in b
        return b
    assert rescue[UPLOAD:UPLOAD + 6] == bytes.fromhex('ad12422980d0')
    f_rescue = put(lambda org: moved(rescue))

    def bat_code(org):
        b = bat.replace(b'\x22\x27\x90\xa2', b'\x22' + (f_rescue + UPLOAD).to_bytes(3, 'little'))
        for old in OLD_SAVE:
            b = b.replace(b'\x8f' + old.to_bytes(3, 'little'), b'\x8f' + (SRAM + (old & 0x1FFF)).to_bytes(3, 'little'))
        assert b'\x23\x70' not in b and bat.count(b'\x22\x27\x90\xa2') == 1
        return b
    f_bat = put(bat_code)

    def on(a, tag):                       # 8-bit A: branches to tag when the option is off
        a.long(0x22, read_opts); a(0x29, OP.MAGIC, (BEQ, tag))

    def g_test(org):                      # JSL from $85:DF87, 8-bit A
        a = Asm(org)
        on(a, 'off'); a.long(0xAF, FLAG); a(0x6B)
        a('off:'); a.long(0xAF, LEVEL); a(0x6B)
        return a.done()

    def g_give(org):                      # JSL from $85:E059, 8-bit A
        a = Asm(org)
        on(a, 'off'); a.long(0x5C, f_bat)
        a('off:', BAT_GIVE[1], 0x6B)
        return a.done()

    def g_rescue(org):                    # JSL from $85:FCF2, 8-bit A = 0
        a = Asm(org)
        on(a, 'off'); a.long(0xAF, IFX.WEEK); a(0xC9, 3, (BNE, 'off')); a.long(0x5C, f_rescue)
        a('off:', 0xA9, 0x00, RESCUE[1], 0x6B)
        return a.done()
    S = Sites(out, weeks)
    where = []
    test, give = put(g_test), put(g_give)
    for x in weeks:
        if x.week not in (2, 3, 4):
            continue
        for (a, old), g, tail in ((BAT_TEST, test, b''), (BAT_GIVE, give, b'\xea\xea')):
            p = D.lorom_pc(a)
            assert x.rom[p:p + len(old)] == old, f'magic: week {x.week}: ${a:06X}'
            where.append(S.hook(x, a, old, b'\x22' + g.to_bytes(3, 'little') + tail, 'magic'))
        if x.week == 3:
            p = D.lorom_pc(RESCUE[0])
            assert x.rom[p - 2:p + 4] == b'\xa9\x00' + RESCUE[1]
            where.append(S.hook(x, RESCUE[0], RESCUE[1], b'\x22' + put(g_rescue).to_bytes(3, 'little'), 'magic'))
    huds = {}
    for x in weeks:
        if x.week not in (3, 4):
            continue
        p = D.lorom_pc(HUD[0])
        assert x.rom[p:p + 4] == HUD[1], f'magic: week {x.week}: ${HUD[0]:06X}'
        o = x.image_offset(p)
        cur = bytes(out[o:o + 4])
        assert cur[0] == 0x22, f'magic: week {x.week}: ${HUD[0]:06X} holds {cur.hex()}'
        if cur not in huds:
            b = moved(hud)
            assert b.count(HUD[1]) == 2
            f_hud = put(lambda org, b=b: b.replace(HUD[1], cur))

            def g_hud(org, f_hud=f_hud, t=int.from_bytes(cur[1:4], 'little')):   # JSL from $82:81B0, 8-bit A
                a = Asm(org)
                a(0x08, 0x48); on(a, 'off'); a(0x68, 0x28); a.long(0x5C, f_hud)
                a('off:', 0x68, 0x28); a.long(0x5C, t)
                return a.done()
            huds[cur] = put(g_hud)
        where.append(S.hook(x, HUD[0], cur, b'\x22' + huds[cur].to_bytes(3, 'little'), 'magic'))
    rep = ['hooks at ' + ' '.join(f'${x:06X}' for x in where if x)
           + f'; routines ${f_rescue:06X} ${f_bat:06X}, tile ${t:06X}']
    if MSG_WEEK in W:
        def check(a, out):
            on(a, out); a.long(0xAF, IFX.WEEK); a(0xC9, MSG_WEEK, (BNE, out))
        s = chain_text(out, W[MSG_WEEK], put, check, MSG, msgs[MSG_WEEK][MSG])
        rep.append(f'message {MSG} (week {MSG_WEEK}) via ${s:06X}')
    return rep
