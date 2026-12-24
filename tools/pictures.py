"""Picture build options: one language's pictures in an image (docs/merge-plan.md 5an).

The translations (tools/lang.py) are switchable at will, but their pictures are too big to keep
next to the English ones. A picture build puts one language's pictures in place of the English
ones instead: the builder lays them over the original ROMs as it reads them (Week), so the
slide packing, sharing and placement treat them as the week's own bytes.

  fr, de   the intro and ending slideshows (banks $40-$7F), the end-of-week screens ($B2-$B7,
           with German's change to week 4's loading code there) and the title screen's week
           card ($A5, $A8, $B1: lang.DEFERRED; German's $A8 code too)
  ja-conn, ja-darkshade
           a Japanese title screen from the kanji restore (ast_restore_japa.zip): Conn's (the
           early official one, still) or Darkshade's (a recreation of the final one, animated).
           Only their title banks ($A5, $A8, $A9, $B0, $B1); the rest of Conn's file is the
           kanji restore itself, which lang.py has.

A picture build also starts a fresh cartridge in that language (optionspage.read_stub's
default); the language stays switchable on the OPTIONS page.
"""
import zipfile

import dis65816 as D
import lang as L

CHOICES = ('fr', 'de', 'ja-conn', 'ja-darkshade')
TITLES = {
    'ja-conn': 'ast_restore_japa/japaTitleScreen_Conn/japa_w{w}_title.ips',
    'ja-darkshade': 'ast_restore_japa/japaTitleScreen_Darkshade/JP_bszelda_ast{w}.ips',
}
TITLE_BANKS = (0xA5, 0xA8, 0xA9, 0xB0, 0xB1)
# code an overlay replaces whole: (address, length). The logs describe the original's
# instructions there, so mark_code marks it afresh. Conn's title routine (source/intro_japa.asm
# in the zip) is straight-line code with its subroutines after it, and its register sizes
# follow its REP/SEP alone (it starts 8-bit; XCE and PLP there don't change them for what follows)
RETRACE = {'ja-conn': [(0xA88690, 0x247)]}


class Overlay:

    def __init__(self, choice, root=L.ROOT_DIR):
        assert choice in CHOICES, choice
        self.choice = choice
        self.lang = choice.split('-')[0]         # the language a fresh cartridge starts in
        self.root = root
        if choice in TITLES:
            with zipfile.ZipFile(f'{root}/patches/{L.LANGS["ja"][0]}') as f:
                kanji = {w: L.ips(f.read(L.LANGS['ja'][1].format(w=w))) for w in (1, 2, 3, 4)}
                self.P = {}
                for w in (1, 2, 3, 4):
                    t = L.ips(f.read(TITLES[choice].format(w=w)))
                    self.P[w] = {o: b for o, b in t.items()
                                 if D.lorom_snes(o) >> 16 in TITLE_BANKS and kanji[w].get(o) != b}
        else:
            self.P = L.load(root)[choice]

    def mark_code(self, rom, cdl):
        """Mark the code the overlay replaces whole (RETRACE) in cdl, walking it linearly."""
        for a, n in RETRACE.get(self.choice, []):
            o = D.lorom_pc(a)
            pc, fl = o, D.MF | D.XF
            while pc < o + n:
                op, m, mode, length, operand = D.decode(rom, pc, fl)
                cdl[pc:pc + length] = bytes([D.CODE | fl]) * length
                if m == 'REP':
                    fl &= ~(operand & (D.MF | D.XF))
                elif m == 'SEP':
                    fl |= operand & (D.MF | D.XF)
                pc += length
            assert pc == o + n, f'{self.choice}: the code at ${a:06X} ends at ${D.lorom_snes(pc):06X}'

    def picks(self, week, rom):
        """{offset: byte} of the week's picture changes, for rom (the original, LoROM)."""
        P = self.P[week]
        W = L.Week(week, self.root)
        deferred = L.DEFERRED.get(self.choice, [])
        out = {}
        for o, b in P.items():
            if o >= len(rom) or rom[o] == b:
                continue
            a = D.lorom_snes(o)
            if o >= 0x200000:
                if (o & 0x7FFF) >= 0x7000 and rom[(o & ~0x7FFF) + 0x7000:(o & ~0x7FFF) + 0x7003] == b'\x78\x18\xfb':
                    continue                 # slide programs: German's JML moves with its $9C (dropped there)
                out[o] = b
            elif self.choice in TITLES or any(s <= a < s + n for s, n in deferred):
                out[o] = b
            elif W.kind(o) == 'end screen' or (0xB2 <= a >> 16 <= 0xB7 and W.kind(o) == 'code'):
                out[o] = b                   # German week 4's screen loads its pictures its own way ($B2:810C)
        return out

    def apply(self, week, rom):
        rom = bytearray(rom)
        for o, b in self.picks(week, rom).items():
            rom[o] = b
        return bytes(rom)


    def check(self, out, weeks):
        """Every picture byte outside the slideshows where its week reads it in the image
        (weeks: the builder's Weeks; the slideshows are checked by slides.check). Returns
        (bytes checked, mismatches as (week, SNES address, byte, expected))."""
        n, bad = 0, []
        for W in weeks:
            en = D.load(f'{self.root}/bszelda_ast{W.week}.smc', [])[0]
            code = [(D.lorom_pc(a), n) for a, n in RETRACE.get(self.choice, [])]
            for o, b in self.picks(W.week, en).items():
                # code replaced whole: the builder relocates its operands and hooks it like
                # any code (Conn's PLB and closing JML), so its bytes legitimately differ
                if o >= 0x200000 or any(c <= o < c + n for c, n in code):
                    continue
                n += 1
                if out[W.image_offset(o)] != b:
                    bad.append((W.week, D.lorom_snes(o), out[W.image_offset(o)], b))
        return n, bad
