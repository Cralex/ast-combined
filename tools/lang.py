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

install() (from build_merged, after Item Fix) puts in the languages of SUPPORTED: per-language
copies of the text, the dialogue font, week 1's $A3 item names and the changed graphics sheets,
each chosen at its reader by a gate on the cartridge's language (optionspage.read_stub). It
asserts that every byte a patch changes is handled.
"""
import glob
import io
import os
import sys
import zipfile
from collections import defaultdict

import dis65816 as D
import gfxsheets as G
from weekswitch import Asm, BCC, BCS, BEQ, BNE, BPL, BRA, JMP
from options import TIMELESS as OP_TIMELESS, ITEMFIX as OP_ITEMFIX

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANGS = {
    'es': ('ast_trans_esp.zip', 'BS Zelda AST S{w}.ips'),
    'fr': ('ast_trans_fr.zip', 'Version originale/Semaine_{w}.ips'),
    'de': ('ger_translation_v2.zip', 'Zelda AST_German_Intro_Subline_Woche{w}.ips'),
    'ja': ('ast_restore_japa.zip', 'ast_restore_japa/japa_w{w}.ips'),
}
NAMES = {'es': 'Spanish', 'fr': 'French', 'de': 'German', 'ja': 'Japanese'}
HEADER = 0x200
SUPPORTED = ['es', 'fr', 'de', 'ja']                # languages install() handles so far (the OPTIONS page lists these)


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


# -- install --------------------------------------------------------------------------------
WEEK = 0x7FFFF9
MESSAGE_ID = 0x1CF0
TEXT_BANK = 0xBC8000                # a week's dialogue: $BC:8000-$FE5F (tools/text.py)
FE_TABLE = 0x9CC016
TEXT_HOOK = 0x8E993C                # LDA #$7F7F : STA $7F1200, after [$04] = the message
TEXT_HOOK_BYTES = bytes.fromhex('a97f7f8f00127f')
FONT = (0xBE8000, 0xD00)            # the dialogue font: glyphs (char x 32 bytes; chars $00-$5F), widths
                                    # at $8C00. Higher chars (the space, $FF, at $9FE0) keep $BE's glyphs.
FONT_PTR = 0x8E9E1C                 # CLC : ADC #$8000 : STA $04 : LDA #$00BE : STA $06 (16-bit)
FONT_PTR_BYTES = bytes.fromhex('18690080850' '4a9be008506')
FONT_WIDTH = 0x8E9E2B               # LDA $BE8C00,X (8-bit A, 16-bit X)
FONT_WIDTH_BYTES = bytes.fromhex('bf008cbe')
FONT_WIDTH_TABLE = 0xBE8C00
ITEM_NAMES = 0x8AC4A5               # week 1: LDA $8DE02E,X : STA $00 : LDA #$00A3 : STA $02
ITEM_TABLE, ITEM_COUNT = 0x8DE02E, 33
ITEM_BANK = 0xA38000


# Bytes a patch changes that are deliberately not used (checked where a reason can be).
DROPPED = {
    'fr': [
        (0x80FFDC, 4, 'header checksum'),
        (0x9CC0F1, 4, "message index builder's end check (French text ends at $FE9F; our tables don't use it)"),
        (0xBDFF00, 18, 'the builder continued'),
        (0xBCFF00, 45, "our base's routine at $BC:FF00, moved by the patch to $BD:FFC0 (same bytes)"),
        (0xBDFFC0, 45, 'the moved copy'),
        (0x8E9E54, 3, 'the call to it, moved to $BD:FFC0'),
        (0x97900C, 1, 'BEQ into the NOPs at $9021 or $9025: the same'),
        (0x86F2C0, 0x180, "the overworld map tweaks' routines (MAP_CODE)"),
    ],
}
# German: made on the official release before ours, it writes back the older code wherever our
# base differs (docs/merge-plan.md 5af). Ranges cover every week's variant (week 4's addresses
# where they differ, the union otherwise).
DROPPED['de'] = [
    (0x808049, 4, 'base: JSL $80F9C0'), (0x808181, 3, 'base'), (0x8081C9, 3, 'base: JSR $F760'),
    (0x80899E, 3, 'base: JSR $F6E0'), (0x808B65, 2, 'base'), (0x808B7C, 1, 'base: the BS-X check'),
    (0x80A05A, 1, 'base (a data byte)'), (0x80D4BA, 5, 'base'), (0x80D51D, 4, 'base'),
    (0x80F700, 0x260, "base: our routines at $80:F6E0-F9C0"), (0x80FFD0, 0x10, 'header'),
    (0x81D03D, 4, 'base: JSL $80F720'), (0x82906D, 6, 'base: JSL $83F020'), (0x82F4BB, 4, 'base'),
    (0x83F000, 0x100, "base: our routines at $83:F000"), (0x85899D, 1, 'base: JSL $A08062'),
    (0x85E10B, 4, 'base: JSL $80F740'), (0x86C6E1, 4, 'base: JSL $80F740'), (0x86D9B3, 3, 'base'),
    (0x87AEA7, 5, 'base'), (0x89877C, 4, 'base: JSL $80F6F0'), (0x89E5F3, 88, 'base (weeks 1-2)'),
    (0x8CCFB4, 2, 'base (week 1)'), (0x8CDE00, 17, 'base (week 1)'), (0x8CECD7, 1, 'base'),
    (0x8CE656, 1, 'base'), (0x8DAA63, 5, 'base'),
    (0x8E9937, 3, "the text bank by message number (JSR $F430): our pointer tables hold the bank"),
    (0x8EF430, 13, 'that routine'),
    (0x9C8247, 5, "an English message's TEMPLE made PALACE (English text, not used)"),
    (0x9CC0F1, 9, "the message index builder's end check and its JMP to the $BD part"),
    (0x9CD210, 0x9D, "the builder's $BD part, over our base's routines there"),
    (0x9CCB52, 1, 'base'), (0x9CCBC2, 1, 'base'), (0x9CD1D3, 3, 'base: JML $9CD250'),
    (0xA08044, 0x29, "base: our broadcast hooks"), (0xA08080, 0x3C, 'base (week 1)'), (0xA0810D, 7, 'base'),
    (0xA088B0, 0x180, "base: our routines at $A0:88B0-8A28"), (0xA09000, 0x40, "base: our routine at $A0:9000"),
    (0xA487BC, 3, "base: the file's week at $7FFFB8"), (0xA487CC, 3, 'base'), (0xA48C28, 3, 'base'),
    (0xA48C78, 8, 'base: JSR $8D20'), (0xA4F021, 44, 'a joypad routine for its own menu code (not used)'),
    (0xA6879D, 55, "base: the continue screen's joypad reading"), (0xA68890, 15, 'base'), (0xA68F0E, 25, 'base'),
    (0xB88000, 4, 'base: the subtitle driver'), (0xB880F6, 10, 'base'), (0xB88180, 103, 'base'),
    (0xB88800, 238, "base: our $B8:882B, shifted"),
    (0xB8E000, 0x100, "base: week 1's $E000 card $80 bytes later"),
    (0xBAE000, 0x80, 'base: a $E000 blank card in $BA (weeks 3-4; nothing reads it)'),
    (0xB2810C, 7, 'end-of-week screen code'), (0xB2813B, 3, 'end-of-week screen code'),
    (0xBDFF00, 45, "our base's routine at $BC:FF00, moved by the patch (same bytes)"),
    (0x8E9E56, 1, 'the call to it, moved'),
    (0x8C8161, 3, 'unknown: tilemap cells $0D -> $2D (week 4; $8C:83A1, $8231, $8201 in weeks 3, 1, 2)'),
    (0x8C83A1, 3, 'the same'), (0x8C8231, 3, 'the same'), (0x8C8201, 3, 'the same'),
    (0x9F90F9, 12, 'unknown: two values $23 -> $17 (week 4; $9F:9565, $8FED in weeks 3, 2)'),
    (0x9F9565, 12, 'the same'), (0x9F8FED, 12, 'the same'),
    (0x96B618, 3, 'unknown (weeks 1-2, unlogged)'),
]
DROPPED_KINDS = {'end screen'}      # end-of-week pictures: English (later a build option)
# French's overworld map tweaks, left out: no text, and the map looks the same as in English (the
# patch's own map is identical to the English original's). Closing the map with B alone skips
# $82:E0A5 on the way out (a flag at $7F5006), a blank tile goes to VRAM $47E0 when it opens,
# and something is drawn 4 pixels further while it blinks. Routines in $86. Week 4's addresses.
# (The cancel flute transport patch: always on in every language, tools/flute.py.)
MAP_CODE = [(0x8A8023, 4), (0x8A80D0, 6), (0x8A813A, 2), (0x8A8157, 4), (0x8A8231, 3)]
# Not handled (French; decided 2026-12-21: a build option with the slideshows): the intro ($A8),
# with the screen at $A8:855C whose tiles are $A5:E000 (the patch's small "SEMAINE" letters at
# $A5:FB45 and $FD65) and tilemap $B1:F000 ($B1:F568).
DROPPED['ja'] = [
    (0x80D4BA, 5, 'base: the hooks the other patches also undo'), (0x80D51D, 4, 'base'), (0x82F4BB, 4, 'base'),
    (0x83F000, 0x100, 'base: our routines at $83:F000'), (0x87AEA7, 5, 'base'), (0x8DAA63, 5, 'base'),
    (0x86D9B3, 3, 'base (week 3)'), (0x8CE656, 1, 'base'), (0x8CECD7, 1, 'base'),
    (0x979000, 0x160, "base: our routine at $97:9000 (the patch's renderer doesn't call it)"),
    (0x9CCB51, 3, 'base: our JSR $D210'), (0x9CCC22, 6, 'base: our JML $A68000'),
    (0x9CC0A5, 3, "the builder's bank: our pointer tables (text)"), (0x9CC0F1, 3, "the builder's end check"),
    (0x8E9937, 3, "the renderer's text bank: our pointer tables"),
    (0xA48A84, 6, 'base: our JSL $83F0C0'), (0xB88182, 5, 'base: the subtitle driver'),
    (0xBC8000, 0x8000, 'the English script and our $BC:FF00 routine, zeroed'),
    (0xA38000, 0x1000, "week 1's English item names, zeroed"),
    (0xBE8000, 0x1100, "the English renderer's font, put back as the original (not read in Japanese)"),
    (0x8DE1AA, 8, 'after the item tables (week 1: one byte)'),
    (0x8285C4, 6, 'unknown (weeks 1-3, unlogged)'), (0x919219, 6, 'unknown: sheet bytes'), (0x91939A, 5, 'the same'),
]
DEFERRED = {
    'fr': [(0xA58000, 0x8000), (0xA88000, 0x8000), (0xB18000, 0x8000)],
    'de': [(0xA58000, 0x8000), (0xA88000, 0x8000), (0xB18000, 0x8000)],
}
# German's room banks ($AA-$AF; $AF only in weeks 3-4, where its tiles are in $BA): an older
# indoors version, not translation
DROPPED_ROOMS = {'de': (0xAA, 0xAF)}
# French pause menu, dungeon map and HUD (bank $8A; weeks 3-4 share week 4's copy, weeks 1-2
# week 1's, where the bank is 2 bytes further on from $A0xx).
MENU_SHIFT = {4: 0, 3: 0, 2: 2, 1: 2}
# straight-line tile writes (LDA #tile : STA ...) the patch changes: (start, end) in week 4
MENU_CODE = [(0x8ABFBE, 0x8ABFCA), (0x8AC1AA, 0x8AC1D7), (0x8AC1E6, 0x8AC1F2), (0x8AC291, 0x8AC29D),
             (0x8ACD6C, 0x8ACD80), (0x8AD13B, 0x8AD14F), (0x8AD612, 0x8AD684)]
# Japanese: the item box's tiles, the action words one cell left (LDA #tile, STA operands, ADC)
JA_MENU_CODE = [(0x8AC1A4, 0x8AC1F2), (0x8AD064, 0x8AD09D), (0x8AD0AF, 0x8AD0B2), (0x8AD1B2, 0x8AD1EB),
                (0x8AD361, 0x8AD372), (0x8AD3B8, 0x8AD3FB), (0x8AD40D, 0x8AD410), (0x8AD42F, 0x8AD472)]


def merged_ranges(ranges):
    out = []
    for a, b in sorted(ranges):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out
# The pause menu's item names (32-byte entries from $8A:DE48: two rows of 8 tilemap words) and
# action words (20-byte entries from $8A:E4E0: two rows of 5; the second row shown), week 4's
# addresses. Our Spanish wording, from the Spanish patch's item help texts (week 1's $A3) where
# they name the item; '~' keeps a cell (the glove's level icon after ALZA).
ITEM_TABLE8A, ACTION_TABLE8A = 0x8ADE48, 0x8AE4E0
MENU_ITEMS = {'es': {
    0: ('        ', '  ARCO  '), 2: ('        ', ' BOMBAS '), 3: ('        ', '  RED   '),
    5: ('        ', 'LINTERNA'), 6: ('MARTILLO', '  MAGICO'), 7: ('        ', ' HONGO  '),
    8: ('        ', ' GANCHO '), 10: ('CAPA    ', '  MAGICA'), 11: ('BASTON  ', ' SOMARIA'),
    12: ('VARA DE ', '   FUEGO'), 13: ('VARA DE ', '   HIELO'), 15: ('        ', 'BOTELLA '),
    16: ('POCION  ', ' DE VIDA'), 17: ('POCION  ', '  MAGICA'), 18: ('        ', ' ELIXIR '),
    19: ('        ', '  HADA  '), 20: ('        ', ' ABEJA  '), 21: ('ABEJA   ', '  DORADA'),
    22: ('POCION  ', '  DORADA'), 23: ('POLVO   ', '  MAGICO'), 24: ('        ', '  PALA  '),
    28: ('ARCO Y  ', ' FLECHAS'), 29: ('        ', '   ARCO '), 30: ('FLECHAS ', 'DE PLATA')}}
MENU_ACTIONS = {'es': {0: 'ALZA~', 1: 'ALZA~', 2: 'ALZA~', 3: 'ALZA~', 4: ' LEE ', 5: 'HABLA',
                       7: 'TIRA ', 8: 'CORRE', 9: ' NADA'}}
# Labels drawn as BG3 tiles of the menu sheets (2bpp, $10 bytes a tile; tiles $00-$7F from sheet
# $71 or $DD, $80-$FF from $72 or $DE, $100-$17F from $DC) that a language's patch leaves English:
# our wording, drawn into that language's copies of the sheets. Styles: 'hud' letters (colour 2)
# with a shadow (colour 3) right of and below them, on colour 0, rows 0-5 (TIME, SCORE, VIDA);
# 'box' letters (colour 2) on colour 3, rows 1-5 (EQUIPMENT, OBJE). Spanish: TIEMPO does not fit
# TIME's two tiles.
LABEL_SHEETS = ((0x00, (0x71, 0xDD)), (0x80, (0x72, 0xDE)), (0x100, (0xDC,)))
DO_CRC = 0xe5ca6ebd
LABELS = {'es': [((0x121, 0x122), 'hud3', 0, 1, 'HORA', 0x1ee347fa),                 # TIME
                 ((0x144, 0x145, 0x146, 0x147), 'hud4', 2, 1, 'PUNTOS', 0x00b9850b),  # SCORE
                 ((0x79, 0x7A, 0x7B, 0x7C, 0x8C), 'box', 1, 1, 'EQUIPO', 0x7542e871),  # EQUIPMENT
                 ((0x82, 0x83), 'box4', 1, 1, 'HAZ', DO_CRC)]}                       # DO
# (tiles, font, first column, columns between letters, text, CRC-32 of the English tiles)
LABEL_FONTS = {
    'hud3': {'H': '#.#/#.#/#.#/###/#.#/#.#', 'O': '.#./#.#/#.#/#.#/#.#/.#.',
             'R': '##./#.#/#.#/##./#.#/#.#', 'A': '.#./#.#/#.#/###/#.#/#.#',
             'V': '#.#/#.#/#.#/#.#/#.#/.#.', 'I': '#/#/#/#/#/#', 'D': '##./#.#/#.#/#.#/#.#/##.'},
    'hud4': {'P': '###./#..#/#..#/###./#.../#...', 'U': '#..#/#..#/#..#/#..#/#..#/.##.',
             'N': '#..#/##.#/#.##/#..#/#..#/#..#', 'T': '###/.#./.#./.#./.#./.#.',
             'O': '.##./#..#/#..#/#..#/#..#/.##.', 'S': '.##./#..#/.#../..#./#..#/.##.',
             'C': '.###/#.../#.../#.../#.../.###', 'R': '###./#..#/#..#/###./#..#/#..#',
             'E': '####/#.../#.../###./#.../####'},
    'box': {'E': '###/#../###/#../###', 'Q': '.##../#..#./#.##./#..#./.##.#',
            'U': '#..#/#..#/#..#/#..#/.##.', 'I': '#/#/#/#/#', 'P': '###./#..#/#..#/###./#...',
            'M': '#...#/##.##/#.#.#/#...#/#...#', 'N': '#..#/##.#/####/#.##/#..#',
            'T': '###/.#./.#./.#./.#.', 'O': '.#./#.#/#.#/#.#/.#.'},
    'box4': {'D': '###./#..#/#..#/#..#/###.', 'O': '.##./#..#/#..#/#..#/.##.',     # DO's letters
             'H': '#..#/#..#/####/#..#/#..#', 'A': '.##./#..#/####/#..#/#..#',
             'Z': '####/...#/.##./#.../####'}}
LABEL_KERN = {'Q': -1}                   # the box Q's tail sits in the gap before the next letter
# self-checks: our fonts redraw these labels exactly (SCORE, EQUIPMENT, DO; the Spanish patch's VIDA)
LABEL_CHECKS = [('hud4', 2, 2, 'SCORE', 4, 0x00b9850b), ('box', 1, 1, 'EQUIPMENT', 5, 0x7542e871),
                ('hud3', 2, 1, 'VIDA', 2, 0xdf796846), ('box4', 3, 2, 'DO', 2, DO_CRC)]


def label_tiles(text, font, x0, gap, n):
    """n 2bpp tiles with text drawn in one of LABEL_FONTS."""
    glyphs = LABEL_FONTS[font]
    box = font.startswith('box')
    m = [[False] * (8 * n) for _ in range(8)]
    x = x0
    for ch in text:
        rows = glyphs[ch].split('/')
        for y, r in enumerate(rows):
            for k, c in enumerate(r):
                if c == '#':
                    m[y + box][x + k] = True
        x += len(rows[0]) + gap + LABEL_KERN.get(ch, 0) * box
    assert x - gap <= 8 * n - (not box), f'label {text}: too wide'
    out = bytearray()
    for t in range(n):
        for y in range(8):
            lo = hi = 0
            for k in range(8):
                xx = 8 * t + k
                if m[y][xx]:
                    c = 2
                elif box:
                    c = 3
                else:
                    c = 3 if any(m[y - dy][xx - dx] for dx, dy in ((1, 0), (0, 1), (1, 1)) if y >= dy and xx >= dx) else 0
                lo |= (c & 1) << (7 - k); hi |= (c >> 1) << (7 - k)
            out += bytes([lo, hi])
    return bytes(out)


def label_check():
    import zlib
    for font, x0, gap, text, n, crc in LABEL_CHECKS:
        assert zlib.crc32(label_tiles(text, font, x0, gap, n)) == crc, f'label font: {text}'


def label_sheet(t):
    """(sheets, offset) of BG3 tile t in the menu sheets."""
    base, sheets = next((b, s) for b, s in reversed(LABEL_SHEETS) if t >= b)
    return sheets, (t - base) * 0x10


def label_edit(lang, i, raw, data):
    """raw: sheet i's bytes; data: {sheet: decompressed bytes} of the week. Draws the language's
    LABELS into raw, after checking the English tiles in every sheet that holds them."""
    import zlib
    raw = bytearray(raw)
    for tiles, font, x0, gap, text, crc in LABELS.get(lang, []):
        new = label_tiles(text, font, x0, gap, len(tiles))
        places = [label_sheet(t) for t in tiles]
        if not any(i in ss for ss, _ in places):
            continue
        for j in range(2):                       # $71/$72 and their alternatives $DD/$DE
            old = b''.join(data[ss[min(j, len(ss) - 1)]][o:o + 0x10] for ss, o in places)
            assert zlib.crc32(old) == crc, f'{lang}: label {text}: the English tiles differ'
        for k, (ss, o) in enumerate(places):
            if i in ss:
                raw[o:o + 0x10] = new[k * 0x10:k * 0x10 + 0x10]
    return bytes(raw)


PATCH_MENUS = ('fr', 'de', 'ja')          # languages whose patch changes the pause menu, dungeon map and HUD
BROADCAST_TILES = 0xA080D9          # JML $808971 (each week's $A0): German uploads its tiles before it
HUD_MOVE = 0x8AE633                 # LDY #$C780 : MVN $7E,$8A (the HUD's tilemap from $8A:ED6F)
TILES = 0x8E93A2                    # LDA #$7000 : STA $2116 (16-bit A), before the RAW sheets go up
# The file screens. $A4 (one copy): the menu's tilemap, copied to $7F0000 by the loop at $A4:8500
# (REP #$30 : LDX #$0800 : LDA $A4A000,X : STA $7F0000,X : DEX : DEX : CPX #0 : BNE, 20 bytes); the
# continue screen's two in $A6 (RESULTS 1 at $A6:8500, RESULTS 2 at $A6:87BE), alike.
TILEMAP_COPIES = [(0xA48500, 0xA4A000), (0xA68500, 0xA6A000), (0xA687BE, 0xA6C000)]
FOOTER_ROWS = (23, 24)              # "YOUR PROGRESS IS AUTOSAVED" in the $A4 tilemap
# The file menu's words, drawn in code (8 x LDA #tile : STA $7F:cell): START at $A4:8920, ERASE at
# $A4:8950 (on our row 19, tools/optionspage.py); and the new-game names (tools/mascots.py), in
# optionspage.name_tiles' notation (',' a cedilla under the letter before). The patch's own
# drawing and its tiles (J and Q; our font has both) are not used.
MENU_DRAWS = [0xA48920, 0xA48950]
MENU_WORDS = {'fr': (['JOUER', 'EFFACER'], {0: 'GARC,ON', 1: 'FILLE'}),
              'es': (['JUGAR', 'BORRAR'], {0: 'CHICO', 1: 'CHICA'}),
              'de': (['START', 'LÖSCHE'], {0: 'JUNGE', 1: 'MÄDCHEN'})}
# A patch's own tiles in the tilemaps it changes, by TILEMAP_COPIES' index: tile -> our letter
# (its font's other tiles are the original's). French: its Q (tile $37, its tail $38 below).
# German: its letters over the menu font's $33-$38, and an H in the continue screen's $47.
# Letters our fonts lack (Ä, Ö, Ü; the continue screen's H) go into blank tiles, from the patch.
TILEMAP_TILES = {'fr': {0: {0x37: 'Q', 0x38: ' '}},
                 'de': {0: {0x33: 'Ä', 0x34: 'Ö', 0x35: 'D', 0x36: 'H', 0x37: 'J', 0x38: 'Ü'},
                        1: {0x47: 'H'}, 2: {0x47: 'H'}}}
MENU_FONT, FILE_FONT = 0xA49000, 0xA69000     # the menu's font, the continue screen's
# Text written into the tilemaps (TILEMAP_COPIES' index: [(row, column, text)]) where a language's
# patch leaves them in English or doesn't fit our menu (our wording: docs/merge-plan.md 5af).
TILEMAP_TEXT = {
    'es': {0: [(23, 3, '  - GUARDADO AUTOMATICO - ')],
           1: [(4, 11, 'RESULTADOS')] + [(16 + 2 * i, 4, f'   SEMANA {i + 1}:') for i in range(4)],
           2: [(7, 11, 'RESULTADOS'), (10, 4, ' PUNTUACION:')]},
    # German's footer takes two rows (GESPEICHERT WIRD / AUTOMATISCH); the menu's OPTIONS needs
    # the upper one, so ours fits the one row of 26 cells
    'de': {0: [(22, 3, ' ' * 26), (23, 3, ' AUTOMATISCHE SPEICHERUNG ')]},
}
SUB_SCHEDULE, SUB_ENTRIES = 0xB88500, 0x38 * 4   # the subtitle schedule (tools/timeless.py), a word per quarter minute
SUB_PICS, SUB_BLANK2 = 0xB89000, 0xE000         # pictures ($80 bytes each; $9000 blank) / the other blank
SUB_BLOCK, SUB_BLOCK_SIZE = 0xB88200, 0x150     # tiles uploaded to VRAM $70F0 ($B8:811D)
SUB_DMA_PIC = 0xB880C0           # STA $4302 : LDA #$0080 : STA $4305 : LDA $8500,X (16-bit), the picture's DMA
SUB_DMA_HEAD = bytes.fromhex('8d0243a980008d0543bd0085')
SUB_DMA_BLOCK = 0xB88134         # LDA #$B8 : STA $4304 (8-bit A), the tile block's DMA
GLYPH_FIX = 0x979015                # LDA $7E83A3 : CMP #$45 : BEQ $901E : RTL (after a decompression)


# subtitle cards: tilemap cells (attribute $24) of letters 0-25, punctuation and speaker portraits
SUB_PUNCT = {' ': 0x1F, '.': 0x1A, ',': 0x1B, "'": 0x1C, '!': 0x1E, '?': 0x12A, '-': 0x3F}
SUB_SPEAKERS = {'A': (0x23, 0x24, 0x25, 0x2F), 'F': (0x26, 0x27, 0x28), 'Z': (0x20, 0x21, 0x22),
                'S': (0x2D, 0x21, 0x31, 0x2E), 'O': (0x30, 0x31, 0x32, 0x28)}
SUBS_ES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'subs_es.txt')


def sub_decode(pic):
    """A card's text as subs_es.txt writes it: 'row 1 / row 2', speakers as <A> etc. None for a
    card not drawn in the letters (the empty one at $9000)."""
    chars = {v: k for k, v in SUB_PUNCT.items()}
    rows = []
    for y in range(2):
        cells = [int.from_bytes(pic[64 * y + 2 * x:64 * y + 2 * x + 2], 'little') for x in range(32)]
        if any(c & 0xFC00 != 0x2400 for c in cells):
            return None
        t = [c & 0x3FF for c in cells]
        row, x = '', 0
        while x < 32:
            sp = next((k for k, v in SUB_SPEAKERS.items() if tuple(t[x:x + len(v)]) == v), None)
            if sp:
                row, x = row + f'<{sp}>', x + len(SUB_SPEAKERS[sp])
                continue
            row += chr(65 + t[x]) if t[x] < 26 else chars[t[x]]
            x += 1
        rows.append(row.rstrip())
    return ' / '.join(rows).rstrip()            # an empty row 2 leaves 'row 1 /'


def sub_encode(text):
    """The $80-byte picture of a card written as sub_decode writes it."""
    out = b''
    for row in (r.strip() for r in text.split('/')):
        cells, i = [], 0
        while i < len(row):
            if row[i] == '<':
                cells += SUB_SPEAKERS[row[i + 1]]
                i += 3
                continue
            cells.append(ord(row[i]) - 65 if 'A' <= row[i] <= 'Z' else SUB_PUNCT[row[i]])
            i += 1
        assert len(cells) <= 32, f'subtitle row too long: {row!r}'
        out += b''.join((0x2400 | c).to_bytes(2, 'little') for c in cells + [SUB_PUNCT[' ']] * (32 - len(cells)))
    return out


def sub_card(cards, pic):
    """A card's picture in the table's language (blank cards stay)."""
    en = sub_decode(pic)
    if en is None or en.replace('/', '').strip() == '':
        return bytes(pic)
    assert en in cards, f'subtitles: no translation for {en!r}'
    return sub_encode(cards[en])


def sub_cards(path=SUBS_ES):
    """English card -> Spanish card, from subs_es.txt."""
    cards, en = {}, None
    for line in open(path, encoding='ascii'):
        line = line.rstrip('\n')
        if line.startswith('en '):
            en = line[3:].rstrip()
        elif line.startswith('es '):
            assert en is not None and en not in cards, f'subs_es.txt: {line}'
            cards[en] = line[3:].rstrip()
            sub_encode(cards[en])                  # it fits
            en = None
    return cards


def patched(W, P):
    """The week's original ROM with the language patch."""
    r = bytearray(W.rom)
    for o, v in P.items():
        if o < len(r):
            r[o] = v
    return r


