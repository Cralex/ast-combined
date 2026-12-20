"""Stronger bosses, per file (option bit BOSSES, tools/options.py; docs/merge-plan.md 5ab).

Con's patches (patches/strong_bosses/w{N}_str_boss.ips, "bosses need twice as many hits")
change, per week:
- boss hit points in the sprite HP table $8D:B0D1 (one byte per sprite type, read only by
  $8D:B787 LDA $B0D1,Y : STA $0E50,X when a sprite is set up). The table is the same in every
  week, but each week's patch raises that week's bosses only;
- week 1: $85:9E10 LDA #$30 : STA $0E50,Y (a boss's second form) -> #$60;
- week 2: the boss music routine $A0:8800 (music $15 when the boss's HP is full), for the
  new HP: one more LSR and CMP #$60;
- week 4: $86:DF61 LDA $8DB84F,X (damage class) -> JSL to the patch's own stub, and
  $9D:8F54 / $9D:8FCD LDA $0EC0,X : CMP #$02 -> CMP #$04 (a boss's phase count).

In the merged image these places are shared between weeks (week 4's bank $85 holds week 1's
$85:9E10, week 3 runs week 4's $8D:B787 ...), so each is replaced by a JSL (or JML) to a stub
that does the patched thing only when the file has the option and $7FFFF9 is the patch's
week, and the original instruction otherwise.
"""
import dis65816 as D
from weekswitch import Asm, BEQ, BNE, BRA
import options as OP

WEEK = 0x7FFFF9
HP = 0x8DB0D1                  # sprite HP table, 0xF3 sprite types
HP_LEN = 0xF3
HP_READ = (0x8DB787, 'b9d1b09d500e')          # LDA $B0D1,Y : STA $0E50,X
W1_SITE = (0x859E10, 'a93099500e')            # LDA #$30 : STA $0E50,Y
W2_MUSIC = 0xA08800                           # LDA $0E50,X : LSR : LSR : TAY : ... RTL
W4_DAMAGE = (0x86DF61, 'bf4fb88d')            # LDA $8DB84F,X
W4_STUB = 0x86F260                            # the patch's stub (free space in week 4)
W4_PHASE = [(0x9D8F54, 'bdc00ec902'), (0x9D8FCD, 'bdc00ec902')]   # LDA $0EC0,X : CMP #$02


def ips(path):
    """Hunks of a headered IPS (offsets $200 too high) -> [(LoROM SNES address, bytes)]."""
    d, i, out = open(path, 'rb').read(), 5, []
    assert d[:5] == b'PATCH', path
    while d[i:i + 3] != b'EOF':
        o, n = int.from_bytes(d[i:i + 3], 'big') - 0x200, int.from_bytes(d[i + 3:i + 5], 'big')
        i += 5
        if n == 0:
            n, v = int.from_bytes(d[i:i + 2], 'big'), d[i + 2:i + 3]
            out.append((D.lorom_snes(o) | 0x800000, v * n)); i += 3
        else:
            out.append((D.lorom_snes(o) | 0x800000, d[i:i + n])); i += n
    return out


def cpu(off):
    """CPU address of image offset off (in the $8000-$FFFF half of a bank)."""
    assert off & 0xFFFF >= 0x8000
    return (0x80 | off >> 16) << 16 | off & 0xFFFF if off < 0x400000 else (off - 0x400000)


def read(path, week, rom):
    """One week's patch, split by kind; exits on anything not known."""
    p = {'hp': {}}
    for a, v in ips(path):
        if HP <= a and a + len(v) <= HP + HP_LEN:
            for k, b in enumerate(v):
                if b != rom[D.lorom_pc(a) + k]:
                    p['hp'][a - HP + k] = b
        elif (week, a) == (1, W1_SITE[0] + 1) and len(v) == 1:
            p['w1'] = v[0]
        elif (week, a) == (2, W2_MUSIC + 5):
            p['w2'] = v
        elif (week, a) == (4, W4_DAMAGE[0]) and v == b'\x22' + W4_STUB.to_bytes(3, 'little'):
            pass
        elif (week, a) == (4, W4_STUB):
            p['w4stub'] = v
        elif week == 4 and a in [s + 4 for s, _ in W4_PHASE] and len(v) == 1:
            p.setdefault('w4phase', {})[a - 4] = v[0]
        else:
            raise SystemExit(f'stronger bosses: week {week}: unknown change at ${a:06X} ({v.hex()})')
    return p


