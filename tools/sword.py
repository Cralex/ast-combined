"""The sword picks up items and smashes pots, the hurricane spin, the lamp burns enemies:
cartridge settings on the OPTIONS page (optionspage.GRAB, POTS, HURRICANE, LAMP;
docs/merge-plan.md 5ah, 5ai). Each reads its setting where it acts, so a change takes effect
at once; with a setting off, the original code runs.

- Grab items (patches/ast_grab_items.zip, ast_grab_items.ips, one file for all weeks,
  headered): the routine at $86:E95B that ends a sprite's hitbox (ADC #0 : STA $09 : RTS)
  calls the patch's code ($86:F300-$F37F), which for the item drops (sprites $D8-$E6), with
  no spin charge ($79 = 0) and while the sword swings ($3C), gives them the sword's hitbox. Its tables are
  read with the data bank (the week's own $86 copy, as the original's), so one copy serves.
- Pots (patches/potsast.zip, ast_pot_v2.ips, one file, headered): two hooks in $81's tile
  interaction ($81:DB91 LDA $0301 : AND #$0002 : BEQ $DB8A, the hammer test; $81:DBD0
  CMP #$4040 : BNE) jump to the patch's code ($9D:F790-$F7F8), which lets the sword's tiles
  (from the second sword on) break pots as the hammer does. It jumps back into $81, so one
  copy per $81 copy (return addresses moved).
- Hurricane spin (patches/ast_hurricane.zip, w4_hurricane.ips, week 4 only, headered): holding B
  (alone) through a spin attack with the Master Sword ($7EF359 = 4) and enough magic spins on.
  Two sites in the spin's end ($87:A839, where the spin starts over, and $87:A88A, where it
  ends) call its routines ($87:F7D0 in bank $87; $A4:F030 and $A4:F0C0), with a flag at
  $7F5008. Here the $87 routine goes at its own address in week 4's $87 (shared with week 3), the
  $A4 code anywhere (its JMPs moved), and both sites' gates need the setting and week 4; off,
  the flag is cleared and the original instructions run. Its new line in message 311 (the
  Master Sword: "Hold B while spinning for the hurricane.") replaces the original when the
  setting is on, in week 4, through the text hook at $8E:993C (chained after Item Fix's).
- Lamp burns enemies (patches/ast_lamp_burnsEnemies.zip, one file for all weeks, headered):
  the lamp flame's entry in the ancilla handler table ($88:83E7: $E638) points to a routine
  that sets the flame up as the fire rod's flame ($0C54,X = 1, then the fire rod's handler
  $88:86EC). Here the entry points to a gate at the patch's $88:F516 (one copy, all weeks).
"""
import os
import zipfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import dis65816 as D
import optionspage as OPG
from bosses import cpu
from weekswitch import Asm, BEQ, BNE

GRAB_ZIP, GRAB_IPS = 'patches/ast_grab_items.zip', 'ast_grab_items.ips'
POTS_ZIP, POTS_IPS = 'patches/potsast.zip', 'ast_pot_v2.ips'
GRAB_SITE, GRAB_OLD = 0x86E95B, bytes.fromhex('69008509')          # ADC #0 : STA $09
GRAB_HOOK = bytes.fromhex('2220f386')                               # JSL $86F320
GRAB_CODE = ((0x86F300, 21), (0x86F320, 96))                        # F300: the sprite test; F320: the entry
POTS_SITES = ((0x81DB91, bytes.fromhex('ad0103290200f0f1'), bytes.fromhex('5c90f79deaeaeaea')),
              (0x81DBD0, bytes.fromhex('c94040d015'), bytes.fromhex('5cc0f79dea')))
POTS_CODE = (0x9DF790, 105)
POTS_ENTRIES = (0x00, 0x30)                                         # $F790, $F7C0
POTS_BACK = (0x81DB8A, 0x81DB99, 0x81DBD5, 0x81DBEA)                # where its JMLs go
HUR_ZIP, HUR_IPS = 'patches/ast_hurricane.zip', 'w4_hurricane.ips'
HUR_START = (0x87A839, bytes.fromhex('64672257e28720beb7a903855d'))   # STZ $67 : JSL $87E257 : JSR $B7BE : LDA #3 : STA $5D
HUR_END = (0x87A88A, bytes.fromhex('a900855d'))                    # LDA #0 : STA $5D
HUR_87 = (0x87F7D0, 33)
HUR_A4 = (0xA4F030, 192)                                           # entries $F030 (end), $F0C0 (start)
HUR_JMPS = (0xF0E2, 0xF0A3, 0xF099)
HUR_FLAG = 0x7F5008
HUR_MSG = 311
LAMP_ZIP, LAMP_IPS = 'patches/ast_lamp_burnsEnemies.zip', 'ast_lampburnsEnemies.ips'
LAMP_ENTRY, LAMP_OLD = 0x8883E7, 0xE638
LAMP_CODE = (0x88F516, 12)                                         # JSR $EFC5 : LDA #1 : STA $0C54,X : JSR $86EC : RTS