# Item Fix's changed messages (tools/itemfix.py) in each language: our wording (unofficial), in
# each translation's own terms. Shown on an Item Fix file in place of the translation's message.
# Notation: '/' starts line 2 then line 3, [W] waits for a button, [S] scrolls a line in, <xx> is
# a raw byte; the end code is added. Japanese: kana, the kanji of JA_KANJI, '　' a space.
ITEMFIX_TEXT = {
    'es': {
        42: 'Ah, ¿Quieres la pala?/Son 100 rupias y será tuya/para siempre.[W][S]¿La quieres?'
            '[S]  <44>No la quiero[S]    Sí, véndemela<FE><68>',
        51: '¡El Boomerang Poderoso!/Puede derrotar enemigos/y traer objetos lejanos.',
        190: '¡Encontraste el Libro de/Mudora! Con él puedes leer/el idioma antiguo de[W][S]Hyrule.',
        324: '¡Qué raro! Siempre que salgo/de casa se pone a llover.',
        325: '¡Qué raro! Siempre que salgo/de casa se pone a llover.[W][S]Por cierto, tu pareces muy'
             '[S]fuerte.[W][S]Quizás tu puedas sacar esa[S]espada dentro del bosque.',
        326: 'La Casa de los Carpinteros/A. Bumpkin y B. Bumpkin/Talan árboles si hace sol',
        343: '¡Espera! No puedes ir aun./No has obtenido siete Tablas/de Piedra.[W][S]También necesitas'
             '[S]el Libro de Mudora.'},
    'fr': {
        42: "Tu veux une pelle?/C'est 100 rubis, et elle sera/à toi pour toujours.[W][S]Ca te convient?"
            "[S]  <44>Pas question![S]    Oui, je l'achète!<FE><68>",
        51: 'Le boomerang puissant!/Il peut tuer les ennemis/et attraper des objets.',
        190: 'Tu as trouvé le livre de/Mudora! Il permet de lire la/langue ancienne.',
        324: "Bizarre... Chaque fois que je/sors de chez moi, il pleut!",
        325: "Bizarre... Chaque fois que je/sors de chez moi, il pleut![W][S]Tu m'as l'air plutôt costaud!"
             "[S]Tu devrais pouvoir retirer[S]l'épée de son socle[W][S]dans les bois.",
        326: "Maison des bûcherons/A. Bumpkin et B. Bumpkin./Au travail s'il fait beau!",
        343: "Attends! Tu ne peux pas/encore entrer. Tu n'as pas/trouvé les sept tablettes de"
             "[W][S]pierre. Il te faut aussi le[S]livre de Mudora."},
    'de': {
        42: 'Du möchtest die Schaufel?/Sie kostet 100 Rubine und/gehört dann für immer dir.'
            '[W][S]Sind wir im Geschäft?[S]  <44>Nie im Leben.[S]    Unbedingt! Her damit!<FE><68>',
        51: 'Der mächtige Bumerang! Er/kann Gegner besiegen und/Gegenstände heranholen.',
        190: 'Du hast das Buch von Mudora/gefunden! Damit kannst du/die alte Sprache lesen.',
        324: 'Seltsam. Immer wenn ich das/Haus verlasse, fängt es an/zu regnen.',
        325: 'Seltsam. Immer wenn ich das/Haus verlasse, fängt es an/zu regnen.[W][S]Übrigens, du siehst'
             ' ziemlich[S]stark aus.[W][S]Du könntest in der Lage sein[S]das Schwert in den Wäldern'
             '[S]herrauszuziehen.',
        326: 'Das Haus der Holzfäller/A. Tölpel und B. Tölpel/Bei gutem Wetter beim Holzen.',
        343: 'Halt! Du kannst nicht hinein/gehen. Du hast die sieben/Steintafeln noch nicht'
             '[W][S]gesammelt. Und du brauchst[S]auch das Buch von Mudora.'},
    'ja': {
        42: 'あら　スコップね/100ルピーで/ずっと　あなたのものよ[W][S]よろしくって?[S]　　<E4>　やっぱり　いらない'
            '[S]　　　　うん　かう<FE><68>',
        51: 'すごい　ブーメランだ!/テキを　たおせるぞ!/アイテムが　とれるぞ!',
        190: 'ムドラの書を　みつけた!/これで　いにしえ文字が/よめるようになった',
        324: 'ふしぎだなあ/いえを　でると　いつも/雨が　ふりだすんだ',
        325: 'ふしぎだなあ/いえを　でると　いつも/雨が　ふりだすんだ[W][S]ところできみは　つよそうだね'
             '[S]森の奥にある　あの剣を[S]抜けるかもしれないね',
        326: 'きこりA作B作のいえ/てんきのいいときは/木を切っています',
        343: '待って!　まだ入っちゃダメ/石盤が　7枚そろっていないわ/それに　ムドラの書も　いるわ'},
}
ITEMFIX_WEEKS = {4: (42, 51, 190, 324, 325, 326, 343), 3: (190,)}
# the characters of Spanish, French and German beyond A-Z, a-z and the space; digits from $34
# the witch's line before the results (weeks 1-3, message 235): our English edit
# (build_merged.WITCH_LINE, "There's still a long way to go. / Come back soon! Heeheehee.") in each
# language, in place of the translations' "don't forget to tune in to our next broadcast"
WITCH_MSG, WITCH_WEEKS = 235, (1, 2, 3)
WITCH_TEXT = {
    'es': ('Aun hay un largo camino que', 'Aun hay un largo camino que/recorrer. ¡Vuelve pronto!/Hehehe.'),
    'fr': ('Il reste encore beaucoup de', 'Il reste encore beaucoup de/chemin à parcourir./Reviens vite! Hihihi!'),
    'de': ('Du hast noch einen langen', 'Du hast noch einen langen/Weg vor dir. Komm bald/wieder! Hehehe.'),
    'ja': ('まだまだ先は長いぞよ', 'まだまだ先は長いぞよ/またすぐに　来るのじゃぞえ/ヒッヒッヒ'),
}
# Messages the English build replaces under a setting (sword.chain_text: the hurricane spin's hint,
# week 4, with HURRICANE on; the magic upgrade's reward, week 3, with the file's MAGIC): our wording
# in each language (unofficial), shown under the same check (sword.CHAINED)
CHAINED_TEXT = {
    (4, 311): {
        'es': '¡La Espada Maestra te/escogió! Mantén B al girar/para el giro huracán.',
        'fr': "Excalibur a choisi son/porteur! Maintiens B en/tournant pour l'ouragan.",
        'de': 'Das Master Schwert hat dich/erwählt! Halte B beim Drehen/für den Wirbelsturm.',
        'ja': 'マスターソードが君を選んだ!/Bを　おしたまま　回ると/ハリケーンだ!'},
    (3, 265): {
        'es': 'Excelente trabajo, Héroe de/la Luz. Como recompensa,/aumento tu magia.',
        'fr': "Excellent travail, Héros/de Lumière. En récompense,/j'augmente ta magie.",
        'de': 'Ausgezeichnet, Held des/Lichtes. Zur Belohnung/stärke ich deine Magie.',
        'ja': '光の勇者よ/すばらしいカツヤクです/ほうびに　魔力を　高めよう'},
}
TEXT_CHARS = {'.': 0x41, ',': 0x42, '!': 0x3E, '?': 0x3F, "'": 0x4D, '-': 0x40}
TEXT_ACCENTS = {'es': {'á': 0x4D, 'é': 0x5C, 'í': 0x5D, 'ó': 0x5E, 'ú': 0x5F, 'ñ': 0x59, '¿': 0x5A, '¡': 0x5B},
                'fr': {'é': 0x5B, 'è': 0x5A, 'ê': 0x5C, 'à': 0x5D, 'â': 0x5F, 'ô': 0x59, 'û': 0x45, 'î': 0x46},
                'de': {'ä': 0x5A, 'ö': 0x5C, 'ü': 0x5E, 'Ü': 0x5D, 'ß': 0x49}}
