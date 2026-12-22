"""Item Fix, per file (option bit ITEMFIX, tools/options.py; docs/merge-plan.md 5ae).

Con and Duke Serkol's Item Fix (patches/itemfix/, the _compl patches): keep the shovel, the
magic cape and the mighty boomerang in week 4, the Book of Mudora in weeks 3 and 4 (it gates D8
and the Master Sword stone), and the items on the objective screen. Week 3 uses
w3_itemfix_compl; week 4 official_w4_ or mq_w4_itemfix_compl, by the file's Master Quest bit.

What the patches write, by place:
- rooms: banks $AA-$AF (week 4 only; tools/rooms.py),
- text: bank $BC, whole messages (weeks 3 and 4),
- everything else: code and data sites in the engine's banks (the site table here).

inventory() lists the last group, each run of written bytes with where it lands in the image and
whether the image still holds the original week's bytes there.
"""
import os

import dis65816 as D
from rooms import ips_bytes

PATCHES = {3: {'official': 'w3_itemfix_compl', 'mq': 'w3_itemfix_compl'},
           4: {'official': 'official_w4_itemfix_compl', 'mq': 'mq_w4_itemfix_compl'}}
ROOM_BANKS = range(0x2A, 0x30)          # LoROM banks $AA-$AF
TEXT_BANK = 0x3C                        # $BC
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def kind(pc):
    b = pc >> 15
    return 'rooms' if b in ROOM_BANKS else 'text' if b == TEXT_BANK else 'code'


def runs(patch):
    """{offset: byte} -> [(start, bytes)] of consecutive offsets."""
    ks = sorted(patch)
    out, s, prev = [], ks[0], ks[0]
    for k in ks[1:] + [None]:
        if k is None or k != prev + 1:
            out.append((s, bytes(patch[i] for i in range(s, prev + 1))))
            if k is not None:
                s = k
        if k is not None:
            prev = k
    return out


def snes(pc):
    return 0x800000 | (pc >> 15) << 16 | 0x8000 | pc & 0x7FFF


def load(root):
    """{week: {'official'|'mq': {offset: byte}}}, or None if the patches are not there."""
    paths = {w: {v: f'{root}/patches/itemfix/{n}.ips' for v, n in d.items()} for w, d in PATCHES.items()}
    if not all(os.path.exists(p) for d in paths.values() for p in d.values()):
        return None
    return {w: {v: ips_bytes(p) for v, p in d.items()} for w, d in paths.items()}


def inventory(out, weeks, P):
    """Report lines: each code/data run of each week's patch, its image place, and whether the
    image there still has the week's own bytes ('ok') or something else ('CHANGED')."""
    lines = []
    for W in weeks:
        if W.week not in P:
            continue
        seen = set()
        for variant, patch in P[W.week].items():
            for s, new in runs({o: v for o, v in patch.items() if kind(o) == 'code'}):
                if (s, new) in seen:
                    continue
                seen.add((s, new))
                o = W.image_offset(s)
                orig = bytes(W.rom[s:s + len(new)])
                if o is None:
                    state = 'not in image'
                else:
                    state = 'ok' if bytes(out[o:o + len(new)]) == orig else 'CHANGED'
                n = s >> 15
                users = [V.week for V in weeks if V.week != W.week and V.image_offset(s) == o]
                shared = f' (also weeks {users})' if users else ''
                lines.append(f'week {W.week} {variant:8} ${snes(s):06X} +{len(new):<3} image {o if o is None else hex(o)}{shared}: {state}')
    return lines


# Dialogue: $8E:992A (weeks 3-4 share week 4's $8E) points [$04] at message $1CF0 through the
# boot-time index $7F:71C0 and the week's text bank; then $8E:993C: LDA #$7F7F : STA $7F1200.
TEXT_HOOK = 0x8E993C
TEXT_HOOK_BYTES = bytes.fromhex('a97f7f8f00127f')
MESSAGE_ID = 0x1CF0
WEEK = 0x7FFFF9


def changed_messages(W, P):
    """{message number: the Item Fix version's bytes (with its end code)} for week W."""
    import text as TX
    base = D.lorom_pc(0xBC8000)
    fe = bytes(W.rom[D.lorom_pc(0x9CC016):D.lorom_pc(0x9CC016) + 0x101])
    raw = open(f'{ROOT_DIR}/bszelda_ast{W.week}.smc', 'rb').read()[0x200:]
    msgs = None
    for variant, patch in P[W.week].items():
        new = bytearray(raw)
        for o, v in patch.items():
            new[o] = v
        a = TX.messages(raw[base:base + 0x8000], fe)
        b = TX.messages(bytes(new[base:base + 0x8000]), fe)
        assert a and b and len(a) == len(b), f'item fix: week {W.week} {variant}: text'
        got = {i: bytes(new[base + b[i]:base + b[i + 1]]) for i in range(len(a) - 1)
               if raw[base + a[i]:base + a[i + 1]] != new[base + b[i]:base + b[i + 1]]}
        assert msgs is None or msgs == got, f'item fix: week {W.week}: the official and MQ texts differ'
        msgs = got
    return msgs