def ips(root, zp, name):
    p = os.path.join(root, zp)
    if not os.path.exists(p):
        return None
    d = zipfile.ZipFile(p).read(name)
    assert d[:5] == b'PATCH'
    i, m = 5, {}
    while d[i:i + 3] != b'EOF':
        o = int.from_bytes(d[i:i + 3], 'big') - 0x200
        n = int.from_bytes(d[i + 3:i + 5], 'big'); i += 5
        b = bytes([d[i + 2]]) * int.from_bytes(d[i:i + 2], 'big') if n == 0 else d[i:i + n]
        i += 3 if n == 0 else n
        for k, x in enumerate(b):
            m[o + k] = x
    return m


def pbytes(P, a, n):
    p = D.lorom_pc(a)
    assert all(p + k in P for k in range(n)), f'sword: ${a:06X} not in the patch'
    return bytes(P[p + k] for k in range(n))


def only(P, spans, what):
    """Every byte of the patch is in spans ((address, length), ...)."""
    known = {D.lorom_pc(a) + k for a, n in spans for k in range(n)}
    extra = sorted(set(P) - known)
    assert not extra, f'{what}: unexpected bytes at ' + ' '.join(f'${D.lorom_snes(o):06X}' for o in extra[:5])


class Sites:
    def __init__(self, out, weeks):
        self.out, self.weeks, self.done = out, weeks, {}

    def hook(self, W, a, old, new, what):
        """new over old at a in week W's copy; a copy shared by weeks gets the same hook."""
        o = W.image_offset(D.lorom_pc(a))
        if o is None:
            raise SystemExit(f'{what}: week {W.week}: ${a:06X} not in the image')
        if o in self.done:
            if self.done[o] != new:
                raise SystemExit(f'{what}: week {W.week}: ${a:06X} shared with another week, different hook')
            return None
        got = bytes(self.out[o:o + len(old)])
        if got != old:
            raise SystemExit(f'{what}: week {W.week}: ${a:06X} holds {got.hex()}, not {old.hex()}')
        self.out[o:o + len(new)] = new
        self.done[o] = new
        return cpu(o)


