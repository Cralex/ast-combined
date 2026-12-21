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
from weekswitch import Asm, BCC, BCS, BEQ, BNE, JMP

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANGS = {
    'es': ('ast_trans_esp.zip', 'BS Zelda AST S{w}.ips'),
    'fr': ('ast_trans_fr.zip', 'Version originale/Semaine_{w}.ips'),
    'de': ('ger_translation_v2.zip', 'Zelda AST_German_Intro_Subline_Woche{w}.ips'),
    'ja': ('ast_restore_japa.zip', 'ast_restore_japa/japa_w{w}.ips'),
}
NAMES = {'es': 'Spanish', 'fr': 'French', 'de': 'German', 'ja': 'Japanese'}
HEADER = 0x200
SUPPORTED = ['es']                 # languages install() handles so far (the OPTIONS page lists these)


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
ITEM_NAMES = 0x8AC4A5               # week 1: LDA $8DE02E,X : STA $00 : LDA #$00A3 : STA $02
ITEM_TABLE, ITEM_COUNT = 0x8DE02E, 33
ITEM_BANK = 0xA38000
SHEET_DONE = 0x8E9800             # the decompressor, reading [$C8]
SHEET_READS = ((0x8E97F1, 0x00), (0x8E97D4, 0x73))   # table reads: Y + the second = the sheet


def patched(W, P):
    """The week's original ROM with the language patch."""
    r = bytearray(W.rom)
    for o, v in P.items():
        if o < len(r):
            r[o] = v
    return r


