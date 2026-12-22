"""Cancel flute transport, always on (docs/merge-plan.md 5ag).

The site's patch (patches/ast_cancel_flute.zip, ast_cancel_flute_w{1-4}.ips, headered): on the
bird's map (the overworld map module in $8A), B alone closes the map without flying anywhere,
and a small blinking B shows that it can. Its routines sit at $86:F2C0-$F43E; here they go in
allocated space, one shared copy, with a copy per $8A copy of the two that jump back into it:

- $8A:8023 LDA #$10 : STA $C8 -> JSL dma: the same, then (at the next vertical blank) the B
  tile (32 bytes, 2bpp) to VRAM $47E0.
- $8A:80D0 LDA $F2 : ORA $F0 : AND #$C0 -> JML press: no A/B/X/Y held goes back to $8A:80DE;
  otherwise INC $0200 (the map closes) and, when B alone is held, a flag ($7F5006) = 1.
- $8A:813C BEQ (weeks 3-4: $813A) -> NOP NOP, and $8A:8159 ($8157) STA $0B : LDX #$10 ->
  JSL draw: the same, then the sprite moved for the B while it blinks.
- $8A:8232 ($8230) JSL $82:E0A5 (the flight; in a copy shared by two weeks, the bank sharing's
  JML to the week's variant) -> JML leave: those 4 bytes unless the flag is set;
  the flag cleared.
The French translation carries the same routines (lang.MAP_CODE), left out there.
"""
import io
import os
import zipfile

import dis65816 as D
from bosses import cpu

ZIP = 'patches/ast_cancel_flute.zip'
FLAG = 0x7F5006
ORG = 0x86F2C0
# (address in weeks 1-2, in weeks 3-4, original bytes)
SITES = {'dma': (0x8A8023, 0x8A8023, bytes.fromhex('a91085c8')),
         'press': (0x8A80D0, 0x8A80D0, bytes.fromhex('a5f205f029c0')),
         'blink': (0x8A813C, 0x8A813A, bytes.fromhex('f022')),
         'draw': (0x8A8159, 0x8A8157, bytes.fromhex('850ba210')),
         'leave': (0x8A8232, 0x8A8230, bytes.fromhex('22a5e082'))}
FLIGHT, BACK = 0x82E0A5, 0x8A80DE
# the patch's routines: (start, length)
LEAVE, PRESS, TILE, DRAW, DMA = (0x86F2C0, 19), (0x86F2E0, 29), (0x86F3A0, 32), (0x86F3D1, 43), (0x86F400, 63)
PAD = ((0x86F3D0, 1), (0x86F3FC, 4), (0x86F43F, 1))   # the patch's filler bytes between them


def load(root):
    """{week: {LoROM offset: byte}}, or None without the zip."""
    p = os.path.join(root, ZIP)
    if not os.path.exists(p):
        return None
    z = zipfile.ZipFile(p)
    out = {}
    for w in (1, 2, 3, 4):
        d = z.read(f'ast_cancel_flute_w{w}.ips')
        assert d[:5] == b'PATCH'
        i, m = 5, {}
        while d[i:i + 3] != b'EOF':
            o = int.from_bytes(d[i:i + 3], 'big') - 0x200
            n = int.from_bytes(d[i + 3:i + 5], 'big'); i += 5
            b = bytes([d[i + 2]]) * int.from_bytes(d[i:i + 2], 'big') if n == 0 else d[i:i + n]
            i += 3 if n == 0 else n
            for k, x in enumerate(b):
                m[o + k] = x
        out[w] = m
    return out


def pbytes(P, a, n):
    p = D.lorom_pc(a)
    assert all(p + k in P for k in range(n)), f'flute: ${a:06X} not in the patch'
    return bytes(P[p + k] for k in range(n))


def check(P, rom, w):
    """The week's patch is the expected one: the routines as week 4's, the hooks as SITES says."""
    s = 1 if w <= 2 else 0
    hooks = {'dma': bytes.fromhex('2200f486'), 'press': bytes.fromhex('5ce0f286eaea'),
             'blink': bytes.fromhex('eaea'), 'draw': bytes.fromhex('22d1f386'), 'leave': bytes.fromhex('22c0f286')}
    for k, (a12, a34, old) in SITES.items():
        a = a12 if s else a34
        assert pbytes(P, a + (k == 'leave'), len(old) - (k == 'leave')) == hooks[k][k == 'leave':], f'flute: week {w}: {k}'
        assert rom[D.lorom_pc(a):D.lorom_pc(a) + len(old)] == old, f'flute: week {w}: ${a:06X}'
    known = {D.lorom_pc(a + (k == 'leave')) + i for k, (a12, a34, old) in SITES.items()
             for a in [a12 if s else a34] for i in range(len(old) - (k == 'leave'))}
    known |= {D.lorom_pc(a) + i for a, n in (LEAVE, PRESS, TILE, DRAW, DMA) + PAD for i in range(n)}
    extra = [o for o in P if o not in known and P[o] != rom[o]]
    assert not extra, f'flute: week {w}: unexpected bytes at ' + ' '.join(f'${D.lorom_snes(o):06X}' for o in extra[:5])