def install(out, weeks, alloc, settings, root):
    """weeks: [W4] + lows; settings: optionspage.settings_stub's routine. Report lines."""
    def put(make):
        n = len(make(0x808000))
        f, c = alloc(n)
        code = make(c)
        assert len(code) == n
        out[f:f + n] = code
        return c
    rep = []
    S = Sites(out, weeks)
    for W in weeks:
        r = W.rom
        assert r[D.lorom_pc(GRAB_SITE):D.lorom_pc(GRAB_SITE) + 4] == GRAB_OLD, f'grab: week {W.week}'
        for a, old, new in POTS_SITES:
            assert r[D.lorom_pc(a):D.lorom_pc(a) + len(old)] == old, f'pots: week {W.week}: ${a:06X}'

    # grab items
    P = ips(root, GRAB_ZIP, GRAB_IPS)
    if P is None:
        rep.append(f'{GRAB_ZIP} not found: grab items left out')
    else:
        only(P, GRAB_CODE + ((GRAB_SITE, 4),), 'grab')
        assert pbytes(P, GRAB_SITE, 4) == GRAB_HOOK
        a0, n0 = GRAB_CODE[0]
        a1, n1 = GRAB_CODE[1]
        body = pbytes(P, a0, n0) + b'\xff' * (a1 - a0 - n0) + pbytes(P, a1, n1)
        assert body[a1 - a0:a1 - a0 + 4] == GRAB_OLD

        def code(org):
            b = bytearray(body)
            for old, off in ((b'\x4c\x00\xf3', 0), (b'\x4c\x2c\xf3', 0x2C)):
                assert b.count(old) == 1
                i = b.index(old); b[i + 1:i + 3] = ((org + off) & 0xFFFF).to_bytes(2, 'little')
            return bytes(b)
        grab = put(code)

        def gate(org):                       # JSL from the site, 8-bit A
            a = Asm(org)
            a(GRAB_OLD, 0x08, 0x48)          # the two moved instructions : PHP : PHA
            a.long(0x22, settings); a(0x29, OPG.GRAB, (BEQ, 'off'))
            a(0x68, 0x28); a.long(0x5C, grab + (a1 - a0) + 4)    # on: the patch, from LDA $79
            a('off:', 0x68, 0x28, 0x6B)
            return a.done()
        g = put(gate)
        where = [S.hook(W, GRAB_SITE, GRAB_OLD, b'\x22' + g.to_bytes(3, 'little'), 'grab') for W in weeks]
        rep.append(f'grab items: hooks at ' + ' '.join(f'${x:06X}' for x in where if x)
                   + f', gate ${g:06X}, code ${grab:06X}')

    # pots
    P = ips(root, POTS_ZIP, POTS_IPS)
    if P is None:
        rep.append(f'{POTS_ZIP} not found: pot smashing left out')
    else:
        only(P, (POTS_CODE,) + tuple((a, len(new)) for a, old, new in POTS_SITES), 'pots')
        for a, old, new in POTS_SITES:
            assert pbytes(P, a, len(new)) == new
        body = pbytes(P, *POTS_CODE)
        copies, where = {}, []
        for W in weeks:
            back = tuple(cpu(W.image_offset(D.lorom_pc(t))) for t in POTS_BACK)
            if back not in copies:
                def code(org, back=back):
                    b = bytearray(body)
                    for t, n in zip(POTS_BACK, back):
                        old = b'\x5c' + t.to_bytes(3, 'little')
                        assert b.count(old) >= 1
                        b[:] = b.replace(old, b'\x5c' + n.to_bytes(3, 'little'))
                    return bytes(b)
                c = put(code)
                b8a, b99, bd5, bea = back

                def gate1(org):                  # JML from $81:DB91, 16-bit A
                    a = Asm(org)
                    a.long(0x22, settings); a(0x29, OPG.POTS, 0x00, (BEQ, 'off'))
                    a.long(0x5C, c + POTS_ENTRIES[0])
                    a('off:', 0xAD, 0x01, 0x03, 0x29, 0x02, 0x00, (BNE, 'ham')); a.long(0x5C, b8a)
                    a('ham:'); a.long(0x5C, b99)
                    return a.done()

                def gate2(org):                  # JML from $81:DBD0, 16-bit A = the tile
                    a = Asm(org)
                    a(0x48); a.long(0x22, settings); a(0x29, OPG.POTS, 0x00, (BEQ, 'off'))
                    a(0x68); a.long(0x5C, c + POTS_ENTRIES[1])
                    a('off:', 0x68, 0xC9, 0x40, 0x40, (BNE, 'ne')); a.long(0x5C, bd5)
                    a('ne:'); a.long(0x5C, bea)
                    return a.done()
                copies[back] = (put(gate1), put(gate2), c)
            g1, g2, c = copies[back]
            for (a, old, new), g in zip(POTS_SITES, (g1, g2)):
                x = S.hook(W, a, old, b'\x5c' + g.to_bytes(3, 'little') + b'\xea' * (len(old) - 4), 'pots')
                if x:
                    where.append(x)
        rep.append('pot smashing: hooks at ' + ' '.join(f'${x:06X}' for x in where) + '; code '
                   + ' '.join(f'${c:06X}' for _, _, c in copies.values()))
    rep += hurricane(out, weeks, put, settings, root, S)
    rep += lamp(out, weeks, settings, root, S)
    return rep


def place(out, weeks, a, data, what):
    """Code that must run in its bank, at the patch's own address a in week 4's copy (the
    Item Fix way): the image must still hold week 4's $FF filler there, never read in the
    logs of the weeks that use this copy."""
    import glob
    W4 = next(W for W in weeks if W.week == 4)
    p = D.lorom_pc(a)
    o = W4.image_offset(p)
    n = len(data)
    if bytes(out[o:o + n]) != b'\xff' * n or bytes(W4.rom[p:p + n]) != b'\xff' * n:
        raise SystemExit(f'{what}: ${a:06X} is not free in the image')
    for W in weeks:
        if W.image_offset(p) != o:
            continue
        cdl = D.load(f'{ROOT_DIR}/bszelda_ast{W.week}.smc', sorted(glob.glob(f'{ROOT_DIR}/cdl/week{W.week}*.cdl')))[1]
        if any(cdl[p:p + n]):
            raise SystemExit(f'{what}: ${a:06X} is read in week {W.week}')
    out[o:o + n] = data
    return a


