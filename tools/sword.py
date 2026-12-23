"""The sword picks up items, and smashes pots: cartridge settings on the OPTIONS page
(optionspage.GRAB, optionspage.POTS; docs/merge-plan.md 5ah). Both read the setting where
they act, so a change takes effect at once; with a setting off, the original code runs.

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
"""
import os
import zipfile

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
    return rep