def install(out, weeks, alloc, root):
    """weeks: [W4] + lows. Returns report lines, or None without the patch."""
    P = load(root)
    if P is None:
        return None
    for W in weeks:
        check(P[W.week], W.rom, W.week)
    P4 = P[4]

    def put(data):
        f, c = alloc(len(data))
        out[f:f + len(data)] = data
        return c
    tile = put(pbytes(P4, *TILE))
    dma = bytearray(pbytes(P4, *DMA))
    for old, new in ((bytes.fromhex('a9a0f3'), b'\xa9' + (tile & 0xFFFF).to_bytes(2, 'little')),
                     (bytes.fromhex('a9868d0443'), bytes([0xA9, tile >> 16, 0x8D, 0x04, 0x43]))):
        assert dma.count(old) == 1
        i = dma.index(old); dma[i:i + len(new)] = new
    dma = put(bytes(dma))
    draw = put(pbytes(P4, *DRAW))
    done, leaves, presses, report = {}, {}, {}, []

    def leave_stub(orig, ret):
        """Reached by JML from the leave site (8-bit A): clear the flag; B pressed: back to ret
        (A = 0, as the patch leaves it); else the site's own 4 bytes: the JSL to the flight (then
        back to ret) or the bank-sharing JML to the week's variant (which comes back itself)."""
        a = bytearray(b'\xaf' + FLAG.to_bytes(3, 'little') + b'\x48\xa9\x00\x8f' + FLAG.to_bytes(3, 'little')
                      + b'\x68\xc9\x01')
        call = bytes(orig) + (b'\x5c' + ret.to_bytes(3, 'little') if orig[0] == 0x22 else b'')
        a += bytes([0xF0, len(call)]) + call + b'\xa9\x00\x5c' + ret.to_bytes(3, 'little')
        return bytes(a)
    for W in weeks:
        s = 1 if W.week <= 2 else 0
        sites = {}
        for k, (a12, a34, old) in SITES.items():
            a = a12 if s else a34
            o = W.image_offset(D.lorom_pc(a))
            if o is None:
                raise SystemExit(f'flute: week {W.week}: ${a:06X} not in the image')
            sites[k] = (a, o, old)
        back = cpu(W.image_offset(D.lorom_pc(BACK)))
        assert back == cpu(sites['press'][1]) + BACK - SITES['press'][0]
        if back not in presses:
            pr = bytearray(pbytes(P4, *PRESS))
            assert pr[8:12] == bytes.fromhex('5cde808a'); pr[9:12] = back.to_bytes(3, 'little')
            presses[back] = put(bytes(pr))
        a, o, old = sites['leave']
        here = bytes(out[o:o + 4])
        if o not in done:
            if here != b'\x22' + W.address(FLIGHT).to_bytes(3, 'little') and here[0] != 0x5C:
                raise SystemExit(f'flute: week {W.week}: ${a:06X} holds {here.hex()}, not the flight\'s JSL or a hook')
            key = (here, cpu(o) + 4)
            if key not in leaves:
                leaves[key] = put(leave_stub(*key))
            leave = leaves[key]
        else:
            leave = int.from_bytes(done[o][1:], 'little')
        new = {'dma': b'\x22' + dma.to_bytes(3, 'little'),
               'press': b'\x5c' + presses[back].to_bytes(3, 'little') + b'\xea\xea',
               'blink': b'\xea\xea', 'draw': b'\x22' + draw.to_bytes(3, 'little'),
               'leave': b'\x5c' + leave.to_bytes(3, 'little')}
        where = []
        for k, (a, o, old) in sites.items():
            if o in done:
                if done[o] != new[k]:
                    raise SystemExit(f'flute: week {W.week}: ${a:06X} shared with another week, different hook')
                continue
            got = bytes(out[o:o + len(old)])
            if k != 'leave' and got != old:
                raise SystemExit(f'flute: week {W.week}: ${a:06X} holds {got.hex()}, not {old.hex()}')
            out[o:o + len(new[k])] = new[k]
            done[o] = new[k]
            where.append(cpu(o))
        report.append(f'week {W.week}: ' + ('hooks at ' + ' '.join(f'${x:06X}' for x in where) if where
                                            else "the hooks in an earlier week's copy"))
    report.append(f'routines: dma ${dma:06X} draw ${draw:06X} tile ${tile:06X}; leave '
                  + ' '.join(f'${x:06X}' for x in leaves.values()) + '; press ' + ' '.join(f'${x:06X}' for x in presses.values()))
    return report