def changed_messages(r, P):
    """{message number: the patch's version} for the messages patch P (ips()) changes in ROM r."""
    import text as TX
    tb = D.lorom_pc(0xBC8000)
    fe = bytes(r[D.lorom_pc(0x9CC016):D.lorom_pc(0x9CC016) + 0x101])
    new = bytearray(r)
    for o, v in P.items():
        new[o] = v
    a0, b0 = TX.messages(bytes(r[tb:tb + 0x8000]), fe), TX.messages(bytes(new[tb:tb + 0x8000]), fe)
    assert a0 and b0 and a0 == b0, 'the text walk'
    return {i: bytes(new[tb + a0[i]:tb + a0[i + 1]]) for i in range(len(a0) - 1)
            if r[tb + a0[i]:tb + a0[i + 1]] != new[tb + a0[i]:tb + a0[i + 1]]}


CHAINED = []    # (week, message, check) of each chain_text, for tools/lang.py (build_merged clears it)


def chain_text(out, W, put, check, msg_id, msg):
    """Message msg_id (in the weeks check picks) comes from a copy of msg: a stub chained at the
    text hook $8E:993C of week W's copy (after Item Fix's; tools/lang.py's comes after, for the
    other languages: it shows its own version of the message under the same check, CHAINED).
    check(a, out): 8-bit A, branches to label out (default 'out') when the copy is not wanted.
    Returns the stub's address."""
    import itemfix as IFX
    o = W.image_offset(D.lorom_pc(IFX.TEXT_HOOK))
    cur = bytes(out[o:o + 7])
    if cur == IFX.TEXT_HOOK_BYTES:
        before = lambda a: (a(0xA9, 0x7F, 0x7F), a.long(0x8F, 0x7F1200))
    else:
        assert cur[0] == 0x22 and cur[4:] == b'\xea' * 3, f'text hook holds {cur.hex()}'
        before = lambda a: a.long(0x22, int.from_bytes(cur[1:4], 'little'))
    m = put(lambda org: msg)

    def stub(org):                          # 16-bit M/X
        a = Asm(org)
        before(a)
        a(0x08, 0x48, 0xE2, 0x20); check(a, 'out')
        a(0xC2, 0x20, 0xAD, IFX.MESSAGE_ID & 0xFF, IFX.MESSAGE_ID >> 8, 0xC9, msg_id & 0xFF, msg_id >> 8, (BNE, 'out'))
        a(0xA9, m & 0xFF, m >> 8 & 0xFF, 0x85, 0x04, 0xA9, m >> 16, 0x00, 0x85, 0x06)
        a('out:', 0xC2, 0x20, 0x68, 0x28, 0x6B)
        return a.done()
    s = put(stub)
    out[o:o + 7] = b'\x22' + s.to_bytes(3, 'little') + b'\xea' * 3
    CHAINED.append((W.week, msg_id, check))
    return s


