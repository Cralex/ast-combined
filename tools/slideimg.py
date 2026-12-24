"""Slide pictures as pixels (tools/pictures.py): render a slide's 8bpp tiles and tilemap to
indexed pixels, and encode pixels back to tiles and a tilemap.

A slide (tools/slides.py): 896 8bpp tiles at VRAM byte $2000 (the character base), a tilemap of
$900 bytes at VRAM 0 (32 entries a row), the palette after it."""

from collections import Counter

ROWS, COLS = 36, 32          # the $900-byte tilemap
FIRST = 0                    # tile number of the slide's first tile (character base at VRAM byte $2000)


def tile_pixels(t):
    """64 bytes of an 8bpp SNES tile -> 64 colour indices, row by row."""
    px = []
    for y in range(8):
        for x in range(8):
            bit = 7 - x
            v = 0
            for p in range(8):
                byte = t[(p >> 1) * 16 + y * 2 + (p & 1)]
                v |= (byte >> bit & 1) << p
            px.append(v)
    return px


def tile_bytes(px):
    t = bytearray(64)
    for y in range(8):
        for x in range(8):
            v = px[y * 8 + x]
            for p in range(8):
                if v >> p & 1:
                    t[(p >> 1) * 16 + y * 2 + (p & 1)] |= 0x80 >> x
    return bytes(t)


def render(tiles, block):
    """tiles: 896 x 64 bytes; block: the $C00-byte tilemap block. -> (pixels as a list of
    rows, palette as 256 BGR words, tilemap entries)."""
    cache = {}
    img = [[0] * (COLS * 8) for _ in range(ROWS * 8)]
    ents = [block[2 * i] | block[2 * i + 1] << 8 for i in range(ROWS * COLS)]
    for i, e in enumerate(ents):
        n = (e & 0x3FF) - FIRST
        if not 0 <= n < len(tiles):
            continue
        if n not in cache:
            cache[n] = tile_pixels(tiles[n])
        px = cache[n]
        hf, vf = e >> 14 & 1, e >> 15 & 1
        r0, c0 = (i // COLS) * 8, (i % COLS) * 8
        for y in range(8):
            sy = 7 - y if vf else y
            row = img[r0 + y]
            for x in range(8):
                row[c0 + x] = px[sy * 8 + (7 - x if hf else x)]
    pal = [block[0x900 + 2 * i] | block[0x901 + 2 * i] << 8 for i in range(256)]
    return img, pal, ents


def png(path, img, pal):
    """Write indexed pixels with a BGR555 palette as an RGB PNG."""
    import struct, zlib
    h, w = len(img), len(img[0])
    raw = bytearray()
    for row in img:
        raw.append(0)
        for v in row:
            c = pal[v]
            raw += bytes(((c & 31) * 255 // 31, (c >> 5 & 31) * 255 // 31, (c >> 10 & 31) * 255 // 31))
    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xFFFFFFFF)
    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(bytes(raw))) + chunk(b'IEND', b''))