def install_text(out, weeks, P, alloc, read_opts):
    """Hook $8E:993C: on an Item Fix file, the week's changed messages come from copies of the
    patched versions. Returns report lines."""
    from weekswitch import Asm, BNE, BEQ, JMP
    import options as OP
    lists = {}
    for W in weeks:
        if W.week not in P:
            continue
        ptrs = []
        for i, body in sorted(changed_messages(W, P).items()):
            f, c = alloc(len(body))
            out[f:f + len(body)] = body
            ptrs.append((i, c))
        lists[W.week] = ptrs
    W4 = next(W for W in weeks if W.week == 4)
    o = W4.image_offset(D.lorom_pc(TEXT_HOOK))
    for W in weeks:
        if W.week in lists:
            assert W.image_offset(D.lorom_pc(TEXT_HOOK)) == o, f'item fix: week {W.week} draws text elsewhere'
    if bytes(out[o:o + 7]) != TEXT_HOOK_BYTES:
        raise SystemExit('item fix: $8E:993C is not what the text hook expects')

    def stub(org):                       # 16-bit M/X
        a = Asm(org)
        a(0xA9, 0x7F, 0x7F); a.long(0x8F, 0x7F1200)               # the original two instructions
        a(0x08, 0xE2, 0x20)                                       # PHP : SEP #$20
        a.long(0x22, read_opts); a(0x29, OP.ITEMFIX, (BNE, 'on'), (JMP, 'out'), 'on:')
        for w, ptrs in lists.items():
            a.long(0xAF, WEEK); a(0xC9, w, (BEQ, f'is{w}'), (JMP, f'w{w}'), f'is{w}:', 0xC2, 0x20)
            a(0xAD, MESSAGE_ID & 0xFF, MESSAGE_ID >> 8)
            for i, c in ptrs:
                a(0xC9, i & 0xFF, i >> 8, (BNE, f'n{w}_{i}'))
                a(0xA9, c & 0xFF, c >> 8 & 0xFF, 0x85, 0x04, 0xA9, c >> 16, 0x00, 0x85, 0x06, (JMP, 'out'))
                a(f'n{w}_{i}:')
            a((JMP, 'out'), f'w{w}:')
        a('out:', 0x28, 0x6B)                                     # PLP : RTL
        return a.done()
    n = len(stub(0x808000))
    f, s = alloc(n)
    out[f:f + n] = stub(s)
    out[o:o + 7] = b'\x22' + s.to_bytes(3, 'little') + b'\xea\xea\xea'
    return [f'text: week {w}: messages ' + ', '.join(str(i) for i, _ in p) for w, p in lists.items()] + \
           [f'text: hook at $8E:993C -> ${s:06X}']


def install_rooms(out, W4, P, mq4, store, cpu, alloc, read_opts):
    """Week 4's Item Fix rooms (official and MQ), in a free window. mq4: week 4's MQ ROM
    (rooms.mq_rom). Returns report lines."""
    import rooms as RM
    import options as OP
    off = RM.room_patch(W4.rom, P[4]['official'])
    mq = RM.room_patch(mq4, P[4]['mq'])
    for name, base, new in (('official', W4.rom, off), ('MQ', mq4, mq)):
        stray = RM.unused_writes(base, new)
        if stray:
            raise SystemExit(f'item fix: week 4 {name}: {len(stray)} room-bank bytes outside the rooms and the dictionary')
    spare = [w for w in range(0x3F, 0, -1) if out[0x400000 + w * 0x10000 + 0x8000:0x400000 + w * 0x10000 + 0x10000] == b'\xdb' * 0x8000]
    if not spare:
        raise SystemExit('item fix: no free window for the rooms dictionary')
    both = OP.ITEMFIX | OP.MQ
    roms = [(mq, (both, both)), (off, (both, OP.ITEMFIX))]
    stub, rep, info = RM.install_variants(out, W4, roms, spare[0], store, cpu, alloc, read_opts, both)
    bad = RM.check_variants(out, info, [r for r, _ in roms])
    if bad:
        raise SystemExit(f'item fix: {bad} week 4 room layers decode differently')
    return [f"rooms: week 4 (official and MQ): dictionary in window ${rep['window']:02X} (week 4's + "
            f"{rep['blocks']} blocks), {rep['own']} own layers ({rep['own_kb']} KB), setup ${stub:06X}"]


