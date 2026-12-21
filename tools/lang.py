"""Translations, switchable at will (docs/merge-plan.md 5af).

The patches stay in their zips in patches/ (read in memory, never extracted):
  es  ast_trans_esp.zip       Spanish
  fr  ast_trans_fr.zip        French ("Version originale"; its MQ set differs only outside
                              the dialogue)
  de  ger_translation_v2.zip  German v2 (not old_v1)
  ja  ast_restore_japa.zip    the Japanese kanji restore (title screens: a later build option)
All are IPS files for headered copies of our official ROMs (offsets $200 too high).

Run as a script for the inventory: every byte each patch changes, grouped into runs and
classed by what it is, with sizes deduplicated across the weeks.
"""
import glob
import io
import os
import sys
import zipfile
from collections import defaultdict

import dis65816 as D
import gfxsheets as G

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANGS = {
    'es': ('ast_trans_esp.zip', 'BS Zelda AST S{w}.ips'),
    'fr': ('ast_trans_fr.zip', 'Version originale/Semaine_{w}.ips'),
    'de': ('ger_translation_v2.zip', 'Zelda AST_German_Intro_Subline_Woche{w}.ips'),
    'ja': ('ast_restore_japa.zip', 'ast_restore_japa/japa_w{w}.ips'),
}
NAMES = {'es': 'Spanish', 'fr': 'French', 'de': 'German', 'ja': 'Japanese'}
HEADER = 0x200


def ips(data):
    """IPS bytes for a headered ROM -> {ROM offset: byte}."""
    assert data[:5] == b'PATCH'
    i, out = 5, {}
    while data[i:i + 3] != b'EOF':
        o = int.from_bytes(data[i:i + 3], 'big') - HEADER
        n = int.from_bytes(data[i + 3:i + 5], 'big'); i += 5
        if n == 0:
            b = bytes([data[i + 2]]) * int.from_bytes(data[i:i + 2], 'big'); i += 3
        else:
            b = data[i:i + n]; i += n
        for k, x in enumerate(b):
            out[o + k] = x
    return out


def load(root=ROOT_DIR):
    """{lang: {week: {offset: byte}}} for the languages whose zip is in patches/."""
    out = {}
    for lang, (z, member) in LANGS.items():
        path = f'{root}/patches/{z}'
        if not os.path.exists(path):
            continue
        with zipfile.ZipFile(path) as f:
            out[lang] = {w: ips(f.read(member.format(w=w))) for w in (1, 2, 3, 4)}
    return out


def snes(pc):
    return D.lorom_snes(pc)


class Week:
    """A week's original ROM, its logs, and the sheets' byte ranges."""

    def __init__(self, w, root=ROOT_DIR):
        self.week = w
        self.rom, self.cdl = D.load(f'{root}/bszelda_ast{w}.smc', sorted(glob.glob(f'{root}/cdl/week{w}*.cdl')))
        self.sheet = {}
        for i, a, p, n in G.sheets(self.rom):
            if p is not None:
                for o in range(p, p + max(n, 0x600 if i in G.RAW else n)):
                    self.sheet.setdefault(o, i)

    def kind(self, pc):
        """What the byte at pc is, as far as the inventory needs to tell."""
        a = snes(pc)
        b = a >> 16
        if pc >= 0x200000:
            return 'slides'
        if 0x80FFB0 <= a <= 0x80FFDF:
            return 'header'
        if b in range(0xAA, 0xB0) and not self.cdl[pc] & 1:
            return 'rooms' if b != 0xAF else 'data $AF'
        if pc in self.sheet:
            return 'sheet'
        if self.cdl[pc] & 1:
            return 'code'
        if b in (0xBC, 0xBD):
            return 'text'
        if b == 0xA3:
            return 'font'
        if b == 0xB8:
            return 'subtitles'
        if b in range(0xB2, 0xB8):
            return 'end screen'
        return 'data' if self.cdl[pc] else 'unlogged'


def changes(P, W):
    """{pc: byte} of the patch bytes that differ from the week's ROM."""
    return {o: v for o, v in P.items() if 0 <= o < len(W.rom) and W.rom[o] != v}


def runs(ch, gap=8):
    """[(start pc, end pc)] of changed offsets closer than gap."""
    out = []
    for o in sorted(ch):
        if out and o - out[-1][1] <= gap:
            out[-1][1] = o
        else:
            out.append([o, o])
    return [tuple(r) for r in out]


def reverts(new, W, s):
    """Filler (all $00 or all $FF) written over bytes the original uses: the patch's base
    lacked something our ROMs have (it was made on an older official release)."""
    return len(new) >= 4 and len(set(new)) == 1 and new[0] in (0, 0xFF) and any(W.cdl[s + i] for i in range(len(new)))


def common_runs(langs, weeks):
    """(week, start, new bytes) written alike by two or more languages: base differences."""
    count = defaultdict(set)
    for lang, P in langs.items():
        for W in weeks:
            ch = changes(P[W.week], W)
            for s, e in runs(ch):
                count[(W.week, s, bytes(P[W.week][o] if o in ch else W.rom[o] for o in range(s, e + 1)))].add(lang)
    return {k for k, v in count.items() if len(v) > 1}


def inventory(langs, weeks):
    lines = []
    common = common_runs(langs, weeks)
    for lang, P in langs.items():
        size = defaultdict(int)          # kind -> bytes, deduplicated by (address, new bytes)
        seen = set()
        code = defaultdict(list)          # (address, new bytes) -> weeks
        for W in weeks:
            ch = changes(P[W.week], W)
            by = defaultdict(set)
            for o in ch:
                by[W.kind(o)].add(o)
            for k, s, e in sorted((k, s, e) for k, os_ in by.items() for s, e in runs(os_)):
                new = bytes(P[W.week].get(o, W.rom[o]) for o in range(s, e + 1))
                if k in ('code', 'data', 'unlogged') and reverts(new, W, s):
                    k = 'revert'
                elif k == 'code' and any(c[0] == W.week and c[1] <= s and s + len(new) <= c[1] + len(c[2]) for c in common):
                    k = 'common'
                key = (s, new)
                if k == 'code':
                    code[key].append(W.week)
                if key in seen:
                    continue
                seen.add(key)
                size[k] += sum(1 for o in range(s, e + 1) if o in ch)
        lines.append(f'== {NAMES[lang]} ({lang}): ' + ', '.join(f'{k} {v // 1024 if v >= 4096 else v}{" KB" if v >= 4096 else ""}' for k, v in sorted(size.items())))
        for (s, new), ws in sorted(code.items()):
            lines.append(f'   code ${snes(s):06X} +{len(new):<4} weeks {",".join(map(str, ws))}')
    return lines


if __name__ == '__main__':
    langs = load()
    weeks = [Week(w) for w in (1, 2, 3, 4)]
    print('\n'.join(inventory(langs, weeks)))