def compose(en, green, tr, reach=24, min_purity=0.8, wide_purity=0.9, min_cover=0.7, wide_max=1024):
    """A second version of a translated slide: the translated slide (tiles, block), with the
    recolours of green (the English slide's second version). A recolour is an English colour
    that (nearly) always becomes one other colour in green. Each cluster of recoloured pixels
    is found in the translated picture: the offset where its English colours and the
    translated ones correspond best both ways (its purity), at least min_purity within 2
    pixels, or for a small cluster (wide_max pixels) wide_purity within reach; and min_cover
    of its recoloured pixels must find their counterpart there. Then each pixel of a
    recoloured colour's translated counterpart takes the new colour.
    Returns (tiles, block, stats), or None when it doesn't fit (palette or tiles)."""
    E, Ep, _ = render(*en)
    G, Gp, _ = render(*green)
    T, Tp, ents = render(*tr)
    tiles, block = list(tr[0]), bytearray(tr[1])
    used = {T[y][x] for y in range(len(T)) for x in range(len(T[0]))}
    # green's recolours: English colours that (nearly) always become one other colour there;
    # what green redraws instead (other shapes, its own text) is not taken over
    H, Wd = len(T), len(T[0])
    pairs = Counter((Ep[E[y][x]], Gp[G[y][x]]) for y in range(H) for x in range(Wd))
    total = Counter()
    for (e, g), n in pairs.items():
        total[e] += n
    recolour = {}
    for (e, g), n in pairs.items():
        if g != e and n >= 0.9 * total[e]:
            recolour[e] = g
    # where green recolours, in clusters (8x8 cells, joined across a one-cell gap)
    cells = {(y // 8, x // 8) for y in range(H) for x in range(Wd) if Ep[E[y][x]] in recolour}
    blobs, seen = [], set()
    for c in sorted(cells):
        if c in seen:
            continue
        group, todo = [], [c]
        seen.add(c)
        while todo:
            r, k = todo.pop()
            group.append((r, k))
            for dr in range(-2, 3):
                for dk in range(-2, 3):
                    n = (r + dr, k + dk)
                    if n in cells and n not in seen:
                        seen.add(n)
                        todo.append(n)
        blobs.append(group)
    # each cluster's place in the translated picture (the translations redraw, recolour and
    # sometimes move things a little): the offset at which each English colour there meets
    # the fewest different translated colours
    def fit(px, offsets, step=1):
        best = None
        for dy, dx in offsets:
            co = {}
            for y, x in px[::step]:
                ty, tx = y + dy, x + dx
                if 0 <= ty < H and 0 <= tx < Wd:
                    co.setdefault(Ep[E[y][x]], Counter())[Tp[T[ty][tx]]] += 1
            back = {}
            for e, c in co.items():
                for t, k in c.items():
                    back.setdefault(t, Counter())[e] += k
            n = sum(sum(c.values()) for c in co.values())
            # both ways: each English colour meets one translated colour, and each translated
            # colour one English colour (a plain area would match anything one way)
            purity = (sum(c.most_common(1)[0][1] for c in co.values()) / max(1, n)
                      * sum(c.most_common(1)[0][1] for c in back.values()) / max(1, n))
            if best is None or purity > best[0]:
                best = (purity, dy, dx, co)
        return best

    def near(y, x, r):
        return [(y + dy, x + dx) for dy in range(-r, r + 1) for dx in range(-r, r + 1)]
    want = {}                                    # (row, col) cell -> {(y, x): colour}
    report = []
    for group in blobs:
        px = [(y, x) for r, k in group for y in range(r * 8, r * 8 + 8) for x in range(k * 8, k * 8 + 8)
              if y < H and x < Wd]
        best = fit(px, near(0, 0, 2))
        need = min_purity
        if best[0] < need and len(px) <= wide_max:
            need = wide_purity
            # farther (a translation that frames the scene differently): a coarse search, then
            # around its best
            _, cy, cx, _ = fit(px, near(0, 0, reach), 3)
            best = fit(px, near(cy, cx, 2))
        purity, dy, dx, co = best
        match = {e: co[e].most_common(1)[0][0] for e in recolour if e in co}
        todo, n = {}, 0
        for y, x in px:
            e = Ep[E[y][x]]
            if e not in recolour:
                continue
            n += 1
            ty, tx = y + dy, x + dx
            if e in match and 0 <= ty < H and 0 <= tx < Wd and Tp[T[ty][tx]] == match[e]:
                todo[(ty, tx)] = recolour[e]
        cover = len(todo) / max(1, n)
        report.append((len(px), round(purity, 3), round(cover, 3), dy, dx))
        if purity < need or cover < min_cover:
            continue                     # not found: this part stays as the translation has it
        for (ty, tx), c in todo.items():
            want.setdefault((ty // 8, tx // 8), {})[(ty % 8, tx % 8)] = c
    # colours: reuse an equal colour among the used ones, else a free palette slot
    index = {}
    for c in sorted({c for px in want.values() for c in px.values()}):
        hit = [i for i in sorted(used) if Tp[i] == c]
        if hit:
            index[c] = hit[0]
            continue
        free = [i for i in range(1, 256) if i not in used and i not in index.values()]
        if not free:
            return None
        index[c] = free[0]
        block[0x900 + 2 * free[0]:0x902 + 2 * free[0]] = c.to_bytes(2, 'little')
    # tiles: each changed cell gets its own tile (in place when no other cell shares it)
    refs = {}
    for i, e in enumerate(ents):
        refs.setdefault((e & 0x3FF) - FIRST, []).append(i)
    spare = [n for n in range(len(tiles)) if n not in refs]
    made = 0
    for (r, c), px in sorted(want.items()):
        i = r * COLS + c
        e = ents[i]
        n = (e & 0x3FF) - FIRST
        hf, vf = e >> 14 & 1, e >> 15 & 1
        pix = tile_pixels(tiles[n])
        for (y, x), col in px.items():
            sy, sx = (7 - y if vf else y), (7 - x if hf else x)
            pix[sy * 8 + sx] = index[col]
        t = tile_bytes(pix)
        if len(refs[n]) == 1:
            tiles[n] = t
            continue
        if not spare:
            return None
        m = spare.pop(0)
        tiles[m] = t
        refs[n].remove(i)
        refs[m] = [i]
        e = (e & ~0x3FF) | (m + FIRST)
        block[2 * i:2 * i + 2] = e.to_bytes(2, 'little')
        made += 1
    return tiles, bytes(block), {'cells': len(want), 'new tiles': made, 'colours': len(index),
                                 'clusters': report}