LINE_WIDTH, JA_LINE = 154, 14           # pixels (the variable-width fonts: past ~158 the line wraps over
                                        # the box's first tile); characters (Japanese)
# the Japanese renderer's characters: single bytes, then FD xx (read off the screen, Japanese-patched week 4)
JA_SINGLE = ('あいうえおやゆよかきくけこわをんさしすせそがぎぐたちつてとげござなにぬねのじずぜはひふへほぞだぢまみむめもづでど'
             'らりるれろばびぶべぼぱぴぷぺぽゃゅょっぁぃぅぇぉアイウエオヤユヨカキクケコワヲンサシスセソガギグタチツテトゲゴザ'
             'ナニヌネノジズゼハヒフヘホゾダヂマミムメモヅデドラリルレロバビブベボパピプペポャュョッァィゥェォ'
             '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ『』?!、ー◀▶…。~')
JA_KANJI = ('行会戻様言剣方無出本当国魔伝地図気人間法屋手恵裏取入口開呼闇道水若探今名目昔奥時使何'
            '長配殿知力封々中全体残助忘東持集新世界両閉分災葉石盤失巣日客土貸異所深前急続場現在切小示大押神左'
            '店生矢来帰老寄城声先注意逃印空黒外願雨者姫心私近勇子物悪真話怪西星化少君右立見買弓割部流教聞穴掘'
            '粉夢住番家村礼事玉火盾光危救機申信旅役思向落帯倒画面変選同崩引早迷休追待投後森走占月二三四年第次'
            '回放送楽父川字文刻書考連田国府矢耕司高戸靖広議辺弘遠藤演守哉感秘読山上解謎命枚項再梅元古代術祈兵'
            '士止木抜作師念借天風銀自王結退動墓下来美')


def encode_text(lang, s, widths=None):
    """ITEMFIX_TEXT notation -> message bytes with the end code. widths: the language's width
    table ($BE:8C00, $100 bytes), to check each line's width."""
    out, line, w = bytearray(), 0, 0
    lines = []
    i = 0
    while i < len(s):
        c = s[i]
        if s.startswith('[W]', i) or s.startswith('[S]', i):
            out.append(0xFA if s[i + 1] == 'W' else 0xF6); i += 3
            lines.append(w); w = 0
            continue
        if c == '<':
            out.append(int(s[i + 1:i + 3], 16)); i += 4
            continue
        if c == '/':
            line += 1
            out.append(0xF8 if line == 1 else 0xF9)
            lines.append(w); w = 0
        elif lang == 'ja':
            if c == '　':
                out.append(0xFF)
            elif c in JA_SINGLE:
                out.append(JA_SINGLE.index(c))
            else:
                out += bytes([0xFD, JA_KANJI.index(c)])
            w += 1
        else:
            if c == ' ':
                b = 0xFF
            elif 'A' <= c <= 'Z':
                b = ord(c) - 65
            elif 'a' <= c <= 'z':
                b = ord(c) - 97 + 0x1A
            elif '0' <= c <= '9':
                b = 0x34 + ord(c) - 48
            else:
                b = TEXT_ACCENTS[lang].get(c, TEXT_CHARS.get(c))
                assert b is not None, f'{lang}: no character {c!r}'
            out.append(b)
            w += widths[b] if widths else 0
        i += 1
    lines.append(w)
    limit = JA_LINE if lang == 'ja' else LINE_WIDTH
    assert max(lines) <= limit, f'{lang}: a line of {max(lines)} in {s!r}'
    return bytes(out + b'\xfb')


def messages(rom, count=None, fe_rom=None, at=TEXT_BANK):
    """[message bytes] of a week's dialogue bank (tools/text.py's format). English: the walk
    must end at $FE5F. A translation: count messages from at (French ends at $FE9F; Japanese
    is at $9C:8000), with the $FE command table of fe_rom (the original)."""
    import text as TX
    b = D.lorom_pc(at)
    bank = bytes(rom[b:b + 0x8000])
    f = D.lorom_pc(FE_TABLE)
    fe = bytes((fe_rom or rom)[f:f + 0x101])
    if count is None:
        starts = TX.messages(bank, fe)
        assert starts, 'text walk'
    else:
        p, starts = 0, [0]
        while len(starts) <= count:
            assert p < 0x8000, 'text walk'
            c = bank[p]
            p += 2 if c in (0xFC, 0xFD) else (3 if fe[bank[p + 1] + 1] & 0x80 else 2) if c == 0xFE else 1
            if c == TX.EOM:
                starts.append(p)
    return [bank[starts[i]:starts[i + 1]] for i in range(len(starts) - 1)]


JA_TEXT, JA_TEXT_END = 0x9C8000, 0xC073     # the Japanese script, still in every week's $9C
# The Japanese patch puts back the original fixed-width renderer over the English one (its font
# is still in $8E): (site, bytes) runs in $8E, each a gate with the patch's code for Japanese.
JA_RENDERER = [(0x8E9829, 5),   # JSL $979000 (our base's fix-ups) : NOP -> LDA $CD : AND #3 : XBA
               (0x8E9B6F, 9),   # a digit's tile
               (0x8E9D78, 5),   # STZ $1CFF -> STZ $1CD8
               (0x8E9E0A, 0xCC),  # a character: the glyph into the text box (JSR $9F7A, $9EDD)
               (0x8EA4E6, 0x24),  # a new line
               (0x8EA530, 5)]   # STZ $1CFF -> STZ $1CE6
JA_ITEM_DATA = 0x17C                # $8D:E02E-E1B1: the Japanese item names' pointers and kana tiles
JA_RTL = 0x8E833D               # an RTL in $8E (PLB : RTL), for the renderer copy's JSRs
TWO_BANKS = (0x9CC0F1, 0x9CD210, 0x9CD261)   # German: the builder's end check, its JMP to the $BD part, that part's end check