def hurricane(out, weeks, put, settings, root, S):
    import itemfix as IFX
    P = ips(root, HUR_ZIP, HUR_IPS)
    if P is None:
        return [f'{HUR_ZIP} not found: hurricane spin left out']
    W4 = next(W for W in weeks if W.week == 4)
    r = W4.rom
    new_start = bytes.fromhex('20d0f7eaeaea20beb722c0f0a4')
    assert pbytes(P, HUR_START[0], 13) == new_start and pbytes(P, HUR_END[0], 4) == bytes.fromhex('2230f0a4')
    for a, old in (HUR_START, HUR_END):
        assert r[D.lorom_pc(a):D.lorom_pc(a) + len(old)] == old, f'hurricane: ${a:06X}'
    tb = D.lorom_pc(0xBC8000)
    text_bytes = {o for o in P if tb <= o < tb + 0x8000}
    only(P, (HUR_87, HUR_A4, (HUR_START[0], 13), (HUR_END[0], 4))
         + tuple((D.lorom_snes(o), 1) for o in text_bytes), 'hurricane')
    msgs = changed_messages(r, P)            # message 311, as the patch has it
    assert list(msgs) == [HUR_MSG], f'hurricane: messages {list(msgs)}'

    r87 = pbytes(P, *HUR_87)
    f87 = place(out, weeks, HUR_87[0], r87, 'hurricane')
    body = pbytes(P, *HUR_A4)

    def a4code(org):
        b = bytearray(body)
        for t in HUR_JMPS:
            old = b'\x4c' + t.to_bytes(2, 'little')
            assert b.count(old) == 1
            i = b.index(old); b[i + 1:i + 3] = ((org + t - (HUR_A4[0] & 0xFFFF)) & 0xFFFF).to_bytes(2, 'little')
        return bytes(b)
    a4 = put(a4code)

    def gate(entry, off):                   # JSL from a site, 8-bit A
        def make(org):
            a = Asm(org)
            a.long(0x22, settings); a(0x29, OPG.HURRICANE, (BEQ, 'off'))
            a.long(0xAF, IFX.WEEK); a(0xC9, 4, (BNE, 'off'))
            a.long(0x5C, a4 + entry)
            a('off:'); off(a); a(0x6B)
            return a.done()
        return put(make)
    g_end = gate(0x00, lambda a: (a(0xA9, 0x00), a.long(0x8F, HUR_FLAG), a(0x85, 0x5D)))
    g_start = gate(0x90, lambda a: a(0xA9, 0x03, 0x85, 0x5D))
    S.hook(W4, HUR_START[0], HUR_START[1], b'\x20' + (f87 & 0xFFFF).to_bytes(2, 'little') + new_start[3:9]
           + b'\x22' + g_start.to_bytes(3, 'little'), 'hurricane')
    S.hook(W4, HUR_END[0], HUR_END[1], b'\x22' + g_end.to_bytes(3, 'little'), 'hurricane')

    # message 311 in week 4 with the setting on: the patch's version
    def check(a, out):
        a.long(0x22, settings); a(0x29, OPG.HURRICANE, (BEQ, out))
        a.long(0xAF, IFX.WEEK); a(0xC9, 4, (BNE, out))
    s = chain_text(out, W4, put, check, HUR_MSG, msgs[HUR_MSG])
    return [f'hurricane spin: hooks at ${HUR_START[0]:06X} ${HUR_END[0]:06X} (week 4), '
            f'$87 routine ${f87:06X}, code ${a4:06X}, message {HUR_MSG} via ${s:06X}']


def lamp(out, weeks, settings, root, S):
    P = ips(root, LAMP_ZIP, LAMP_IPS)
    if P is None:
        return [f'{LAMP_ZIP} not found: lamp burns enemies left out']
    only(P, (LAMP_CODE, (LAMP_ENTRY, 2)), 'lamp')
    assert pbytes(P, LAMP_ENTRY, 2) == (LAMP_CODE[0] & 0xFFFF).to_bytes(2, 'little')
    body = pbytes(P, *LAMP_CODE)
    assert body == bytes.fromhex('20c5efa9019d540c20ec8660')
    old = LAMP_OLD.to_bytes(2, 'little')
    for W in weeks:
        p = D.lorom_pc(LAMP_ENTRY)
        assert W.rom[p:p + 2] == old, f'lamp: week {W.week}'
        q = D.lorom_pc(0x880000 | LAMP_OLD)
        assert W.rom[q:q + 3] == body[:3], f'lamp: week {W.week}: $88:{LAMP_OLD:04X}'

    def make(org):                          # from the handler table (JMP ($0000)), 8-bit A, X = the ancilla
        a = Asm(org)
        a.long(0x22, settings); a(0x29, OPG.LAMP, (BNE, 'on'))
        a(0x4C, LAMP_OLD & 0xFF, LAMP_OLD >> 8)
        a('on:', body)
        return a.done()
    g = place(out, weeks, LAMP_CODE[0], make(LAMP_CODE[0]), 'lamp')
    where = [S.hook(W, LAMP_ENTRY, old, (g & 0xFFFF).to_bytes(2, 'little'), 'lamp') for W in weeks]
    return [f'lamp burns enemies: handler entry ' + ' '.join(f'${x:06X}' for x in where if x) + f' -> ${g:06X}']
