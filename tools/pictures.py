"""Picture build options: one language's pictures in an image (docs/merge-plan.md 5an).

The translations (tools/lang.py) are switchable at will, but their pictures are too big to keep
next to the English ones. A picture build puts one language's pictures in place of the English
ones instead: the builder lays them over the original ROMs as it reads them (Week), so the
slide packing, sharing and placement treat them as the week's own bytes.

  fr, de   the intro and ending slideshows (banks $40-$7F), the end-of-week screens ($B2-$B7,
           with German's change to week 4's loading code there) and the title screen's week
           card ($A5, $A8, $B1: lang.DEFERRED; German's $A8 code too)

A picture build also starts a fresh cartridge in that language (optionspage.read_stub's
default); the language stays switchable on the OPTIONS page.
"""
import dis65816 as D
import lang as L

CHOICES = ('fr', 'de')


class Overlay:
    def __init__(self, choice, root=L.ROOT_DIR):
        assert choice in CHOICES, choice
        self.choice = choice
        self.P = L.load(root)[choice]
        self.root = root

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
            elif any(s <= a < s + n for s, n in deferred):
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
        (bytes checked, mismatches as (week, SNES address))."""
        n, bad = 0, []
        for W in weeks:
            en = D.load(f'{self.root}/bszelda_ast{W.week}.smc', [])[0]
            for o, b in self.picks(W.week, en).items():
                if o >= 0x200000:
                    continue
                n += 1
                if out[W.image_offset(o)] != b:
                    bad.append((W.week, D.lorom_snes(o)))
        return n, bad