def install(out, weeks, alloc, read_opts, root):
    """weeks: the Week objects in the image. alloc(size) -> (file offset, CPU address).
    Returns report lines, or None if the patches are not there."""
    import os
    paths = {W.week: f'{root}/patches/strong_bosses/w{W.week}_str_boss.ips' for W in weeks}
    if not all(os.path.exists(p) for p in paths.values()):
        return None
    P = {W.week: read(paths[W.week], W.week, W.rom) for W in weeks}
    byweek = {W.week: W for W in weeks}
    report = []

    def put(make):
        n = len(make(0x808000))
        f, c = alloc(n)
        out[f:f + n] = make(c)
        return c

    def gate(a, week, off):            # 8-bit A: falls through only for the option and week
        a.long(0x22, read_opts); a(0x29, OP.BOSSES, (BEQ, off))
        a.long(0xAF, WEEK); a(0xC9, week, (BNE, off))

    def places(pc, orig, who=None):
        """Image offsets where weeks run the bytes at LoROM SNES address pc -> [weeks]. Every
        week that has them must run them from a place that still holds them."""
        orig = bytes.fromhex(orig) if isinstance(orig, str) else orig
        at = {}
        for W in weeks:
            q = D.lorom_pc(pc)
            if bytes(W.rom[q:q + len(orig)]) != orig:
                if W.week == who:
                    raise SystemExit(f'stronger bosses: week {W.week} ${pc:06X} is not {orig.hex()}')
                continue
            o = W.image_offset(q)
            if o is None or bytes(out[o:o + len(orig)]) != orig and not (pc == W4_DAMAGE[0] and out[o] == 0xBF):
                raise SystemExit(f'stronger bosses: week {W.week} ${pc:06X} not found in the image')
            at.setdefault(o, []).append(W.week)
        return at

    def jsl_at(o, n, stub):
        out[o:o + n] = b'\x22' + stub.to_bytes(3, 'little') + b'\xea' * (n - 4)

    # sprite HP: one stronger table per week whose patch changes it
    tabs = {}
    for w, p in sorted(P.items()):
        if p['hp']:
            t = bytearray(byweek[w].rom[D.lorom_pc(HP):D.lorom_pc(HP) + HP_LEN])
            for k, b in p['hp'].items():
                t[k] = b
            tabs[w] = put(lambda org, t=t: bytes(t))
            report.append(f'week {w}: HP of sprite types ' + ' '.join(f'${k:02X} {byweek[w].rom[D.lorom_pc(HP) + k]}->{b}' for k, b in sorted(p['hp'].items())))

    def hp_stub(org):                  # 8-bit M/X, Y = type, X = slot, DB = the table's bank
        a = Asm(org)
        a.long(0x22, read_opts); a(0x29, OP.BOSSES, (BEQ, 'off'))
        a.long(0xAF, WEEK)
        for w, t in tabs.items():
            a(0xC9, w, (BNE, f'n{w}'), 0xDA, 0xBB); a.long(0xBF, t); a(0xFA, (BRA, 'st'))
            a(f'n{w}:')
        a('off:', 0xB9, HP & 0xFF, HP >> 8 & 0xFF)            # LDA $B0D1,Y
        a('st:', 0x9D, 0x50, 0x0E, 0x6B)                       # STA $0E50,X : RTL
        return a.done()
    if tabs:
        s = put(hp_stub)
        at = places(*HP_READ)
        for o in at:
            jsl_at(o, 6, s)
        report.append('HP setup ($8D:B787) in ' + ' '.join(f'${cpu(o):06X} (weeks {",".join(map(str, at[o]))})' for o in at))

    if 'w1' in P.get(1, {}):
        v = P[1]['w1']

        def w1_stub(org):
            a = Asm(org)
            gate(a, 1, 'off')
            a(0xA9, v, (BRA, 'st'))
            a('off:', 0xA9, 0x30)
            a('st:', 0x99, 0x50, 0x0E, 0x6B)                   # STA $0E50,Y : RTL
            return a.done()
        s = put(w1_stub)
        at = places(*W1_SITE, who=1)
        for o in at:
            jsl_at(o, 5, s)
        report.append(f'week 1: $85:9E10 #$30->#${v:02X} in ' + ' '.join(f'${cpu(o):06X} (weeks {",".join(map(str, at[o]))})' for o in at))

    if 'w2' in P.get(2, {}):
        W = byweek[2]
        q = D.lorom_pc(W2_MUSIC)
        orig = bytes(W.rom[q:q + 5 + len(P[2]['w2']) - 1])
        strong = orig[:5] + P[2]['w2']
        at = places(W2_MUSIC, orig, who=2)
        for o in at:
            back = cpu(o) + 4

            def w2_stub(org, back=back):
                a = Asm(org)
                gate(a, 2, 'off')
                a(strong)                                       # the patched routine (relative branches, RTL)
                a('off:', 0xBD, 0x50, 0x0E, 0x4A); a.long(0x5C, back)   # LDA $0E50,X : LSR : JML
                return a.done()
            s = put(w2_stub)
            out[o:o + 4] = b'\x5c' + s.to_bytes(3, 'little')
        report.append('week 2: boss music check ($A0:8800) in ' + ' '.join(f'${cpu(o):06X}' for o in at))

    if 'w4stub' in P.get(4, {}):
        body = P[4]['w4stub']
        at = places(*W4_DAMAGE, who=4)
        for o in at:
            ins = bytes(out[o:o + 4])                         # LDA long,X as this place has it
            b = body.replace(bytes.fromhex(W4_DAMAGE[1]), ins)

            def w4_stub(org, ins=ins, b=b):
                a = Asm(org)
                gate(a, 4, 'off')
                a(b)                                            # the patch's stub (ends in RTL)
                a('off:', ins, 0x6B)
                return a.done()
            jsl_at(o, 4, put(w4_stub))
        report.append('week 4: damage class ($86:DF61) in ' + ' '.join(f'${cpu(o):06X}' for o in at))
    for pc, orig in W4_PHASE if 'w4phase' in P.get(4, {}) else []:
        v = P[4]['w4phase'][pc]

        def ph_stub(org):
            a = Asm(org)
            gate(a, 4, 'off')
            a(0xBD, 0xC0, 0x0E, 0xC9, v, 0x6B)                 # LDA $0EC0,X : CMP #v : RTL
            a('off:', 0xBD, 0xC0, 0x0E, 0xC9, 0x02, 0x6B)
            return a.done()
        s = put(ph_stub)
        at = places(pc, orig, who=4)
        for o in at:
            jsl_at(o, 5, s)
        report.append(f'week 4: ${pc:06X} CMP #$02->#${v:02X} in ' + ' '.join(f'${cpu(o):06X}' for o in at))
    return report