# ---- code and data sites -------------------------------------------------------------------
# The patch's new routines in week 4's banks (CPU address, length). They run only when a gated
# site calls them, so most stay where the patch put them (the image there is still the original
# filler, never read). Moved: $8A:F000 (entries $F000 and $F030; the original reads
# $8A:F000-$F01D as data), and the MQ version of $89:F010 (the official one stays).
NATIVE = [(0x87F7A0, 36), (0x89F010, 68), (0x8AF050, 7), (0x8AF070, 61), (0x8AF200, 117),
          (0x8AF400, 26), (0x8AF420, 9), (0x8AF430, 29)]
MOVED_8AF000 = (0x8AF000, 73)
FREE_8A = 0x8AF600                      # gates and week 3's routine (they end in RTS: bank $8A)
CHEST_READ = 0x81DF9F                   # LDA $9F91A3,X (week 4): a chest's contents, X = entry * 3
CHEST_BACK = 0x81DFA3


def pbytes(patch, a, n):
    p = D.lorom_pc(a)
    return bytes(patch[o] for o in range(p, p + n))


def cpu_of(o):
    return ((0x80 | o >> 16) if o < 0x400000 else ((o - 0x400000) >> 16)) << 16 | (o & 0xFFFF)


class Sites:
    def __init__(self, out, weeks, P, alloc, read_opts):
        import glob
        self.out, self.P, self.alloc, self.read = out, P, alloc, read_opts
        self.W = {W.week: W for W in weeks}
        self.report = []
        self.cdl = {}
        for w in (3, 4):
            self.cdl[w] = D.load(f'{ROOT_DIR}/bszelda_ast{w}.smc', sorted(glob.glob(f'{ROOT_DIR}/cdl/week{w}*.cdl')))[1]
        self.free8a = FREE_8A

    def place(self, w, a, data, what):
        """data at CPU address a of week w's copy: the image must still hold the week's bytes
        there, never read in the logs (weeks 3 and 4: they share some banks)."""
        W = self.W[w]
        p = D.lorom_pc(a)
        o = W.image_offset(p)
        if o is None or bytes(self.out[o:o + len(data)]) != bytes(W.rom[p:p + len(data)]):
            raise SystemExit(f'item fix: {what}: ${a:06X} is not free in the image')
        if any(self.cdl[v][p + i] for v in (3, 4) for i in range(len(data))):
            raise SystemExit(f'item fix: {what}: ${a:06X} is read in the original')
        self.out[o:o + len(data)] = data

    def put(self, make):
        n = len(make(0x808000))
        f, c = self.alloc(n)
        code = make(c)
        assert len(code) == n
        self.out[f:f + n] = code
        return c

    def put8a(self, make, what):
        """Code that must run in bank $8A, in week 4's $8A (shared with week 3)."""
        n = len(make(self.free8a))
        self.place(4, self.free8a, make(self.free8a), what)
        c, self.free8a = self.free8a, self.free8a + n
        return c

    def site(self, w, a, old, new, what):
        """Replace old by new at CPU address a of week w's copy (old checked in the image)."""
        W = self.W[w]
        o = W.image_offset(D.lorom_pc(a))
        got = bytes(self.out[o:o + len(old)])
        if got != old:
            raise SystemExit(f'item fix: {what}: ${a:06X} holds {got.hex()}, not {old.hex()}')
        assert len(new) == len(old)
        self.out[o:o + len(new)] = new
        return o

    def check(self, a):
        """Asm helper: JSL read : AND #ITEMFIX (8-bit A); Z set when off."""
        import options as OP
        a.long(0x22, self.read); a(0x29, OP.ITEMFIX)

    def routines(self):
        off = self.P[4]['official']
        for a, n in NATIVE:
            self.place(4, a, pbytes(off, a, n), f'routine ${a:06X}')
        a, n = MOVED_8AF000
        self.r8af000 = self.put(lambda org: pbytes(off, a, n))
        mq = pbytes(self.P[4]['mq'], 0x89F010, 68)
        self.r89f010_mq = self.put(lambda org: mq)
        self.report.append(f'routines: {len(NATIVE)} in place, $8AF000 -> ${self.r8af000:06X}, '
                           f'$89F010 (MQ) -> ${self.r89f010_mq:06X}')

    def cc71(self):
        """$8A:CC71 STA $7EC9C2,X : RTS (16-bit A, weeks 3 and 4): the patches JMP to their
        routine ($F200 week 4, $F000 week 3; week 3's moves here)."""
        from weekswitch import Asm, BEQ
        w3 = pbytes(self.P[3]['official'], 0x8AF000, 33)
        assert w3[:4] == bytes.fromhex('9fc2c97e') and w3[-1] == 0x60
        r3 = self.put8a(lambda org: w3, 'week 3 routine')

        def gate(org):
            a = Asm(org)
            a(0x48, 0x08, 0xE2, 0x20)                                     # PHA : PHP : SEP #$20
            self.check(a); a((BEQ, 'off'))
            a.long(0xAF, WEEK); a(0xC9, 4, (BEQ, 'w4'), 0xC9, 3, (BEQ, 'w3'))
            a('off:', 0x28, 0x68); a.long(0x9F, 0x7EC9C2); a(0x60)       # PLP : PLA : STA : RTS
            a('w4:', 0x28, 0x68, 0x4C, 0x00, 0xF2)                       # JMP $F200
            a('w3:', 0x28, 0x68, 0x4C, r3 & 0xFF, r3 >> 8 & 0xFF)
            return a.done()
        g = self.put8a(gate, '$8A:CC71 gate')
        self.site(4, 0x8ACC71, bytes.fromhex('9fc2c97e'), bytes([0x4C, g & 0xFF, g >> 8 & 0xFF, 0xEA]), '$8A:CC71')
        self.report.append(f'$8A:CC71 (weeks 3, 4) -> ${g:06X}; week 3 routine at ${r3:06X}')

    def item_address(self):
        """$89:8507 + 2 * item: the item's WRAM address. Both patches move item $1D's from
        $7EF349 to $7EF357 ($89:8541). Readers: $87:B597 (weeks 3-4 share week 4's $87, which
        reads week 4's table) and $89:8643 in each week's own $89."""
        from weekswitch import Asm, BEQ, BNE
        for w in (3, 4):
            p = D.lorom_pc(0x898541)
            assert self.W[w].rom[p] == 0x49 and self.P[w]['official'][p] == 0x57
        def stub(op_bytes):                                       # 8-bit A and X
            def make(org):
                a = Asm(org)
                a(op_bytes, 0x85, 0x00, 0x08)                     # the original load : STA $00 : PHP
                self.check(a); a((BEQ, 'out'), 0xE0, 0x3A, (BNE, 'out'), 0xA9, 0x57, 0x85, 0x00)
                a('out:', 0x28, 0x6B)
                return a.done()
            return make
        s = self.put(stub(bytes.fromhex('bf078589')))             # LDA $898507,X
        self.site(4, 0x87B597, bytes.fromhex('bf0785898500'), b'\x22' + s.to_bytes(3, 'little') + b'\xea\xea', '$87:B597')
        s2 = self.put(stub(bytes.fromhex('bd0785')))              # LDA $8507,X (the caller's data bank)
        for w in (4, 3):
            self.site(w, 0x898643, bytes.fromhex('bd07858500'), b'\x22' + s2.to_bytes(3, 'little') + b'\xea', f'week {w} $89:8643')
        self.report.append(f'item $1D address: $87:B597 -> ${s:06X}, $89:8643 (weeks 4, 3) -> ${s2:06X}')

    def chests(self):
        """Chest contents, read at $81:DF9F (shared by all weeks: already a per-week hook)."""
        from weekswitch import Asm, BEQ, BNE, JMP
        o = self.W[4].image_offset(D.lorom_pc(CHEST_READ))
        assert self.out[o] == 0x5C, '$81:DF9F is not a hook'
        old = int.from_bytes(self.out[o + 1:o + 4], 'little')
        per = {}
        for w in (4, 3):
            W = self.W[w]
            p = D.lorom_pc(CHEST_READ)
            ins = bytes(W.rom[p:p + 4])
            assert ins[0] == 0xBF, f'week {w}: $81:DF9F'
            base = int.from_bytes(ins[1:4], 'little')               # the contents byte of entry 0
            new = {}
            for variant, patch in self.P[w].items():
                b0 = D.lorom_pc(base)
                for q, v in patch.items():
                    if b0 <= q < b0 + 0x162 and q not in new:
                        assert (q - b0) % 3 == 0, f'week {w}: chest table byte ${q:X}'
                        new[q - b0] = v
                    elif b0 <= q < b0 + 0x162:
                        assert new[q - b0] == v
            per[w] = (W.address(base) or base, new)

        def gate(org):                                              # 16-bit A and X
            a = Asm(org)
            a(0x08, 0xE2, 0x20); self.check(a); a((BEQ, 'old'))
            for w, (tab, new) in per.items():
                a.long(0xAF, WEEK); a(0xC9, w, (BEQ, f'w{w}'), (JMP, f'nw{w}'), f'w{w}:')
                for x, v in sorted(new.items()):
                    a(0xE0, x & 0xFF, x >> 8, (BNE, f'n{w}_{x}'), 0x28)
                    a.long(0xBF, tab); a(0x29, 0x00, 0xFF, 0x09, v, 0x00); a.long(0x5C, CHEST_BACK)
                    a(f'n{w}_{x}:')
                a(f'nw{w}:')
            a('old:', 0x28); a.long(0x5C, old)
            return a.done()
        g = self.put(gate)
        self.out[o + 1:o + 4] = g.to_bytes(3, 'little')
        self.report.append('chests: ' + '; '.join(f'week {w} ' + ', '.join(f'X={x:02X}->{v:02X}' for x, v in sorted(n.items()))
                                                    for w, (_, n) in per.items()) + f' (gate ${g:06X} before ${old:06X})')


    # -- week 4 code sites ---------------------------------------------------------------------
    def gate(self, a_site, old, m16, on, off, kind='jsl', week4=False, what=None):
        """Week 4's site a_site (bytes old, checked) becomes JSL gate (+NOPs), or JML gate
        (kind 'jml': the gate ends by jumping back itself). The gate keeps A and P for on/off:
        on(a) and off(a) emit the patched and the original code (ending in RTL for 'jsl', JML
        for 'jml'). week4: also require week 4 (a bank shared with other weeks)."""
        from weekswitch import Asm, BEQ, BNE

        def make(org):
            a = Asm(org)
            a(0x08, 0x48, 0xE2, 0x20)                                 # PHP : PHA : SEP #$20
            self.check(a); a((BEQ, 'off'))
            if week4:
                a.long(0xAF, WEEK); a(0xC9, 4, (BNE, 'off'))
            if m16:
                a(0xC2, 0x20)
            a(0x68, 0x28); on(a)                                      # PLA : PLP
            a('off:')
            if m16:
                a(0xC2, 0x20)
            a(0x68, 0x28); off(a)
            return a.done()
        g = self.put(make)
        op = 0x22 if kind == 'jsl' else 0x5C
        self.site(4, a_site, old, bytes([op]) + g.to_bytes(3, 'little') + b'\xea' * (len(old) - 4), what or f'${a_site:06X}')
        self.report.append(f'${a_site:06X} -> ${g:06X}')
        return g

    def week4_code(self):
        from weekswitch import Asm, BEQ, BNE, BPL, BMI
        L = lambda op, addr: (lambda a: a.long(op, addr))
        RTL = lambda a: a(0x6B)

        def seq(*parts):
            def f(a):
                for p in parts:
                    p(a) if callable(p) else a(*p) if isinstance(p, tuple) else a(p)
            return f
        sta349 = bytes.fromhex('8f49f37e')
        # stores the patch removes (STA $7EF349)
        self.gate(0x808B14, sta349, True, RTL, seq(L(0x8F, 0x7EF349), RTL))
        self.gate(0x8CE9B6, sta349, False, RTL, seq(L(0x8F, 0x7EF349), RTL))
        # stores the patch moves into its routines
        self.gate(0x82A8D9, bytes.fromhex('858a8d0a04'), False, L(0x5C, self.r8af000 + 0x30),
                  seq((0x85, 0x8A, 0x8D, 0x0A, 0x04), RTL))
        self.gate(0x82D008, bytes.fromhex('85a08d8e04'), True, L(0x5C, 0x8AF070),
                  seq((0x85, 0xA0, 0x8D, 0x8E, 0x04), RTL))
        self.gate(0x82D99F, bytes.fromhex('af4ec17e'), True, L(0x5C, self.r8af000),
                  seq(L(0xAF, 0x7EC14E), RTL))
        self.gate(0x89A897, bytes.fromhex('8fcef37e'), False, L(0x5C, 0x8AF420),
                  seq(L(0x8F, 0x7EF3CE), RTL))
        # calls the patch sends elsewhere (the original's target as in the image)
        for at, new in ((0x82E0FA, 0x8AF0A0), (0x89830D, 0x89F030)):
            o = self.W[4].image_offset(D.lorom_pc(at))
            old = bytes(self.out[o:o + 4])
            assert old[0] == 0x22, f'${at:06X}'
            m16 = at == 0x82E0FA
            self.gate(at, old, m16, L(0x5C, new), L(0x5C, int.from_bytes(old[1:], 'little')))
        # $9B:B7F7 LDA $7EF37C (16-bit): the patch's routine checks the book first
        self.gate(0x9BB7F7, bytes.fromhex('af7cf37e'), True, L(0x5C, 0x8AF400),
                  seq(L(0xAF, 0x7EF37C), L(0x5C, 0x9BB7FB)), kind='jml')
        # $9E:DEB8 (shared): LDA $7EF3CE -> LDA $7EF357
        self.gate(0x9EDEB8, bytes.fromhex('afcef37e'), False, seq(L(0xAF, 0x7EF357), RTL),
                  seq(L(0xAF, 0x7EF3CE), RTL), week4=True)

        def branch(op_load, cond, taken, fall, patched):
            """A load (+ compare) then a branch the patch changes: patched 'nop' (never
            taken), or a function emitting its own code."""
            def off(a):
                op_load(a); a((cond, 't'), 0x5C, fall & 0xFF, fall >> 8 & 0xFF, fall >> 16)
                a('t:'); a.long(0x5C, taken)
            def on(a):
                if patched == 'nop':
                    op_load(a); a.long(0x5C, fall)
                else:
                    patched(a)
            return on, off
        # $87:B0A4 LDA $1E1A : BNE $B0AF (shared) -> no branch
        on, off = branch(lambda a: a(0xAD, 0x1A, 0x1E), BNE, 0x87B0AF, 0x87B0A9, 'nop')
        self.gate(0x87B0A4, bytes.fromhex('ad1a1ed006'), False, on, off, kind='jml', week4=True)
        # $88:9183 LDA $0394,X : BEQ $91A2 (shared) -> no branch
        on, off = branch(lambda a: a(0xBD, 0x94, 0x03), BEQ, 0x8891A2, 0x889188, 'nop')
        self.gate(0x889183, bytes.fromhex('bd9403f01a'), False, on, off, kind='jml', week4=True)
        # $9F:A284 LDA $7EF349 : CMP #$01 : BEQ $A2C9 -> no branch
        on, off = branch(lambda a: (a.long(0xAF, 0x7EF349), a(0xC9, 0x01)), BEQ, 0x9FA2C9, 0x9FA28C, 'nop')
        self.gate(0x9FA284, bytes.fromhex('af49f37ec901f03d'), False, on, off, kind='jml')
        # $9F:A05D LDA $7EF349 : CMP #$01 : BEQ $A0B0 -> JSL $87F7A0 : BNE $A0B0
        def a05d(a):
            a.long(0x22, 0x87F7A0); a((BNE, 'tt')); a.long(0x5C, 0x9FA065); a('tt:'); a.long(0x5C, 0x9FA0B0)
        _, off = branch(lambda a: (a.long(0xAF, 0x7EF349), a(0xC9, 0x01)), BEQ, 0x9FA0B0, 0x9FA065, None)
        self.gate(0x9FA05D, bytes.fromhex('af49f37ec901f04b'), False, a05d, off, kind='jml')
        # $89:867A REP #$20 : LDA $8AEAE1,X : JSL $8AEB8C (8-bit A on entry)
        def p867a(a):
            import options as OP
            a(0x08, 0xE2, 0x20); a.long(0x22, self.read); a(0x29, OP.MQ, (BNE, 'mq'), 0x28)
            a.long(0x22, 0x8AF430); a.long(0x22, 0x89F010); a.long(0x5C, 0x898684)
            a('mq:', 0x28); a.long(0x22, self.r89f010_mq); a.long(0x22, 0x8AEB8C); a.long(0x5C, 0x898684)
        self.gate(0x89867A, bytes.fromhex('c220bfe1ea8a228ceb8a'), False, p867a,
                  seq((0xC2, 0x20), L(0xBF, 0x8AEAE1), L(0x22, 0x8AEB8C), L(0x5C, 0x898684)), kind='jml')
        # $A0:9000 CPX #$000E : BNE $9008 (16-bit): the patch first runs its $9040
        def tail(a, nx='nx'):
            a(0xE0, 0x0E, 0x00, (BNE, nx)); a.long(0x5C, 0xA09005); a(nx + ':'); a.long(0x5C, 0xA09008)
        def a9000(a):
            a(0x48, 0xA5, 0xA0, 0xC9, 0x1D, 0x00, (BNE, 'skip'))
            a(0xA9, 0xE2, 0x08); a.long(0x8F, 0x7E35E0); a(0xA9, 0xE1, 0x08); a.long(0x8F, 0x7E35E2)
            a('skip:', 0x68); tail(a, 'nx_on')
        self.gate(0xA09000, bytes.fromhex('e00e00d0'), True, a9000, tail, kind='jml')
        self.room_list()

    def room_list(self):
        """$87:94EB LDX #$0020 : LDA $A0 : CMP $9F96D2,X ... (16-bit): the patch adds an entry
        (LDX #$0022, $9F:96F4 = $1D; that byte also starts the table at $9F:96F4, so it stays
        and an Item Fix copy of the list is used). Weeks 3-4 share $87 and the site is already a
        per-week hook: the gate goes before it."""
        from weekswitch import Asm, BEQ, BNE, BPL
        o = self.W[4].image_offset(D.lorom_pc(0x8794EB))
        assert self.out[o] == 0x5C, '$87:94EB is not a hook'
        old = int.from_bytes(self.out[o + 1:o + 4], 'little')
        off = self.P[4]['official']
        lst = bytearray(self.W[4].rom[D.lorom_pc(0x9F96D2):D.lorom_pc(0x9F96D2) + 0x24])
        for i in range(0x24):
            q = D.lorom_pc(0x9F96D2) + i
            for v in self.P[4].values():
                assert v.get(q, lst[i]) == off.get(q, lst[i])
            lst[i] = off.get(q, lst[i])
        assert lst[0x22] == 0x1D
        t = self.put(lambda org: bytes(lst))

        def make(org):
            a = Asm(org)
            a(0x08, 0xE2, 0x20); self.check(a); a((BEQ, 'old'))
            a.long(0xAF, WEEK); a(0xC9, 4, (BNE, 'old'), 0x28)
            a(0xA2, 0x22, 0x00, 0xA5, 0xA0)                           # LDX #$0022 : LDA $A0
            a('l:'); a.long(0xDF, t); a((BEQ, 'found'), 0xCA, 0xCA, (BPL, 'l')); a.long(0x5C, 0x8794FA)
            a('found:'); a.long(0x5C, 0x879548)
            a('old:', 0x28); a.long(0x5C, old)
            return a.done()
        g = self.put(make)
        self.out[o + 1:o + 4] = g.to_bytes(3, 'little')
        self.report.append(f'room list $87:94EB -> ${g:06X} (before ${old:06X}), list at ${t:06X}')


    # -- week 4 data sites ---------------------------------------------------------------------
    def patched(self, a):
        """Week 4's byte at CPU address a with the patch (official and MQ must agree)."""
        p = D.lorom_pc(a)
        v = {pt.get(p, self.W[4].rom[p]) for pt in self.P[4].values()}
        assert len(v) == 1, f'${a:06X}: the official and MQ patches differ'
        return v.pop()

    def idx_gate(self, site, ins, extra, reg, m16, x16, span):
        """A table read `ins` (LDA abs/long indexed by reg) then `extra` (copied as is): on Item
        Fix files in week 4, the indexes whose value the patch changes (bytes span[0]..span[1])
        load the patched value instead. The flags after are those of the load."""
        from weekswitch import BNE, BRA
        base = int.from_bytes(ins[1:3], 'little') | (ins[3] if len(ins) == 4 else site >> 16) << 16
        orig = lambda a: self.W[4].rom[D.lorom_pc(a)]
        vals = {}
        for i in range(span[0] - base - (1 if m16 else 0), span[1] + 1 - base):
            a = base + i
            new = self.patched(a) | (self.patched(a + 1) << 8 if m16 else 0)
            old = orig(a) | (orig(a + 1) << 8 if m16 else 0)
            if new != old:
                vals[i] = new
        assert vals, f'${site:06X}'
        w = lambda v, wide: bytes([v & 0xFF, v >> 8]) if wide else bytes([v])

        def on(a):
            a(0x08)
            for i, v in sorted(vals.items()):
                a(0xE0 if reg == 'X' else 0xC0, w(i, x16), (BNE, f'n{i}'), 0x28, 0xA9, w(v, m16), (BRA, 'rest'), f'n{i}:')
            a(0x28, ins, 'rest:', extra, 0x6B)

        def off(a):
            a(ins, extra, 0x6B)
        self.gate(site, ins + extra, m16, on, off, week4=True)
        self.report[-1] += ' (' + ', '.join(f'{reg}={i:X}->{v:X}' for i, v in sorted(vals.items())) + ')'

    def lists(self, table, n, step, entry):
        """Week 4's per-room lists in bank $9F (pointer table at `table`, n rooms, `step` bytes
        per pointer; list entries of `entry` bytes up to a $FFFF word). Returns {old pointer:
        Item Fix copy} for the lists the patch changes (each copy in the allocated space)."""
        orig = lambda a: self.W[4].rom[D.lorom_pc(a)]
        word = lambda f, a: f(a) | f(a + 1) << 8

        def walk(f, p):
            e = p
            while word(f, e) != 0xFFFF:
                e += entry
            return e + 2
        changed = set()
        remap = {}
        for k in range(n):
            t = table + step * k
            if step == 3:
                assert orig(t + 2) == 0x9F
            p = word(orig, t) | 0x9F0000
            if p in remap:
                continue
            e0, e1 = walk(orig, p), walk(self.patched, p)
            new = bytes(self.patched(a) for a in range(p, e1))
            if new != bytes(orig(a) for a in range(p, e1)) or e0 != e1:
                remap[p] = self.put(lambda org, new=new: new)
                changed |= {a for a in range(p, max(e0, e1)) if self.patched(a) != orig(a)}
        return remap, changed

    def chain(self, at, make):
        """at holds JML to a per-week stub (a shared bank): put the gate make(org, old) first."""
        o = self.W[4].image_offset(D.lorom_pc(at))
        assert self.out[o] == 0x5C, f'${at:06X} is not a hook'
        old = int.from_bytes(self.out[o + 1:o + 4], 'little')
        g = self.put(lambda org: make(org, old))
        self.out[o + 1:o + 4] = g.to_bytes(3, 'little')
        self.report.append(f'${at:06X} -> ${g:06X} (before ${old:06X})')

    def week4_data(self):
        from weekswitch import Asm, BEQ, BNE, BRA
        # tables read with an index ($88 and $8A are shared: the gates check the week)
        self.idx_gate(0x88940F, bytes.fromhex('bd5093'), bytes.fromhex('29cf'), 'X', False, False, (0x889350, 0x889353))
        self.idx_gate(0x88C43D, bytes.fromhex('b958c1'), bytes.fromhex('c9ffff'), 'Y', True, False, (0x88C170, 0x88C170))
        for at in (0x88C4D3, 0x88C504):
            self.idx_gate(at, bytes.fromhex('bfb78489'), b'', 'X', False, False, (0x8984C3, 0x8984C3))
        for at in (0x8AD37F, 0x8ADA9C):
            self.idx_gate(at, bytes.fromhex('b9ecd1'), bytes.fromhex('29ff00'), 'Y', True, True, (0x8AD23B, 0x8AD23B))
        for at, ins, st in ((0x8AD8E3, 'bd88e1', '992c12'), (0x8AD8E9, 'bd98e1', '996c12'),
                            (0x8AD919, 'bdc8e1', '992c12'), (0x8AD91F, 'bdd8e1', '996c12')):
            self.idx_gate(at, bytes.fromhex(ins), bytes.fromhex(st), 'X', True, True, (0x8AE259, 0x8AE25F))
        done = set()

        def head(a):                                                  # 16-bit A and X
            a(0x08, 0xE2, 0x20); self.check(a); a((BEQ, 'old'))
            a.long(0xAF, WEEK); a(0xC9, 4, (BNE, 'old'), 0x28)
        # the rooms' door lists: $9F:81D1 + 3 * room (read at $81:B76E and $81:B8A0, after
        # $B8-$B9 = bytes 1-2 of the pointer)
        remap, ch = self.lists(0x9F81D1, 144, 3, 2)
        done |= ch
        for at in (0x81B76E, 0x81B8A0):
            def make(org, old, at=at):
                a = Asm(org); head(a)
                a.long(0xBF, 0x9F81D1); a(0x08)
                for p, c in remap.items():
                    a(0xC9, p & 0xFF, p >> 8 & 0xFF, (BNE, f'n{p}'), 0xE2, 0x20, 0xA9, c >> 16, 0x85, 0xB9, 0xC2, 0x20)
                    a(0xA9, c & 0xFF, c >> 8 & 0xFF, (BRA, 'out'), f'n{p}:')
                a('out:', 0x28); a.long(0x5C, at + 4)
                a('old:', 0x28); a.long(0x5C, old)
                return a.done()
            self.chain(at, make)
        self.report[-1] += ' door lists ' + ', '.join(f'${p:06X}->${c:06X}' for p, c in remap.items())
        # the rooms' item lists: $9F:9303 + 2 * room, read at $81:DC4C (then $00-$02 = pointer)
        remap, ch = self.lists(0x9F9303, 144, 2, 3)
        done |= ch

        def make(org, old):
            a = Asm(org); head(a)
            a.long(0xBF, 0x9F9303); a(0x08)
            for p, c in remap.items():
                a(0xC9, p & 0xFF, p >> 8 & 0xFF, (BNE, f'n{p}'), 0x28)
                a(0xA9, c & 0xFF, c >> 8 & 0xFF, 0x85, 0x00, 0xA9, c >> 16, 0x00, 0x85, 0x02); a.long(0x5C, 0x81DC57)
                a(f'n{p}:')
            a(0x28); a.long(0x5C, 0x81DC50)
            a('old:', 0x28); a.long(0x5C, old)
            return a.done()
        self.chain(0x81DC4C, make)
        self.report[-1] += ' item lists ' + ', '.join(f'${p:06X}->${c:06X}' for p, c in remap.items())
        want = {0x9F8388, 0x9F8389, 0x9F838A, 0x9F840F, 0x9F8410, 0x9F943B}
        assert done == want, sorted(hex(a) for a in done ^ want)


def install_sites(out, weeks, P, alloc, read_opts):
    S = Sites(out, weeks, P, alloc, read_opts)
    S.routines()
    S.cc71()
    S.item_address()
    S.chests()
    S.week4_code()
    S.week4_data()
    return S.report