def messages_two_banks(rom, fe_rom):
    """[message bytes] of a translation whose text goes on in $BD (German): the patch's index
    builder walks $BC:8000 until a message starts at the end value of its CMP at $9C:C0F1, then
    walks $BD:8000 (whose first message, a filler, gets no index) until its CMP at $9C:D261.
    The renderer reads messages 0-340 from $BC and the rest from $BD."""
    import text as TX
    f = D.lorom_pc(FE_TABLE)
    fe = bytes(fe_rom[f:f + 0x101])
    def walk(bank, stop):
        b = D.lorom_pc(bank)
        data = bytes(rom[b:b + 0x8000])
        p, starts = 0x8000, [0x8000]
        while p != stop:
            assert p < stop, f'text walk: past ${stop:04X}'
            c = data[p - 0x8000]
            p += 2 if c in (0xFC, 0xFD) else (3 if fe[data[p - 0x8000 + 1] + 1] & 0x80 else 2) if c == 0xFE else 1
            if c == TX.EOM:
                starts.append(p)
        return data, starts
    end = lambda a: int.from_bytes(rom[D.lorom_pc(a) + 1:D.lorom_pc(a) + 3], 'little')
    bc, s1 = walk(TEXT_BANK, end(TWO_BANKS[0]))
    bd, s2 = walk(0xBD8000, end(TWO_BANKS[2]))
    def body(data, p):
        q = p
        while True:                                   # to its end of message
            c = data[q - 0x8000]
            q += 2 if c in (0xFC, 0xFD) else (3 if fe[data[q - 0x8000 + 1] + 1] & 0x80 else 2) if c == 0xFE else 1
            if c == TX.EOM:
                return data[p - 0x8000:q - 0x8000]
    return [body(bc, p) for p in s1] + [body(bd, p) for p in s2[1:]], s2[-1]


def two_banks(rom):
    """Does this (patched) week's builder go on in $BD?"""
    o = D.lorom_pc(TWO_BANKS[0]) + 5
    return bytes(rom[o:o + 3]) == b'\x4c' + (TWO_BANKS[1] & 0xFFFF).to_bytes(2, 'little')


def item_names(rom):
    """Week 1's item names: (pointer table values, the strings' bytes from $A3:8000 to the end
    of the last one)."""
    t = D.lorom_pc(ITEM_TABLE)
    ptrs = [rom[t + 2 * i] | rom[t + 2 * i + 1] << 8 for i in range(ITEM_COUNT)]
    end = 0
    for p in ptrs:
        q = D.lorom_pc(0xA30000 | p)
        while rom[q] != 0xFF:
            q += 1
        end = max(end, q + 1 - D.lorom_pc(ITEM_BANK))
    b = D.lorom_pc(ITEM_BANK)
    return ptrs, bytes(rom[b:b + end])