def messages(rom):
    """[message bytes] of a week's dialogue bank (the standard layout, tools/text.py)."""
    import text as TX
    b = D.lorom_pc(TEXT_BANK)
    bank = bytes(rom[b:b + 0x8000])
    fe = bytes(rom[D.lorom_pc(FE_TABLE):D.lorom_pc(FE_TABLE) + 0x101])
    starts = TX.messages(bank, fe)
    assert starts, 'text walk'
    return [bank[starts[i]:starts[i + 1]] for i in range(len(starts) - 1)]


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
    def __init__(self, out, weeks, patches, langs, alloc, read_lang):
        self.out, self.alloc, self.read = out, alloc, read_lang
        self.W = {W.week: W for W in weeks}
        self.langs = langs                          # codes in OPTIONS order, English first
        self.P = patches
        self.orig = {W.week: Week(W.week) for W in weeks}
        self.report = []
        self.covered = defaultdict(set)             # (lang, week) -> pcs handled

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

    def gate(self, at, old, m16, variants, default):
        """JSL gate over the bytes old at image offset at: dispatch on the language."""

        def make(org):
            a = Asm(org)
            a(0x08, 0x48, 0xE2, 0x20); a.long(0x22, self.read)
            self.dispatch(a, variants, default, m16)
            return a.done()
        assert bytes(self.out[at:at + len(old)]) == old, f'lang: {at:06X} holds {bytes(self.out[at:at + len(old)]).hex()}'
        g = self.put_code(make)
        self.out[at:at + len(old)] = b'\x22' + g.to_bytes(3, 'little') + b'\xea' * (len(old) - 4)
        self.report.append(f'gate ${self.cpu_of(at):06X} -> ${g:06X}')
        return g

    # -- text ---------------------------------------------------------------------------------
    def text(self):
        tables = {}                                  # (lang index, week) -> table address
        bodies, placed = {}, {}
        for li, lang in enumerate(self.langs):
            if lang == 'en':
                continue
            for w, W in self.W.items():
                en = messages(self.orig[w].rom)
                tr = messages(patched(self.orig[w], self.P[lang][w]))
                assert len(tr) == len(en), f'{lang} week {w}: {len(tr)} messages, not {len(en)}'
                ptrs = b''
                for body in tr:
                    if body not in bodies:
                        bodies[body] = self.put(body)
                    ptrs += bodies[body].to_bytes(3, 'little')
                if ptrs not in placed:
                    placed[ptrs] = self.put(ptrs)
                tables[(li, w)] = placed[ptrs]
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
                    a(0xC2, 0x30); a.long(0xAF, 0x7E0000 | MESSAGE_ID)
                    a(0xC9, count & 0xFF, count >> 8, (BCC, f'ok{li}_{w}'), (JMP, 'out'))
                    a(f'ok{li}_{w}:', 0x0A, 0x18); a.long(0x6F, 0x7E0000 | MESSAGE_ID); a(0xAA)   # X = message * 3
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
        self.report.append(f'text: {len(bodies)} messages ({sum(map(len, bodies)) // 1024} KB), '
                           f'{len(set(tables.values()))} pointer tables; renderer hooks ' + ', '.join(n))

    # -- the dialogue font --------------------------------------------------------------------
    def font(self):
        base = {}
        p = D.lorom_pc(FONT[0])
        for li, lang in enumerate(self.langs):
            if lang == 'en':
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

    # -- week 1's item names ------------------------------------------------------------------
    def items(self):
        if 1 not in self.W:
            return
        W1 = self.W[1]
        en_ptrs, en_str = item_names(self.orig[1].rom)
        var = {}
        for li, lang in enumerate(self.langs):
            if lang == 'en':
                continue
            r = patched(self.orig[1], self.P[lang][1])
            ptrs, strs = item_names(r)
            t, b = D.lorom_pc(ITEM_TABLE), D.lorom_pc(ITEM_BANK)
            for w in self.W:
                self.covered[(lang, w)] |= set(range(b, b + 0x1000))     # read in week 1 only
            self.covered[(lang, 1)] |= set(range(t, t + 2 * ITEM_COUNT))
            if (ptrs, strs) == (en_ptrs, en_str):
                continue
            c = self.put(strs)
            table = b''.join(((c & 0xFFFF) + p - 0x8000).to_bytes(2, 'little') for p in ptrs)
            assert (c & 0xFFFF) + len(strs) <= 0x10000
            var[li] = (self.put(table), c >> 16)
        if not var:
            return
        o = W1.image_offset(D.lorom_pc(ITEM_NAMES))
        old = bytes(self.out[o:o + 11])
        assert old[0] == 0xBF and old[4:7] == b'\x85\x00\xa9' and old[8:] == b'\x00\x85\x02', f'item names: {old.hex()}'
        self.gate(o, old, True,
                  {li: (lambda a, t=t, bank=bank: (a.long(0xBF, t), a(0x85, 0x00, 0xA9, bank, 0x00, 0x85, 0x02, 0x6B))) for li, (t, bank) in var.items()},
                  lambda a: a(old, 0x6B))
        self.report.append('item names (week 1): ' + ', '.join(self.langs[li] for li in var))

    # -- graphics sheets ----------------------------------------------------------------------
    def sheets(self):
        streams = {}
        per = defaultdict(dict)                      # (lang index, week) -> {sheet: address}
        for li, lang in enumerate(self.langs):
            if lang == 'en':
                continue
            for w in self.W:
                O = self.orig[w]
                r = patched(O, self.P[lang][w])
                en = {i: (p, n) for i, a, p, n in G.sheets(O.rom) if p is not None}
                for i, a, p, n in G.sheets(r):
                    if p is None:
                        continue
                    d, e = G.sheet_data(r, i, p, n), G.sheet_data(O.rom, i, *en[i])
                    self.covered[(lang, w)] |= set(range(p, p + len(d))) | set(range(en[i][0], en[i][0] + len(e)))
                    if d == e:
                        continue
                    assert i not in G.RAW, f'{lang}: raw sheet {i:02X}'
                    if d not in streams:
                        streams[d] = self.put(d)
                    per[(li, w)][i] = streams[d]
        if not per:
            return
        n = 0
        for read, base in SHEET_READS:
            for o, wk in self.copies(read, None).items():
                done_cpu = self.cpu_of(o + (SHEET_DONE - read))

                def make(org, old, done_cpu=done_cpu, base=base):
                    a = Asm(org)
                    a(0x08, 0x48); a.long(0x22, self.read); a(0xC9, 0x00, (BNE, 'tr'), (JMP, 'old'), 'tr:')
                    for li in sorted({li for li, _ in per}):
                        a(0xC9, li, (BEQ, f'y{li}'), (JMP, f'n{li}'), f'y{li}:')
                        for (l2, w), m in per.items():
                            if l2 != li:
                                continue
                            a.long(0xAF, WEEK); a(0xC9, w, (BEQ, f'yw{li}_{w}'), (JMP, f'nw{li}_{w}'), f'yw{li}_{w}:')
                            for i, c in sorted(m.items()):
                                if not 0 <= i - base < 0x100:
                                    continue
                                a(0xC0, i - base, (BNE, f's{li}_{w}_{i}'), 0x68, 0x28)
                                a(0xA9, c >> 16, 0x85, 0xCA, 0xA9, c >> 8 & 0xFF, 0x85, 0xC9, 0xA9, c & 0xFF, 0x85, 0xC8)
                                a.long(0x5C, done_cpu); a(f's{li}_{w}_{i}:')
                            a((JMP, 'old'), f'nw{li}_{w}:')
                        a((JMP, 'old'), f'n{li}:')
                    a('old:', 0x68, 0x28); a.long(0x5C, old)
                    return a.done()
                assert self.out[o] == 0x5C, f'sheet read at {o:06X} is not a hook'
                old = int.from_bytes(self.out[o + 1:o + 4], 'little')
                g = self.put_code(lambda org: make(org, old))
                self.report.append(f'sheet hook ${self.cpu_of(o):06X} -> ${g:06X} (was ${old:06X})')
                self.out[o + 1:o + 4] = g.to_bytes(3, 'little')
                n += 1
        self.report.append(f'sheets: {len(streams)} streams; ' + '; '.join(
            f'{self.langs[li]} week {w}: ' + ' '.join(f'{i:02X}' for i in sorted(m)) for (li, w), m in per.items()) + f'; {n} hooks')

    @staticmethod
    def cpu_of(o):
        return ((0x80 | o >> 16) if o < 0x400000 else ((o - 0x400000) >> 16)) << 16 | (o & 0xFFFF)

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
                    raise SystemExit(f'lang: {lang} week {w}: {len(left)} changed bytes not handled: ' +
                                     ' '.join(f'${snes(s):06X}+{e - s + 1}' for s, e in rs[:12]))


def install(out, weeks, alloc, read_lang, langs, root=ROOT_DIR):
    """langs: the OPTIONS page's language codes (English first). Returns report lines."""
    P = load(root)
    I = Install(out, weeks, P, langs, alloc, read_lang)
    I.text()
    I.font()
    I.items()
    I.sheets()
    I.check()
    return I.report


if __name__ == '__main__':
    langs = load()
    weeks = [Week(w) for w in (1, 2, 3, 4)]
    print('\n'.join(inventory(langs, weeks)))
