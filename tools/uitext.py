"""Our own menu words in each language: the file menu's OPTIONS item, the OPTIONS page
(tools/optionspage.py) and the new-game page (tools/newgame.py). Our wording (unofficial), in
the menu font: A-Z, '-', and Ä Ö Ü (tools/newgame.py's glyphs); no other accents. Japanese uses
the English words, like its file menu (the menu font has no kana).

Keys are the English words; a language without a word falls back to English.
"""
ON_OFF = {'en': ('ON', 'OFF'), 'es': ('SI', 'NO'), 'fr': ('OUI', 'NON'), 'de': ('AN', 'AUS')}
WORDS = {
    'es': {'OPTIONS': 'OPCIONES', 'LANGUAGE': 'IDIOMA', 'SUBTITLES': 'SUBTITULOS',
           'FIELD MUSIC': 'MUSICA CAMPO', 'GRAB ITEMS': 'TOMAR OBJETOS', 'SMASH POTS': 'ROMPER JARRAS',
           'HURRICANE': 'GIRO HURACAN', 'LAMP BURNS': 'LAMPARA QUEMA', 'MAPLE': 'MAPLE',
           'GREEN AGINAH': 'AGINAH VERDE', 'BACK': 'VOLVER',
           'MASTER QUEST': 'MASTER QUEST', 'STRONGER BOSSES': 'JEFES DIFICILES', 'TIMELESS': 'SIN LIMITE',
           'EXTRA ITEMS': 'OBJETOS EXTRA', 'MAGIC UPGRADE': 'MEJORA DE MAGIA', 'START': 'JUGAR'},
    'fr': {'OPTIONS': 'OPTIONS', 'LANGUAGE': 'LANGUE', 'SUBTITLES': 'SOUS-TITRES',
           'FIELD MUSIC': 'MUSIQUE PLAINE', 'GRAB ITEMS': 'SAISIR OBJETS', 'SMASH POTS': 'BRISER JARRES',
           'HURRICANE': 'OURAGAN', 'LAMP BURNS': 'LAMPE BRULE', 'MAPLE': 'MAPLE',
           'GREEN AGINAH': 'AGINAH VERT', 'BACK': 'RETOUR',
           'MASTER QUEST': 'MASTER QUEST', 'STRONGER BOSSES': 'BOSS PLUS FORTS', 'TIMELESS': 'SANS LIMITE',
           'EXTRA ITEMS': 'OBJETS EXTRA', 'MAGIC UPGRADE': 'MAGIE AMELIOREE', 'START': 'JOUER'},
    'de': {'OPTIONS': 'OPTIONEN', 'LANGUAGE': 'SPRACHE', 'SUBTITLES': 'UNTERTITEL',
           'FIELD MUSIC': 'OBERWELTMUSIK', 'GRAB ITEMS': 'ITEMS GREIFEN', 'SMASH POTS': 'KRÜGE BRECHEN',
           'HURRICANE': 'WIRBELSTURM', 'LAMP BURNS': 'LAMPE BRENNT', 'MAPLE': 'MAPLE',
           'GREEN AGINAH': 'GRÜNER AGINAH', 'BACK': 'ZURÜCK',
           'MASTER QUEST': 'MASTER QUEST', 'STRONGER BOSSES': 'STÄRKERE BOSSE', 'TIMELESS': 'ZEITLOS',
           'EXTRA ITEMS': 'EXTRA-ITEMS', 'MAGIC UPGRADE': 'MAGIE-UPGRADE', 'START': 'START'},
}


def word(lang, en):
    return WORDS.get(lang, {}).get(en, en)


def on_off(lang):
    return ON_OFF.get(lang, ON_OFF['en'])


def tiles(s, fnt, width):
    """A word as menu tiles, padded with blanks to width."""
    assert len(s) <= width, s
    return bytes(fnt[c] if c != ' ' else 0 for c in s.ljust(width))


def table(langs, fnt, parts):
    """parts: [(English word, width)]. Returns (data, offsets): one block per distinct language
    content, offsets[i] = language i's block (2 bytes each, little-endian)."""
    blocks, offs, data = {}, b'', b''
    for lang in langs:
        b = b''.join(tiles(word(lang, en) if en not in ('ON', 'OFF') else on_off(lang)[en == 'OFF'], fnt, w)
                     for en, w in parts)
        if b not in blocks:
            blocks[b] = len(data)
            data += b
        offs += blocks[b].to_bytes(2, 'little')
    return data, offs