class Install:
    def __init__(self, out, weeks, patches, langs, alloc, read_lang, change=None, read_opts=None, itemfix_opts=None,
                 subs=None, chained=()):
        self.out, self.alloc, self.read, self.change = out, alloc, read_lang, change
        self.chained = chained                      # sword.CHAINED: (week, message, check)
        self.subs = subs                            # (settings routine, bit): the subtitles-off setting
        self.if_opts = itemfix_opts                 # the file options' reader when Item Fix is in
        self.opts = read_opts                       # the file options' reader when Timeless is in
        self.W = {W.week: W for W in weeks}
        self.langs = langs                          # codes in OPTIONS order, English first
        self.P = patches
        self.orig = {W.week: Week(W.week) for W in weeks}
        self.report = []
        self.covered = defaultdict(set)             # (lang, week) -> pcs handled
        if 'de' in langs:
            self.fill_actions('de')

    def fill_actions(self, lang):
        """The pause menu's action words a patch translates in some weeks only (German: entry 0,
        LIFT, in week 3 only, and entry 2 in weeks 3 and 4): the translation from the weeks that
        have it (the English words are the same in every week)."""
        P = self.P[lang]
        for k in range(10):
            got, missing = {}, []
            for w, O in self.orig.items():
                o = D.lorom_pc(ACTION_TABLE8A + MENU_SHIFT[w] + 20 * k)
                new = bytes(P[w].get(o + i, b) for i, b in enumerate(O.rom[o:o + 20]))
                (missing.append(w) if new == bytes(O.rom[o:o + 20]) else got.setdefault(new, []).append(w))
            if got and missing:                    # the latest week's (German: they differ in a blank's palette)
                new, ws = max(got.items(), key=lambda kv: max(kv[1]))
                assert all(bytes(b for i, b in enumerate(v) if i & 1 == 0) == bytes(b for i, b in enumerate(new) if i & 1 == 0)
                           for v in got), f'{lang}: action word {k} differs between weeks'
                for w in missing:
                    o = D.lorom_pc(ACTION_TABLE8A + MENU_SHIFT[w] + 20 * k)
                    P[w].update({o + i: b for i, b in enumerate(new)})
                self.report.append(f'{lang}: action word {k} in week(s) {", ".join(map(str, missing))} '
                                   f'from week {max(ws)}')

    def put(self, data):
        f, c = self.alloc(len(data))
        self.out[f:f + len(data)] = data
        return c

    def put_code(self, make):
        n = len(make(0x808000))
        f, c = self.alloc(n)
        code = make(c)
        assert len(code) == n
        self.out[f:f + n] = code
        return c

    def copies(self, pc, expect):
        """Image offsets of the code at pc over all weeks (each copy once), with its bytes."""
        seen = {}
        for W in self.W.values():
            o = W.image_offset(D.lorom_pc(pc))
            if o is not None and o not in seen:
                seen[o] = W.week
        return seen

    def dispatch(self, a, variants, default, m16):
        """After PHP : PHA : SEP #$20 : JSL read: per language, PLA : PLP and its code."""
        for li, emit in variants.items():
            a(0xC9, li, (BEQ, f'y{li}'), (JMP, f'l{li}'), f'y{li}:')
            if m16:
                a(0xC2, 0x20)
            a(0x68, 0x28); emit(a)
            a(f'l{li}:')
        if m16:
            a(0xC2, 0x20)
        a(0x68, 0x28); default(a)

    def gate(self, at, old, m16, variants, default, kind='jsl'):
        """JSL gate (or JML: the code jumps back itself) over the bytes old at image offset at:
        dispatch on the language."""

        def make(org):
            a = Asm(org)
            a(0x08, 0x48, 0xE2, 0x20); a.long(0x22, self.read)
            self.dispatch(a, variants, default, m16)
            return a.done()
        assert bytes(self.out[at:at + len(old)]) == old, f'lang: {at:06X} holds {bytes(self.out[at:at + len(old)]).hex()}'
        g = self.put_code(make)
        self.out[at:at + len(old)] = bytes([0x22 if kind == 'jsl' else 0x5C]) + g.to_bytes(3, 'little') + b'\xea' * (len(old) - 4)
        self.report.append(f'gate ${self.cpu_of(at):06X} -> ${g:06X}')
        return g

    # -- text ---------------------------------------------------------------------------------
    def text(self):
        tables = {}                                  # (lang index, week) -> table address
        if_tables = {}                               # the same with Item Fix's messages
        if_msgs = {}
        if self.if_opts is not None:
            import itemfix as IFX
            P_IF = IFX.load(ROOT_DIR)
            if_msgs = {w: IFX.changed_messages(self.orig[w], P_IF) if w in P_IF else {} for w in ITEMFIX_WEEKS}
        bodies, placed = {}, {}
        extra = {}                                   # (lang index, week) -> [(message, check, address)]
        for li, lang in enumerate(self.langs):
            if lang == 'en':
                continue
            for w, W in self.W.items():
                en = messages(self.orig[w].rom)
                r = patched(self.orig[w], self.P[lang][w])
                if two_banks(r):
                    tr, end = messages_two_banks(r, self.orig[w].rom)
                    b = D.lorom_pc(0xBD8000)
                    self.covered[(lang, w)] |= set(range(b, b + (end - 0x8000) + len(tr[-1])))
                elif lang == 'ja':
                    tr = messages(r, len(en), self.orig[w].rom, JA_TEXT)
                    b = D.lorom_pc(JA_TEXT)
                    self.covered[(lang, w)] |= set(range(b, b + JA_TEXT_END - 0x8000))
                else:
                    tr = messages(r, len(en), self.orig[w].rom)
                assert len(tr) == len(en), f'{lang} week {w}: {len(tr)} messages, not {len(en)}'
                if w in WITCH_WEEKS:                          # the witch's line, as our English
                    wt = None if lang == 'ja' else r[D.lorom_pc(FONT_WIDTH_TABLE):D.lorom_pc(FONT_WIDTH_TABLE) + 0x100]
                    first, line = WITCH_TEXT[lang]
                    assert tr[WITCH_MSG].startswith(encode_text(lang, first)[:-1]), f'{lang} week {w}: message {WITCH_MSG}'
                    tr = list(tr); tr[WITCH_MSG] = encode_text(lang, line, wt)
                ptrs = b''
                for body in tr:
                    if body not in bodies:
                        bodies[body] = self.put(body)
                    ptrs += bodies[body].to_bytes(3, 'little')
                if ptrs not in placed:
                    placed[ptrs] = self.put(ptrs)
                tables[(li, w)] = placed[ptrs]
                for cw, msg, check in self.chained:            # our version of a chained message
                    if cw == w:
                        wt = None if lang == 'ja' else r[D.lorom_pc(FONT_WIDTH_TABLE):D.lorom_pc(FONT_WIDTH_TABLE) + 0x100]
                        body = encode_text(lang, CHAINED_TEXT[(w, msg)][lang], wt)
                        if body not in bodies:
                            bodies[body] = self.put(body)
                        extra.setdefault((li, w), []).append((msg, check, bodies[body]))
                if self.if_opts is not None and w in ITEMFIX_WEEKS:   # Item Fix's messages in our wording
                    assert set(ITEMFIX_WEEKS[w]) == set(if_msgs[w]), f'item fix: week {w} changes {sorted(if_msgs[w])}'
                    wt = None if lang == 'ja' else r[D.lorom_pc(FONT_WIDTH_TABLE):D.lorom_pc(FONT_WIDTH_TABLE) + 0x100]
                    p2 = bytearray(ptrs)
                    for i in ITEMFIX_WEEKS[w]:
                        body = encode_text(lang, ITEMFIX_TEXT[lang][i], wt)
                        if body not in bodies:
                            bodies[body] = self.put(body)
                        p2[3 * i:3 * i + 3] = bodies[body].to_bytes(3, 'little')
                    if bytes(p2) not in placed:
                        placed[bytes(p2)] = self.put(bytes(p2))
                    if_tables[(li, w)] = placed[bytes(p2)]
                b = D.lorom_pc(TEXT_BANK)
                self.covered[(lang, w)] |= set(range(b, b + 0x8000))
        count = len(messages(self.orig[4].rom))

        def stub(org, before):                     # 16-bit M/X
            a = Asm(org)
            before(a)
            a(0x08, 0xDA, 0x48, 0xE2, 0x20); a.long(0x22, self.read); a(0xC9, 0x00, (BNE, 'tr'), (JMP, 'out'))
            a('tr:')
            for li in sorted({li for li, _ in tables}):
                a(0xC9, li, (BEQ, f'is{li}'), (JMP, f'n{li}'), f'is{li}:')
                for (l2, w), t in tables.items():
                    if l2 != li:
                        continue
                    a.long(0xAF, WEEK); a(0xC9, w, (BEQ, f'w{li}_{w}'), (JMP, f'nw{li}_{w}'), f'w{li}_{w}:')
                    for msg, check, m in extra.get((li, w), []):
                        skip = f'cx{li}_{w}_{msg}'
                        check(a, skip)                     # 8-bit A
                        a(0xC2, 0x20); a.long(0xAF, 0x7E0000 | MESSAGE_ID); a(0xC9, msg & 0xFF, msg >> 8, (BNE, skip))
                        a(0xA9, m & 0xFF, m >> 8 & 0xFF, 0x85, 0x04, 0xA9, m >> 16, 0x00, 0x85, 0x06, (JMP, 'out'))
                        a(f'{skip}:', 0xE2, 0x20)
                    a(0xC2, 0x30); a.long(0xAF, 0x7E0000 | MESSAGE_ID)
                    a(0xC9, count & 0xFF, count >> 8, (BCC, f'ok{li}_{w}'), (JMP, 'out'))
                    a(f'ok{li}_{w}:', 0x0A, 0x18); a.long(0x6F, 0x7E0000 | MESSAGE_ID); a(0xAA)   # X = message * 3
                    if (li, w) in if_tables:             # an Item Fix file: its table
                        a(0xDA, 0xE2, 0x20); a.long(0x22, self.if_opts); a(0xC2, 0x20, 0xFA, 0x29, OP_ITEMFIX, 0x00, (BEQ, f'pl{li}_{w}'))
                        t2 = if_tables[(li, w)]
                        a.long(0xBF, t2); a(0x85, 0x04); a.long(0xBF, t2 + 2); a(0x29, 0xFF, 0x00, 0x85, 0x06, (JMP, 'out'))
                        a(f'pl{li}_{w}:')
                    a.long(0xBF, t); a(0x85, 0x04); a.long(0xBF, t + 2); a(0x29, 0xFF, 0x00, 0x85, 0x06, (JMP, 'out'))
                    a(f'nw{li}_{w}:')
                a(f'n{li}:')
            a('out:', 0xC2, 0x30, 0x68, 0xFA, 0x28, 0x6B)
            return a.done()
        n = []
        for o in self.copies(TEXT_HOOK, TEXT_HOOK_BYTES):
            cur = bytes(self.out[o:o + 7])
            if cur == TEXT_HOOK_BYTES:
                before = lambda a: (a(0xA9, 0x7F, 0x7F), a.long(0x8F, 0x7F1200))
            else:
                assert cur[0] == 0x22 and cur[4:] == b'\xea' * 3, f'text hook at {o:06X}: {cur.hex()}'
                old = int.from_bytes(cur[1:4], 'little')
                before = lambda a, old=old: a.long(0x22, old)
            s = self.put_code(lambda org: stub(org, before))
            self.out[o:o + 7] = b'\x22' + s.to_bytes(3, 'little') + b'\xea' * 3
            n.append(f'${self.cpu_of(o):06X} -> ${s:06X}')
        if extra:
            self.report.append('text: chained messages ' + ', '.join(
                sorted({f'{m} (week {w})' for (li, w), v in extra.items() for m, _, _ in v})))
        if if_tables:
            self.report.append('text: Item Fix messages (' + ', '.join(sorted({self.langs[li] for li, _ in if_tables})) + ')')
        self.report.append(f'text: {len(bodies)} messages ({sum(map(len, bodies)) // 1024} KB), '
                           f'{len(set(tables.values()))} pointer tables; renderer hooks ' + ', '.join(n))

    # -- the dialogue font --------------------------------------------------------------------
    def font(self):
        base = {}
        p = D.lorom_pc(FONT[0])
        for li, lang in enumerate(self.langs):
            if lang in ('en', 'ja'):                 # Japanese: its own renderer (renderer())
                continue
            data = None
            for w in self.W:
                d = bytes(patched(self.orig[w], self.P[lang][w])[p:p + FONT[1]])
                assert data is None or d == data, f'{lang}: the font differs between weeks'
                data = d
                self.covered[(lang, w)] |= set(range(p, p + FONT[1]))
            if data != bytes(self.orig[4].rom[p:p + FONT[1]]):
                base[li] = self.put(data)
        if not base:
            return
        for o in self.copies(FONT_PTR, FONT_PTR_BYTES):
            self.gate(o, FONT_PTR_BYTES, True,
                      {li: (lambda a, c=c, li=li: a(0xC9, 0x00, 0x0C, (BCS, f'hi{li}'),
                                                    0x18, 0x69, c & 0xFF, c >> 8 & 0xFF, 0x85, 0x04, 0xA9, c >> 16, 0x00, 0x85, 0x06, 0x6B,
                                                    f'hi{li}:', FONT_PTR_BYTES, 0x6B)) for li, c in base.items()},
                      lambda a: a(FONT_PTR_BYTES, 0x6B))
        for o in self.copies(FONT_WIDTH, FONT_WIDTH_BYTES):
            self.gate(o, FONT_WIDTH_BYTES, False,
                      {li: (lambda a, c=c: (a.long(0xBF, c + 0xC00), a(0x6B))) for li, c in base.items()},
                      lambda a: a(FONT_WIDTH_BYTES, 0x6B))
        self.report.append('font: ' + ', '.join(f'{self.langs[li]} ${c:06X}' for li, c in base.items()))

    def renderer(self):
        """Japanese: the patch's fixed-width renderer (JA_RENDERER), a gate per run in both $8E
        copies. The copy's JSRs into $8E go as PHK : PEA return-1 : PEA rtl-1 : JML (the RTS
        lands on an RTL in that $8E copy, which comes back here); a branch out of a run as the
        opposite branch over a JML."""
        if 'ja' not in self.langs:
            return
        li = self.langs.index('ja')
        O4 = self.orig[4]
        n = 0
        for site, size in JA_RENDERER:
            pc = D.lorom_pc(site)
            ja = None
            for w in self.W:
                r = patched(self.orig[w], self.P['ja'][w])
                assert ja is None or bytes(r[pc:pc + size]) == ja, f'ja: ${site:06X} differs between weeks'
                ja = bytes(r[pc:pc + size])
                self.covered[('ja', w)] |= set(range(pc, pc + size))
            fl = O4.cdl[pc] & 0x30
            assert O4.cdl[pc] & 1 and not any(O4.cdl[pc + k] & (D.JUMP | D.SUB) for k in range(1, 6)), f'ja: ${site:06X}'
            en = bytes(O4.rom[pc:pc + size])
            for o in self.copies(site, None):
                bank = self.cpu_of(o) >> 16
                rtl = (bank << 16) | (JA_RTL & 0xFFFF)
                assert self.out[o - pc + D.lorom_pc(JA_RTL)] == 0x6B
                img = bytes(self.out[o:o + size])     # English as the image has it (maybe a hook)
                head, q = [], 0                      # whole instructions over 4 bytes
                while q < 4:
                    op, m, mode, ln, x = D.decode(img, q, fl)
                    head.append((bank << 16 | (site + q) & 0xFFFF, img[q:q + ln], m, mode))
                    q += ln
                assert img[:q] == en[:q] or img[0] in (0x22, 0x5C) and en[0] == 0x22, f'ja: ${site:06X} changed in the image'
                ins = self.decode(ja, 0, bank << 16 | site & 0xFFFF, size, fl)
                end = bank << 16 | (site + size) & 0xFFFF

                def var(a, ins=ins, end=end, rtl=rtl, bank=bank):
                    jsr = any(m == 'JSR' for _, _, m, _ in ins)
                    for k, (at, raw, m, mode) in enumerate(ins):
                        if m == 'JSR' and mode == 'abs':
                            ret = a.org + len(a.b) + 11 - 1
                            a(0x4B, 0xF4, ret & 0xFF, ret >> 8 & 0xFF, 0xF4, (rtl - 1) & 0xFF, (rtl - 1) >> 8 & 0xFF)
                            a.long(0x5C, bank << 16 | raw[1] | raw[2] << 8)
                        elif mode == 'rel8':
                            t = (at + 2 + (raw[1] - 256 if raw[1] > 127 else raw[1])) & 0xFFFF
                            if (site & 0xFFFF) <= t < (site + size) & 0xFFFF:
                                assert not jsr, f'ja: ${at:06X}: a branch in a run with JSRs'
                                a(raw)
                            else:                    # the opposite branch over a JML
                                assert raw[0] & 0x1F == 0x10 and raw[0] != 0x80, f'ja: ${at:06X}'
                                a(raw[0] ^ 0x20, 4); a.long(0x5C, bank << 16 | t)
                        else:
                            assert m not in ('JSR', 'JMP', 'RTS', 'PHK', 'PER', 'BRL') and mode != 'rel16', f'ja: ${at:06X}: {m}'
                            a(raw)
                    a.long(0x5C, end)
                q = sum(len(x[1]) for x in head)
                back = bank << 16 | (site + q) & 0xFFFF
                self.gate(o, bytes(self.out[o:o + q]), not fl & 0x20, {li: var},
                          lambda a, head=head, back=back: (self.spans_emit(a, head) or a.long(0x5C, back)), kind='jml')
                n += 1
        self.report.append(f'ja: renderer, {n} gates')

    # -- week 1's item names ------------------------------------------------------------------
    def items(self):
        if 1 not in self.W:
            return
        W1 = self.W[1]
        en_ptrs, en_str = item_names(self.orig[1].rom)
        var = {}
        for li, lang in enumerate(self.langs):
            if lang in ('en', 'ja'):                 # Japanese: its own item-name code (menus())
                continue
            r = patched(self.orig[1], self.P[lang][1])
            ptrs, strs = item_names(r)
            t, b = D.lorom_pc(ITEM_TABLE), D.lorom_pc(ITEM_BANK)
            for w in self.W:
                self.covered[(lang, w)] |= set(range(b, b + 0x1000))     # read in week 1 only
            for w in self.W:                # the table too (read in week 1 only)
                self.covered[(lang, w)] |= set(range(t, t + 2 * ITEM_COUNT))
            if (ptrs, strs) == (en_ptrs, en_str):
                continue
            c = self.put(strs)
            table = b''.join(((c & 0xFFFF) + p - 0x8000).to_bytes(2, 'little') for p in ptrs)
            assert (c & 0xFFFF) + len(strs) <= 0x10000
            var[li] = (self.put(table), c >> 16)
        o = W1.image_offset(D.lorom_pc(ITEM_NAMES))
        if 'ja' in self.langs:
            var[self.langs.index('ja')] = self.items_ja(o)
        if not var:
            return
        old = bytes(self.out[o:o + 11])
        assert old[0] == 0xBF and old[4:7] == b'\x85\x00\xa9' and old[8:] == b'\x00\x85\x02', f'item names: {old.hex()}'
        self.gate(o, old, True,
                  {li: (v if callable(v) else
                        (lambda a, t=v[0], bank=v[1]: (a.long(0xBF, t), a(0x85, 0x00, 0xA9, bank, 0x00, 0x85, 0x02, 0x6B))))
                   for li, v in var.items()},
                  lambda a: a(old, 0x6B))
        self.report.append('item names (week 1): ' + ', '.join(self.langs[li] for li in var))

    def items_ja(self, o):
        """Japanese week 1: the patch's own item-name routine (from ITEM_NAMES to its RTS), which
        reads the original Japanese names (pointers at $8D:E02E into $8D, kana to tiles at
        $8D:E070): run as a variant of the item-name gate, with those two tables from a copy.
        It drops the gate's JSL return and ends at the original routine's RTS."""
        r = patched(self.orig[1], self.P['ja'][1])
        p = D.lorom_pc(ITEM_NAMES)
        end = bytes(r[p:p + 0x100]).find(b'\xe2\x30\x60')
        code = bytearray(r[p:p + end + 2])               # up to its SEP #$30
        tab = D.lorom_pc(ITEM_TABLE)
        data = bytes(r[tab:tab + JA_ITEM_DATA])
        for w in self.W:
            assert bytes(patched(self.orig[w], self.P['ja'][w])[tab:tab + JA_ITEM_DATA]) == data
            self.covered[('ja', w)] |= set(range(tab, tab + JA_ITEM_DATA))
            if self.orig[w].cdl[p] & 1:
                self.covered[('ja', w)] |= set(range(p, p + end + 3))
        c = self.put(data)
        n = 0
        for k in range(len(code) - 3):
            t = int.from_bytes(code[k + 1:k + 4], 'little')
            if code[k] in (0xBF, 0xAF) and ITEM_TABLE <= t < ITEM_TABLE + JA_ITEM_DATA:
                code[k + 1:k + 4] = (c + t - ITEM_TABLE).to_bytes(3, 'little')
                n += 1
        assert n == 2, f'ja: item names: {n} table reads'
        rts = bytes(self.orig[1].rom[p:p + 0x100]).find(b'\xe2\x30\x60') + 2
        assert self.out[o + rts] == 0x60
        back = self.cpu_of(o + rts)
        return lambda a: (a(0x68, 0xE2, 0x20, 0x68, 0xC2, 0x20), a(bytes(code)), a.long(0x5C, back))

    # -- graphics sheets ----------------------------------------------------------------------
    def sheets(self):
        """Changed graphics sheets (LZ streams and RAW ones): a gate at every read of the sheet
        table at $8E:8000 (each LDA table,Y or LDA table : STA dp is already a per-week JML hook,
        in both copies of $8E): for a sheet the language changes in the running week, it loads
        that part (bank, high or low byte) of the language's copy instead."""
        streams = {}
        per = defaultdict(dict)                      # (lang index, week) -> {sheet: address}
        if LABELS:
            label_check()
        for li, lang in enumerate(self.langs):
            if lang == 'en':
                continue
            for w in self.W:
                O = self.orig[w]
                r = patched(O, self.P[lang][w])
                en = {i: (p, n) for i, a, p, n in G.sheets(O.rom) if p is not None}
                lsheets = {s for _, ss in LABEL_SHEETS for s in ss} if lang in LABELS else set()
                raw = {i: G.decompress(r, p) for i, a, p, n in G.sheets(r) if i in lsheets}
                for i, a, p, n in G.sheets(r):
                    if p is None:
                        continue
                    d, e = G.sheet_data(r, i, p, n), G.sheet_data(O.rom, i, *en[i])
                    if i in lsheets:                 # our labels (LABELS)
                        d = G.store(label_edit(lang, i, raw[i], raw))
                    self.covered[(lang, w)] |= set(range(p, p + len(d))) | set(range(en[i][0], en[i][0] + len(e)))
                    if d == e:
                        continue
                    if d not in streams:
                        streams[d] = self.put(d)
                    per[(li, w)][i] = streams[d]
        if not per:
            return
        rom = self.orig[4].rom
        cdl = self.orig[4].cdl
        sites = []                                   # (cpu, part shift, base, indexed, dp)
        b = D.lorom_pc(0x8E8000)
        for p in range(b, b + 0x8000 - 5):
            if rom[p] in (0xB9, 0xAD) and rom[p + 3] == 0x85 and cdl[p] & 1:
                t = rom[p + 1] | rom[p + 2] << 8
                for shift, start in ((16, 0x8000), (8, 0x80DF), (0, 0x81BE)):
                    if t - start in (0, 0x73):
                        assert cdl[p] & 0x30 == 0x30, f'sheet read ${snes(p):06X}: not 8-bit'
                        sites.append((snes(p), shift, t - start, rom[p] == 0xB9, rom[p + 4]))
        n = 0
        for cpu, shift, base, indexed, dp in sites:
            for o in self.copies(cpu, None):
                assert self.out[o] == 0x5C and self.out[o + 4] == 0xEA, f'sheet read at {o:06X} is not a hook'
                old = int.from_bytes(self.out[o + 1:o + 4], 'little')
                back = self.cpu_of(o + 5)

                def make(org, old=old, back=back, shift=shift, base=base, indexed=indexed, dp=dp):
                    a = Asm(org)
                    a(0x08, 0x48); a.long(0x22, self.read); a(0xC9, 0x00, (BNE, 'tr'), (JMP, 'old'), 'tr:')
                    for li in sorted({li for li, _ in per}):
                        a(0xC9, li, (BEQ, f'y{li}'), (JMP, f'n{li}'), f'y{li}:')
                        for (l2, w), m in per.items():
                            if l2 != li:
                                continue
                            a.long(0xAF, WEEK); a(0xC9, w, (BEQ, f'yw{li}_{w}'), (JMP, f'nw{li}_{w}'), f'yw{li}_{w}:')
                            for i, c in sorted(m.items()):
                                if indexed and 0 <= i - base < 0x100:
                                    a(0xC0, i - base, (BNE, f's{li}_{w}_{i}'))
                                elif indexed or i != base:
                                    continue
                                a(0x68, 0x28, 0xA9, c >> shift & 0xFF, 0x85, dp); a.long(0x5C, back)
                                if indexed:
                                    a(f's{li}_{w}_{i}:')
                            a((JMP, 'old'), f'nw{li}_{w}:')
                        a((JMP, 'old'), f'n{li}:')
                    a('old:', 0x68, 0x28); a.long(0x5C, old)
                    return a.done()
                g = self.put_code(make)
                self.out[o + 1:o + 4] = g.to_bytes(3, 'little')
                n += 1
        self.report.append(f'sheets: {len(streams)} streams; ' + '; '.join(
            f'{self.langs[li]} week {w}: ' + ' '.join(f'{i:02X}' for i in sorted(m)) for (li, w), m in per.items())
            + f'; {n} table reads gated')

    @staticmethod
    def cpu_of(o):
        return ((0x80 | o >> 16) if o < 0x400000 else ((o - 0x400000) >> 16)) << 16 | (o & 0xFFFF)

    def drops(self):
        """DROPPED, DROPPED_KINDS and DEFERRED count as handled (DROPPED checked where it can be)."""
        for li, lang in enumerate(self.langs):
            if lang == 'en':
                continue
            for w in self.W:
                O = self.orig[w]
                r = patched(O, self.P[lang][w])
                if lang in ('fr', 'de'):
                    moved = 0xBDFFC0 if lang == 'fr' else 0xBDFF00
                    a, b = D.lorom_pc(moved), D.lorom_pc(0xBCFF00)
                    assert r[a:a + 45] == O.rom[b:b + 45], f'{lang} week {w}: ${moved:06X} is not our $BC:FF00'
                    a = D.lorom_pc(0x8E9E54)
                    assert (bytes(O.rom[a:a + 3]), bytes(r[a:a + 3])) == (b'\x00\xff\xbc', (moved & 0xFFFF).to_bytes(2, 'little') + b'\xbd')
                if lang in DROPPED_ROOMS:
                    lo, hi = DROPPED_ROOMS[lang]
                    t = D.lorom_pc(int.from_bytes(r[D.lorom_pc(TILES) + 1:D.lorom_pc(TILES) + 4], 'little')) >> 15
                    self.covered[(lang, w)] |= {o for o in self.P[lang][w] if lo <= snes(o) >> 16 <= hi and o >> 15 != t}
                later = [(a + MENU_SHIFT[w], n, 'map tweaks') for a, n in MAP_CODE] if lang == 'fr' else []
                for a, n, why in DROPPED.get(lang, []) + [(a, n, 'deferred') for a, n in DEFERRED.get(lang, [])] + later:
                    self.covered[(lang, w)] |= set(range(D.lorom_pc(a), D.lorom_pc(a) + n))
                self.covered[(lang, w)] |= {o for o in self.P[lang][w] if O.kind(o) in DROPPED_KINDS}

    def bank_of(self, w, a):
        """CPU address of week w's a in the image."""
        return self.cpu_of(self.W[w].image_offset(D.lorom_pc(a)))

    def spans_emit(self, a, ins):
        """Emit decoded instructions [(snes, raw, m, mode)]: verbatim, but a final JSR abs becomes
        PEA return-1 : JML, BRA/JMP abs JML; anything else that depends on K is refused."""
        for k, (at, raw, m, mode) in enumerate(ins):
            last = k == len(ins) - 1
            if m == 'JSR' and mode == 'abs':
                assert last, f'${at:06X}: JSR not last'
                ret = (at + 3 - 1) & 0xFFFF
                a(0xF4, ret & 0xFF, ret >> 8); a.long(0x5C, (at & 0xFF0000) | raw[1] | raw[2] << 8)
                return True
            if m in ('BRA', 'JMP') and mode in ('rel8', 'abs'):
                assert last, f'${at:06X}: {m} not last'
                t = (at + 2 + (raw[1] - 256 if raw[1] > 127 else raw[1])) & 0xFFFF if mode == 'rel8' else raw[1] | raw[2] << 8
                a.long(0x5C, (at & 0xFF0000) | t)
                return True
            assert mode not in ('rel8', 'rel16') and m not in ('JSR', 'JMP', 'RTS', 'PHK', 'PER', 'MVN', 'MVP') or m in ('MVN', 'MVP'), f'${at:06X}: {m}'
            a(raw)
        return False

    def decode(self, buf, o, cpu, end, fl):
        """[(snes, raw, m, mode)] of buf[o:] up to end bytes, flags fl (REP/SEP followed)."""
        ins, q = [], 0
        while q < end:
            op, m, mode, ln, x = D.decode(buf, o + q, fl)
            if m == 'REP':
                fl &= ~x
            if m == 'SEP':
                fl |= x
            ins.append((cpu + q, bytes(buf[o + q:o + q + ln]), m, mode))
            q += ln
        assert q == end, f'${cpu:06X}: instructions end at +{q}, not +{end}'
        return ins

    def menu_text(self, lang, w0):
        """{offset in $8A: byte} of our pause menu wording for a language whose patch leaves it
        in English (MENU_ITEMS, MENU_ACTIONS), at week w0's addresses."""
        out = {}
        sh = MENU_SHIFT[w0]
        def put_row(a, text):
            for k, ch in enumerate(text):
                if ch == '~':                        # keep the cell (an icon)
                    continue
                v = 0x2400 | (0xF5 if ch == ' ' else ord(ch) - 65)
                o = a - 0x8A8000 + (sh if a >= 0x8AA000 else 0) + 2 * k
                out[o], out[o + 1] = v & 0xFF, v >> 8
        for k, (r1, r2) in MENU_ITEMS.get(lang, {}).items():
            assert len(r1) == len(r2) == 8, (r1, r2)
            put_row(ITEM_TABLE8A + 32 * k, r1); put_row(ITEM_TABLE8A + 32 * k + 16, r2)
        for k, word in MENU_ACTIONS.get(lang, {}).items():
            assert len(word) == 5
            put_row(ACTION_TABLE8A + 20 * k + 10, word)
        return out

    @staticmethod
    def by_week(a, groups, body, tag):
        """body(a, value) for the running week's group of [(weeks, value)], registers kept (each
        body ends in a jump)."""
        if len(groups) == 1:
            return body(a, groups[0][1])
        a(0x08, 0xE2, 0x20, 0x48); a.long(0xAF, WEEK)          # PHP : SEP #$20 : PHA (A's low byte)
        for k, (ws, _) in enumerate(groups[:-1]):
            for w in ws:
                a(0xC9, w, (BNE, f'{tag}n{k}_{w}'), (JMP, f'{tag}g{k}'), f'{tag}n{k}_{w}:')
        a(0x68, 0x28); body(a, groups[-1][1])
        for k, (_, v) in enumerate(groups[:-1]):
            a(f'{tag}g{k}:', 0x68, 0x28); body(a, v)

    def menus(self):
        """The pause menu, dungeon map and HUD. Per language that changes them (French: the
        patch, lang.MENU_*; Spanish: our wording, menu_text): a copy of each $8A copy with the
        language's bytes in a spare window, the data bank set to it at every PHB : PHK : PLB of
        $8A. French also: the HUD's MVN from it, gates over the changed tile writes, and the
        patch's extra tiles uploaded before the RAW sheets."""
        langs = [l for l in self.langs if l in PATCH_MENUS or l in MENU_ITEMS]
        if not langs:
            return
        plangs = [l for l in langs if l in PATCH_MENUS]
        spare = [w for w in range(0x3F, 0, -1)
                 if self.out[0x400000 + w * 0x10000 + 0x8000:0x400000 + w * 0x10000 + 0x10000] == b'\xdb' * 0x8000]
        b8a = D.lorom_pc(0x8A8000)
        copies = {}                                  # image offset of a $8A copy -> (weeks, window)
        for w in sorted(self.W):
            o = self.W[w].image_offset(b8a)
            copies.setdefault(o, []).append(w)
        sites = 0
        for o, ws in copies.items():
            w0 = ws[0]
            O = self.orig[w0]
            wins = {}                                # lang index -> [(weeks, window)]: weeks whose bytes are alike share one
            pr = {}                                  # lang index -> the patched week w0 (patch languages)
            for lang in langs:
                li = self.langs.index(lang)
                groups = []                          # [(weeks, {offset: byte})]
                for w in ws:
                    if lang in PATCH_MENUS:
                        r = patched(self.orig[w], self.P[lang][w])
                        if w == w0:
                            pr[li] = r
                        Ow = self.orig[w].rom
                        nw = {i: r[b8a + i] for i in range(0x8000) if r[b8a + i] != Ow[b8a + i]}
                    else:
                        nw = self.menu_text(lang, w0)
                    g = next((g for g in groups if g[1] == nw), None)
                    if g:
                        g[0].append(w)
                    else:
                        groups.append(([w], nw))
                wins[li] = []
                for gws, nw in groups:
                    win = spare.pop(0)
                    wo = 0x400000 + win * 0x10000 + 0x8000
                    copy = bytearray(self.out[o:o + 0x8000])
                    for i, v in nw.items():
                        copy[i] = v
                    self.out[wo:wo + 0x8000] = copy
                    wins[li].append((gws, win))
                    self.report.append(f'{lang}: $8A for weeks {",".join(map(str, gws))} in window ${win:02X}')
            bank = self.cpu_of(o) >> 16
            sh = MENU_SHIFT[w0]
            cdl = bytearray(O.cdl[b8a:b8a + 0x8000])
            for w in ws[1:]:
                for i, c in enumerate(self.orig[w].cdl[b8a:b8a + 0x8000]):
                    cdl[i] |= c
            # PHB : PHK : PLB -> the data bank is the window in French
            for i in range(0x7FFE):
                if not (O.rom[b8a + i] == 0x8B and O.rom[b8a + i + 1] == 0x4B and O.rom[b8a + i + 2] == 0xAB and cdl[i + 1] & 1):
                    continue
                n, fl = 3, cdl[i] & 0x30
                tail = []
                while n < 4:
                    op, m, mode, ln, x = D.decode(O.rom, b8a + i + n, cdl[i + n] or fl)
                    tail.append((bank << 16 | 0x8000 + i + n, bytes(O.rom[b8a + i + n:b8a + i + n + ln]), m, mode))
                    n += ln
                start = i
                if any(cdl[i + k] & (D.JUMP | D.SUB) for k in range(1, n)):
                    # a branch lands inside: take the instruction before instead (REP #$30 at $E63F)
                    assert O.rom[b8a + i - 2] == 0xC2 and not any(cdl[i - 2 + k] & (D.JUMP | D.SUB) for k in range(1, 5)), \
                        f'fr: PHB at ${0x8A8000 + i:06X}'
                    start, n, tail = i - 2, 5, []
                old = bytes(self.out[o + start:o + start + n])
                assert old == bytes(O.rom[b8a + start:b8a + start + n]), f'fr: ${bank:02X}:{0x8000 + start:04X} changed in the image'
                head = old[:start and (i - start)] if start != i else b''
                back = bank << 16 | 0x8000 + start + n

                def body(a, db, head=head, tail=tail, back=back):
                    a(head, 0x8B, 0xF4, db, db, 0xAB, 0xAB)          # PHB : PEA db db : PLB : PLB
                    if not self.spans_emit(a, tail):
                        a.long(0x5C, back)
                self.gate(o + start, old, not cdl[start] & 0x20,
                          {l: (lambda a, l=l, body=body: self.by_week(a, wins[l], body, f'L{l}')) for l in wins},
                          lambda a, body=body: body(a, bank), kind='jml')
                sites += 1
            if not pr:
                continue
            # the HUD's tilemap
            at = D.lorom_pc(HUD_MOVE) + sh - b8a
            old = bytes(self.out[o + at:o + at + 6])
            assert old == bytes.fromhex('a080c7547e') + bytes([bank]), f'HUD move {old.hex()}'
            back = bank << 16 | 0x8000 + at + 6
            hud = lambda a, win, back=back: (a(0xA0, 0x80, 0xC7, 0x54, 0x7E, win), a.long(0x5C, back))
            self.gate(o + at, old, True,
                      {li: (lambda a, li=li, hud=hud: self.by_week(a, wins[li], hud, f'H{li}')) for li in pr},
                      lambda a: (a(old[:5], bank), a.long(0x5C, back)), kind='jml')
            # the tile writes
            for s0, e0 in merged_ranges(MENU_CODE + JA_MENU_CODE):
                at = D.lorom_pc(s0) + sh - b8a
                n, fl = 0, (cdl[at] & 0x30 if cdl[at] & 1 else 0)   # unlogged: 16-bit
                while n < max(4, e0 - s0):            # whole instructions, at least 4 bytes
                    n += D.decode(O.rom, b8a + at + n, fl)[3]
                assert n == e0 - s0 or e0 - s0 < 4, f'${s0:06X}: instructions'
                for li, r in pr.items():              # the same in every week of the copy
                    for w in ws[1:]:
                        rw = patched(self.orig[w], self.P[self.langs[li]][w])
                        assert bytes(rw[b8a + at:b8a + at + n]) == bytes(r[b8a + at:b8a + at + n]), f'${s0:06X}: weeks differ'
                old = bytes(self.out[o + at:o + at + n])
                assert old == bytes(O.rom[b8a + at:b8a + at + n]), f'${s0:06X} changed in the image'
                assert not any(cdl[at + k] & (D.JUMP | D.SUB) for k in range(1, n)), f'a branch into ${s0:06X}'
                back = bank << 16 | 0x8000 + at + n
                gv = {li: (lambda a, new=bytes(r[b8a + at:b8a + at + n]), back=back: (a(new), a.long(0x5C, back)))
                      for li, r in pr.items() if bytes(r[b8a + at:b8a + at + n]) != old}
                if gv:
                    self.gate(o + at, old, not fl & 0x20, gv, lambda a, old=old, back=back: (a(old), a.long(0x5C, back)), kind='jml')
            for lang in plangs:
                for w in ws:
                    self.covered[(lang, w)] |= set(range(b8a, b8a + 0x8000)) - \
                        ({D.lorom_pc(a) + MENU_SHIFT[w] + k for a, n in MAP_CODE for k in range(n)} if lang == 'fr' else set())
        if not plangs:
            self.report.append(f'menus: {sites} data bank gates')
            return
        # the extra tiles: the patch's routine (a DMA of $1800 bytes to VRAM $7000) called at $8E:93A2
        # instead of LDA #$7000 : STA $2116 (French: $AF:A000; German: $AF:A000 in weeks 1-2,
        # $BA:A000 in 3-4), per week alike
        uploads = {}                                 # lang index -> the routine's copy
        for lang in plangs:
            li = self.langs.index(lang)
            routine = tiles = None
            tl = D.lorom_pc(TILES)
            if all(bytes(patched(self.orig[w], self.P[lang][w])[tl:tl + 6]) == bytes(self.orig[w].rom[tl:tl + 6]) for w in self.W):
                continue                             # Japanese: none
            for w in self.W:
                r = patched(self.orig[w], self.P[lang][w])
                call = bytes(r[tl:tl + 6])
                assert call[0] == 0x22 and call[4:] == b'\xea\xea', f'{lang} week {w}: $8E:93A2'
                a = D.lorom_pc(int.from_bytes(call[1:4], 'little'))
                rt = bytes(r[a:a + 0x35])
                assert rt[0x0E] == 0xA9 and rt[0x14] == 0xA9 and rt[0x16] == 0x00, f'{lang} week {w}: tile upload'
                t = D.lorom_pc(rt[0x15] << 16 | rt[0x0F] | rt[0x10] << 8)
                canon = rt[:0x0F] + b'\0\0' + rt[0x11:0x15] + b'\0' + rt[0x16:]
                assert routine in (None, canon) and tiles in (None, bytes(r[t:t + 0x1800])), f'{lang} week {w}: tiles'
                routine, tiles = canon, bytes(r[t:t + 0x1800])
                self.covered[(lang, w)] |= set(range(a, a + 0x35)) | set(range(t, t + 0x1800)) | set(range(tl, tl + 6))
            # the routine's STA $4301 (16-bit) also clears $4302, the source's low byte: page-align
            f, c = self.alloc(len(tiles) + 0xFF)
            pad = -c & 0xFF
            f, c = f + pad, c + pad
            self.out[f:f + len(tiles)] = tiles
            routine = routine[:0x0F] + (c & 0xFFFF).to_bytes(2, 'little') + routine[0x11:0x15] + bytes([c >> 16]) + routine[0x16:]
            uploads[li] = self.put(routine)
            self.report.append(f'{lang}: tiles ${c:06X} (upload ${uploads[li]:06X})')
        old = bytes.fromhex('a900708d1621')
        for o in (self.copies(TILES, None) if uploads else []):
            back = self.cpu_of(o + 6)
            self.gate(o, old, True, {li: (lambda a, rc=rc, back=back: (a.long(0x22, rc), a.long(0x5C, back))) for li, rc in uploads.items()},
                      lambda a, back=back: (a(old), a.long(0x5C, back)), kind='jml')
        # German also uploads them before the broadcast's JML $808971 at $A0:80D9 (each week's $A0)
        for lang in plangs:
            li = self.langs.index(lang)
            if li not in uploads:
                continue
            for w in self.W:
                r = patched(self.orig[w], self.P[lang][w])
                a = D.lorom_pc(BROADCAST_TILES)
                if bytes(r[a:a + 8]) != b'\x22' + bytes(r[D.lorom_pc(TILES) + 1:D.lorom_pc(TILES) + 4]) + b'\x5c\x71\x89\x80':
                    continue
                o = self.W[w].image_offset(a)
                # JML $808971 (the week's copy of $80); tools/msu.py's dub stores a flag before it
                k = bytes(self.out[o:o + 12]).find(b'\x5c\x71\x89')
                assert k in (0, 6), f'{lang} week {w}: $A0:80D9 holds {bytes(self.out[o:o + 12]).hex()}'
                o += k
                old = bytes(self.out[o:o + 4])
                self.gate(o, old, False,
                          {li: (lambda a, rc=uploads[li], old=old: (a.long(0x22, rc), a(old)))},
                          lambda a, old=old: a(old), kind='jml')
                self.covered[(lang, w)] |= set(range(a, a + 8))
        self.report.append(f'menus: {sites} data bank gates')

    def glyph_fix(self):
        """French: after the decompressor's fix-ups at $97:9000 (our base), the patch's $BD:9000
        writes a glyph into the decompressed sheet when it finds it there."""
        for li, lang in enumerate(self.langs):
            if lang != 'fr':
                continue
            routine = None
            for w in self.W:
                r = patched(self.orig[w], self.P[lang][w])
                a = D.lorom_pc(0x97901C)
                assert bytes(r[a:a + 6]) == bytes.fromhex('0a5c0090bd6b'), f'fr week {w}: $97:901C'
                b = D.lorom_pc(0xBD9000)
                code = bytes(r[b:b + 0xFD])
                assert routine in (None, code)
                routine = code
                self.covered[(lang, w)] |= set(range(a, a + 6)) | set(range(b, b + 0xFD))
            c = self.put(routine)                    # long addressing and in-routine branches only
            old = bytes.fromhex('afa3837ec945f0016b')
            for o in self.copies(GLYPH_FIX, None):
                nops = self.cpu_of(o + 9)                # $97:901E in this copy
                self.gate(o, old, False,
                          {li: (lambda a: (a.long(0xAF, 0x7E83A3), a(0xC9, 0x45, (BEQ, 'eq')), a.long(0x5C, c),
                                           a('eq:'), a.long(0x5C, nops)))},
                          lambda a: (a.long(0xAF, 0x7E83A3), a(0xC9, 0x45, (BEQ, 'eq0'), 0x6B, 'eq0:'), a.long(0x5C, nops)),
                          kind='jml')
            self.report.append(f'{lang}: glyph fix-up ${c:06X}')

    def subtitles(self):
        """Broadcast subtitles. Each card is a picture ($80 bytes: two rows of 32 tilemap cells at
        $B8:9000 + k x $80) chosen per quarter minute by the schedule at $B8:8500; a $150-byte tile
        block at $B8:8200 holds the letters and speaker portraits. French: the patch redraws the
        pictures in place and the tile block (the schedule stays). Spanish: our own wording
        (SUBS_ES), drawn with the English tile block. German: the patch's own pictures and
        schedule (its timing differs), and no tile block (its letters come with its BG3 tiles,
        BROADCAST_TILES). Japanese: none (the original broadcast had none, and the patch's kana
        take the letters' tiles): a schedule of blanks. Per week, copies of the pictures (and French's block, German's schedule)
        go in the slide area, and the DMAs get gates. The tile block's bank write
        (LDA #$B8 : STA $4304) points it at the copy (German: leaves before the DMA). The picture's
        STA $4302 (A = its address) moves the address by the copy's offset and runs the rest of
        the DMA's setup with the copy's bank (it can't read $4302 back), when it is among the
        pictures (not $E000, the blank one in some modes). German's schedule is read at both
        LDA $8500,X; with Timeless in, its own cards in the looping last minute are left out for
        files with the option (Timeless's index changes are the English schedule's)."""
        base = SUB_PICS & 0xFFFF
        langs = [l for l in self.langs if l in ('fr', 'es', 'de', 'ja')]
        if not langs:
            return
        cards = sub_cards() if 'es' in langs else {}
        pics, blocks, scheds = {}, {}, {}          # bytes -> address (weeks with the same share)
        per = {}                                   # week -> [(lang index, picture copy, end, block copy, schedule)]
        t = D.lorom_pc(SUB_SCHEDULE)
        words = lambda r: [int.from_bytes(r[t + 2 * i:t + 2 * i + 2], 'little') for i in range(SUB_ENTRIES)]
        for w in self.W:
            O = self.orig[w]
            vals = set(words(O.rom))
            end = max(v for v in vals if v != SUB_BLANK2) + 0x80
            assert all(v == SUB_BLANK2 or (base <= v < end and not (v - base) & 0x7F) for v in vals)
            p0, p1 = D.lorom_pc(SUB_PICS), D.lorom_pc(SUB_PICS) + (end - base)
            b0 = D.lorom_pc(SUB_BLOCK)
            for lang in langs:
                li = self.langs.index(lang)
                ch = {o for o in changes(self.P[lang][w], O) if snes(o) >> 16 == 0xB8}
                blk = sched = None
                lend = end
                if lang == 'fr':
                    r = patched(O, self.P[lang][w])
                    assert bytes(r[t:t + 2 * SUB_ENTRIES]) == bytes(O.rom[t:t + 2 * SUB_ENTRIES]), f'{lang} week {w}: schedule'
                    inside = {o for o in ch if p0 <= o < p1 or b0 <= o < b0 + SUB_BLOCK_SIZE}
                    assert ch == inside, f'{lang} week {w}: $B8 changes outside the pictures: ${snes(min(ch - inside)):06X}'
                    self.covered[(lang, w)] |= ch
                    pic, blk = bytes(r[p0:p1]), bytes(r[b0:b0 + SUB_BLOCK_SIZE])
                elif lang == 'de':
                    r = patched(O, self.P[lang][w])
                    dv = words(r)
                    lend = max(dv) + 0x80
                    assert all(base <= v < lend and not (v - base) & 0x7F for v in dv), f'{lang} week {w}: schedule'
                    q1 = p0 + (lend - base)
                    trig = D.lorom_pc(SUB_DMA_BLOCK) + 0x16          # the block's STA $420B, NOPs (the gate)
                    self.covered[(lang, w)] |= {o for o in ch if p0 <= o < q1 or t <= o < t + 2 * SUB_ENTRIES
                                                or trig <= o < trig + 3}
                    pic, sched = bytes(r[p0:q1]), bytes(r[t:t + 2 * SUB_ENTRIES])
                    last = [2 * k for k in range(SUB_ENTRIES - 4, SUB_ENTRIES) if dv[k] != base]
                    sched = (sched, last if self.opts else [])
                elif lang == 'ja':                       # none (the patch's kana tiles garble them)
                    pic, lend = bytes(O.rom[p0:p0 + 0x80]), base + 0x80
                    sched = (base.to_bytes(2, 'little') * SUB_ENTRIES, [])
                else:
                    assert not ch, f'{lang} week {w}: the patch changes $B8'
                    pic = b''.join(sub_card(cards, O.rom[o:o + 0x80]) if base + (o - p0) in vals
                                   else bytes(O.rom[o:o + 0x80]) for o in range(p0, p1, 0x80))
                if pic not in pics:
                    pics[pic] = self.put(pic)
                if blk is not None and blk not in blocks:
                    blocks[blk] = self.put(blk)
                sc = None
                if sched is not None:
                    if sched[0] not in scheds:
                        scheds[sched[0]] = self.put(sched[0])
                    sc = (scheds[sched[0]], sched[1])
                pc, bc = pics[pic], blocks.get(blk)
                assert (pc & 0xFFFF) + len(pic) <= 0x10000 and (bc is None or (bc & 0xFFFF) + SUB_BLOCK_SIZE <= 0x10000)
                per.setdefault(w, []).append((li, pc, lend, bc, sc))

        def read(a, sc, tag):                      # A = the schedule's word at X (16-bit A, X)
            if self.subs is not None:              # subtitles off (tools/looks.py): none
                s, bit = self.subs
                a.long(0x22, s); a(0x29, bit, 0x00, (BEQ, f'{tag}on'), 0xA9, base & 0xFF, base >> 8, (BRA, f'{tag}x'))
                a(f'{tag}on:')
            if sc is None:
                a(0xBD, 0x00, 0x85)                # LDA $8500,X
                return a(f'{tag}x:')
            at, last = sc
            if last:
                a(0x08, 0xE2, 0x20); a.long(0x22, self.opts); a(0x29, OP_TIMELESS, (BEQ, f'{tag}off'), 0x28)
                for k in last:
                    a(0xE0, k & 0xFF, k >> 8, (BNE, f'{tag}n{k}'), 0xA9, base & 0xFF, base >> 8, (BRA, f'{tag}x'), f'{tag}n{k}:')
                a((BRA, f'{tag}rd'), f'{tag}off:', 0x28, f'{tag}rd:')
            a.long(0xBF, at)
            a(f'{tag}x:')

        for w, sets in per.items():
            o = self.W[w].image_offset(D.lorom_pc(SUB_DMA_PIC))
            bank = self.out[o + 0x2C]                   # the LDA #$B8 at $80EB
            tail = bytes(self.out[o + 0x0C:o + 0x35])   # $80CC-$80F4: CMP #$9000 ... STA $420B
            assert bytes(self.out[o:o + 0x0C]) == SUB_DMA_HEAD and tail[0x1F:0x24] == bytes([0xA9, bank, 0x8D, 0x04, 0x43])
            back = self.cpu_of(o + 0x35)                # $80F5 (PLA ... RTL)
            tail = tail[:0x1F] + bytes([0x8E, 0x04, 0x43]) + b'\xea\xea' + tail[0x24:]   # STX $4304
            copy = (lambda li, pc, end, sc, bank=bank, tail=tail, back=back: lambda a: (   # the bank via the stack
                a(0xC9, base & 0xFF, base >> 8, (BCC, f'keep{li}'), 0xC9, end & 0xFF, end >> 8, (BCS, f'keep{li}'),
                  0x18, 0x69, (pc - base) & 0xFF, (pc - base) >> 8 & 0xFF, 0xF4, pc >> 16, pc >> 16, (BRA, f'go{li}'),
                  f'keep{li}:', 0xF4, bank, bank, f'go{li}:'),
                a(SUB_DMA_HEAD[:9]), read(a, sc, f'p{li}'), a(0xFA), a(tail), a.long(0x5C, back)))
            orig = lambda a, o=o: (a(SUB_DMA_HEAD[:6]), a.long(0x5C, self.cpu_of(o + 6)))
            self.gate(o, SUB_DMA_HEAD[:6], True, {li: copy(li, pc, end, sc) for li, pc, end, _, sc in sets}, orig, kind='jml')
            own = {li: (lambda a, li=li, sc=sc, back=self.cpu_of(o - 0x13): (read(a, sc, f's{li}'), a(0xC9, base & 0xFF, base >> 8),
                                                                  a.long(0x5C, back)))
                   for li, _, _, _, sc in sets if sc is not None}
            if own:                                     # $80A7: LDA $8500,X : CMP #$9000
                old = bytes([0xBD, 0x00, 0x85, 0xC9, base & 0xFF, base >> 8])
                orig = lambda a, back=self.cpu_of(o - 0x13): (a(old), a.long(0x5C, back))
                self.gate(o - 0x19, old, True, own, orig, kind='jml')
            o = self.W[w].image_offset(D.lorom_pc(SUB_DMA_BLOCK))
            assert self.out[o + 1] == bank and self.out[o + 0x16:o + 0x1A] == b'\x8d\x0b\x42\x60'
            own = {li: (lambda a, bc=bc: (a(0xC2, 0x20, 0xA9), a(bc & 0xFF, bc >> 8 & 0xFF),
                                          a(0x8D, 0x02, 0x43, 0xA9, 0x00, 0x00,     # A's high byte 0, as before
                                            0xE2, 0x20, 0xA9, bc >> 16, 0x8D, 0x04, 0x43, 0x6B)))
                   for li, _, _, bc, _ in sets if bc is not None}
            own.update({li: (lambda a, rts=self.cpu_of(o + 0x19): (a(0x68, 0x68, 0x68), a.long(0x5C, rts)))
                        for li, _, _, bc, sc in sets if sc is not None})      # German: no block (JSL's return dropped)
            if own:
                old = bytes([0xA9, bank, 0x8D, 0x04, 0x43])
                orig = lambda a, bank=bank: a(0xA9, bank, 0x8D, 0x04, 0x43, 0x6B)
                self.gate(o, old, False, own, orig)
        self.report.append(f'subtitles ({", ".join(langs)}): {len(pics)} picture sets '
                           f'({sum(map(len, pics)) // 1024} KB), {len(blocks)} tile blocks, {len(scheds)} schedules')

    @staticmethod
    def image_of(cpu):
        b = cpu >> 16
        return ((b & 0x7F) << 16 | cpu & 0xFFFF) if b >= 0x80 else (0x400000 + (b << 16) + (cpu & 0xFFFF))

    def files(self):
        """The file screens: the menu's footer and the continue screen's RESULTS (per-language
        copies of the $A4 and $A6 tilemaps, chosen at their copy loops), START, ERASE and the new-game
        names (gates over our menus' drawing), and, when the language changes on the OPTIONS page,
        the footer redrawn and START and ERASE put in the rows the page gives back when it closes."""
        import optionspage as OPG
        import newgame as NG
        import mascots as MC
        fnt = {**NG.font(), **{str(i): i + 1 for i in range(10)}}     # digits at $01-$0A
        maps = {}                                    # (lang index, copy) -> tilemap address
        # the continue screen's font ($A6:9000): A-Y as the menu's at $18-$29 but for its F ($17);
        # no D (Spanish needs it): the menu's D goes into a blank tile
        a6font = {c: v for c, v in fnt.items() if 0x18 <= v <= 0x29 or c.isdigit()}
        a6font.update({'F': 0x17, ':': 0x2A, '-': 0x2C})
        # every week's copy of that font: weeks 1-3 keep theirs at $A5:D000 when it differs
        # from week 4's (build_merged.BLOCKS rewrites the DMA set up at $A6:8328 in the week's
        # ROM; in the image a hook may stand there)
        fonts6 = []
        for W in self.W.values():
            c = D.lorom_pc(0xA68328)
            assert W.rom[c] == 0xA9 and W.rom[c + 1] == 0x18 and W.rom[c + 3] == 0xA2, f'lang: week {W.week}: $A6:8328'
            f = W.image_offset(D.lorom_pc(W.rom[c + 2] << 16 | W.rom[c + 4] | W.rom[c + 5] << 8))
            if f not in fonts6:
                fonts6.append(f)

        def blank6(lo, hi):                          # a tile blank in every copy
            return next(t for t in range(lo, hi + 1) if not any(any(self.out[f + 32 * t:f + 32 * t + 32]) for f in fonts6))

        def put6(t, glyph):
            for f in fonts6:
                self.out[f + 32 * t:f + 32 * t + 32] = glyph
        if any('D' in text for l in self.langs for k in (1, 2) for _, _, text in TILEMAP_TEXT.get(l, {}).get(k, [])):
            d = blank6(0x47, 0x5D)
            t4 = NG.MENU_BASE + 0x1000 + 32 * fnt['D']
            put6(d, bytes(self.out[t4:t4 + 32]))
            a6font['D'] = d
        fnt.update({':': 0x2A, '-': 0x2C})
        menu_font = NG.MENU_BASE + 0x1000

        def blank(t0, lo, hi):                       # the first blank tile in lo..hi of a font
            return next(t for t in range(lo, hi + 1) if not any(self.out[t0 + 32 * t:t0 + 32 * t + 32]))
        for lang, by in TILEMAP_TILES.items():       # the patches' letters our fonts lack
            if lang not in self.langs:
                continue
            O, r = self.orig[4], patched(self.orig[4], self.P[lang][4])
            for k, tiles in by.items():
                font, t0, src = (fnt, menu_font, MENU_FONT) if k == 0 else (a6font, None, FILE_FONT)
                for tile, ch in tiles.items():
                    if ch == ' ' or ch in font:
                        continue
                    so = D.lorom_pc(src) + 32 * tile
                    glyph = bytes(r[so:so + 32])
                    assert glyph != bytes(O.rom[so:so + 32])
                    for w in self.W:                 # the same in every week, and handled
                        assert bytes(patched(self.orig[w], self.P[lang][w])[so:so + 32]) == glyph
                        self.covered[(lang, w)] |= set(range(so, so + 32))
                    if k == 0:
                        t = blank(t0, 0x3D, 0x5D)
                        for base in NG.MENU_BASES:   # every copy of the menu bank (the same tiles)
                            f0 = base + 0x1000
                            self.out[f0 + 32 * t:f0 + 32 * t + 32] = glyph
                    else:
                        t = blank6(0x47, 0x5D)
                        put6(t, glyph)
                    font[ch] = t
        for k, (loop, src) in enumerate(TILEMAP_COPIES):
            o = self.image_of(loop)
            body = bytes.fromhex('c230a20008bf') + (src & 0xFFFFFF).to_bytes(3, 'little') + bytes.fromhex('9f00007fcacae00000d0f1')
            assert bytes(self.out[o:o + len(body)]) == body, f'lang: tilemap copy ${loop:06X}'
            so = self.image_of(src)
            image = bytes(self.out[so:so + 0x802])
            variants = {}
            for li, lang in enumerate(self.langs):
                maps[(li, k)] = src
                if lang not in PATCH_MENUS and k not in TILEMAP_TEXT.get(lang, {}):
                    continue
                t = bytearray(image)
                for w in (self.W if lang in PATCH_MENUS else []):
                    O = self.orig[w]
                    r = patched(O, self.P[lang][w])
                    b = D.lorom_pc(src)
                    ch = {x for x in changes(self.P[lang][w], O) if b <= x < b + 0x802}
                    self.covered[(lang, w)] |= ch
                    for x in ch:
                        t[x - b] = r[x]
                own = TILEMAP_TILES.get(lang, {}).get(k, {})
                font = fnt if k == 0 else a6font
                for i in range(0, 0x802, 2):         # the patch's own tiles: ours
                    if t[i] in own and t[i] != image[i]:
                        t[i] = font[own[t[i]]] if own[t[i]] != ' ' else 0
                for row, col, text in TILEMAP_TEXT.get(lang, {}).get(k, []):     # last: over the patch's
                    for x, ch in enumerate(text):
                        t[row * 64 + (col + x) * 2] = font[ch] if ch != ' ' else 0
                c = maps[(li, k)] = self.put(bytes(t))
                assert (c & 0xFFFF) + 0x802 <= 0x10000
                variants[li] = (lambda a, c=c, o=o: (a(body[2:5], 0xBF), a(c & 0xFF, c >> 8 & 0xFF, c >> 16),
                                                     a(body[9:]), a.long(0x5C, self.cpu_of(o + len(body)))))
            if variants:                             # after the REP #$30 (A's width before it is unknown)
                self.gate(o + 2, body[2:], True, variants,
                          lambda a, o=o: (a(body[2:]), a.long(0x5C, self.cpu_of(o + len(body)))), kind='jml')

        # START and ERASE
        draws = []                                   # (cells, {lang index: tiles})
        for site, base in [(st, b) for b in NG.MENU_BASES for st in MENU_DRAWS]:
            o = base + (site - 0xA48000)
            old = bytes(self.out[o:o + 48])
            assert all(old[6 * k] == 0xA9 and old[6 * k + 2] == 0x8F for k in range(8)), f'lang: ${site:06X}'
            cells = [int.from_bytes(old[6 * k + 3:6 * k + 6], 'little') for k in range(8)]
            words = {li: bytes(old[6 * k + 1] for k in range(8)) for li in range(len(self.langs))}
            for li, lang in enumerate(self.langs):
                if lang in MENU_WORDS:
                    words[li] = bytes(fnt[ch] if ch != ' ' else 0 for ch in MENU_WORDS[lang][0][MENU_DRAWS.index(site)].ljust(8))
            if base == NG.MENU_BASE:
                draws.append((cells, words))
            def draw(li, cells=cells, words=words, o=o):
                def f(a):
                    for k in range(8):
                        a(0xA9, words[li][k]); a.long(0x8F, cells[k])
                    a.long(0x5C, self.cpu_of(o + 48))
                return f
            self.gate(o, old, False, {li: draw(li) for li in words if li and words[li] != words[0]}, draw(0), kind='jml')

        # the change: the footer from the language's tilemap; ERASE in the page's saved rows
        assert self.change is not None
        back = OPG.BACKUP - OPG.PAGE_ROWS[0] * 64        # + a cell's offset in the tilemap
        def change(org):
            a = Asm(org)
            a(0x08, 0xE2, 0x30); a.long(0x22, self.read)
            for li in range(len(self.langs)):
                a(0xC9, li, (BEQ, f'y{li}'), (JMP, f'n{li}'), f'y{li}:')
                a(0xC2, 0x30, 0xA2, 0x7E, 0x00)
                src = maps[(li, 0)] + FOOTER_ROWS[0] * 64
                a(f'f{li}:', 0xBF, src & 0xFF, src >> 8 & 0xFF, src >> 16); a.long(0x9F, 0x7F0000 + FOOTER_ROWS[0] * 64)
                a(0xCA, 0xCA, (BPL, f'f{li}'), 0xE2, 0x30)
                for cells, words in draws:
                    for k in range(8):
                        a(0xA9, words[li][k]); a.long(0x8F, back + (cells[k] & 0xFFFF))
                a(0x28, 0x6B, f'n{li}:')
            a(0x28, 0x6B)
            return a.done()
        co = self.image_of(self.change)
        assert bytes(self.out[co:co + 4]) == b'\x6b\xea\xea\xea'
        self.out[co:co + 4] = b'\x5c' + self.put_code(change).to_bytes(3, 'little')
        assert all((c & 0xFFFF) >> 6 in OPG.PAGE_ROWS for cells, _ in draws for c in cells)

        # the new-game names: the draw routine's name loop, per language with a row of marks below
        d = MC.DRAW
        do = self.image_of(d['draw'])
        head = b'\xbf' + d['name_at'].to_bytes(3, 'little') + b'\xaa'
        i = bytes(self.out[do:do + 512]).find(head)
        assert i > 0
        o = do + i
        loop = bytes(self.out[o + 5:o + 5 + 8 * MC.NAME_LEN])
        row_cells = [int.from_bytes(loop[8 * k + 5:8 * k + 8], 'little') for k in range(MC.NAME_LEN)]
        assert all(loop[8 * k] == 0xBF and loop[8 * k + 4] == 0x8F for k in range(MC.NAME_LEN))
        n = len(MC.CHARS)
        def names_for(lang):
            mid, below = bytearray(), bytearray()
            for ci, (name, _, _) in enumerate(MC.CHARS):
                t = OPG.name_tiles(MENU_WORDS.get(lang, ('', {}))[1].get(ci, name), fnt)
                mid += bytes(t[8:8 + MC.NAME_LEN]); below += bytes(t[16:16 + MC.NAME_LEN])
                assert not any(t[:8]) and not any(t[8 + MC.NAME_LEN:16])
            return bytes(mid), bytes(below)
        def draw_names(lang):
            mid, below = names_for(lang)
            tm, tb = self.put(mid), self.put(below)
            def f(a):
                a(head)
                for k in range(MC.NAME_LEN):
                    a.long(0xBF, tm + k); a.long(0x8F, row_cells[k])
                    a.long(0xBF, tb + k); a.long(0x8F, row_cells[k] + 64)
                a.long(0x5C, self.cpu_of(o + 5 + len(loop)))
            return f
        variants = {li: draw_names(lang) for li, lang in enumerate(self.langs) if lang in MENU_WORDS}
        self.gate(o, head + loop, False, variants, draw_names('en'), kind='jml')

        # the patch's own drawing of these (and its tiles: our font has a Q) is not used
        for lang in MENU_WORDS:
            for w in self.W:
                O = self.orig[w]
                self.covered[(lang, w)] |= {x for x in changes(self.P[lang][w], O) if snes(x) >> 16 == 0xA4}
        self.report.append('file screens: ' + ', '.join(f'{self.langs[li]} {k}: ${c:06X}' for (li, k), c in sorted(maps.items())
                                                        if c != TILEMAP_COPIES[k][1]))

    def check(self):
        """Every byte each language changes is handled (or a known base difference)."""
        for li, lang in enumerate(self.langs):
            if lang == 'en':
                continue
            for w in self.W:
                ch = changes(self.P[lang][w], self.orig[w])
                left = [o for o in ch if o < 0x200000 and o not in self.covered[(lang, w)]]
                if left:
                    rs = runs(left)
                    if os.environ.get('LANG_REPORT'):
                        for s, e in rs:
                            print(f'lang: {lang} week {w}: not handled ${snes(s):06X}+{e - s + 1} ({self.orig[w].kind(s)})')
                        continue
                    raise SystemExit(f'lang: {lang} week {w}: {len(left)} changed bytes not handled: ' +
                                     ' '.join(f'${snes(s):06X}+{e - s + 1}' for s, e in rs[:12]))


def install(out, weeks, alloc, read_lang, langs, change=None, read_opts=None, root=ROOT_DIR, itemfix_opts=None,
            subs=None, chained=()):
    """langs: the OPTIONS page's language codes (English first). read_opts: the file options'
    reader, when Timeless is in (German's own last-minute subtitles). subs: (settings routine,
    bit), the subtitles-off setting, checked where the language copies read the schedule.
    chained: sword.CHAINED, the messages to show in our wording (CHAINED_TEXT) under their checks.
    Returns report lines."""
    P = load(root)
    I = Install(out, weeks, P, langs, alloc, read_lang, change, read_opts, itemfix_opts, subs, chained)
    I.text()
    I.font()
    I.items()
    I.sheets()
    I.glyph_fix()
    I.renderer()
    I.menus()
    I.subtitles()
    I.files()
    I.drops()
    I.check()
    return I.report


if __name__ == '__main__':
    langs = load()
    weeks = [Week(w) for w in (1, 2, 3, 4)]
    print('\n'.join(inventory(langs, weeks)))
