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
