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
