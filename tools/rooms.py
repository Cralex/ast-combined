"""Indoor rooms shared between weeks (docs/merge-plan.md, section 5h).

The room loader ($80:EAD8, the same in every week) reads three levels:
  1. two $200-byte layers per room (256 block numbers each), through the 144-entry pointer
     tables at $80:E778 (layer 1) and $80:E928 (layer 2);
  2. the block dictionary at [$7C] = $AA:8000 (set at $80:EAFD): block * 8 -> four 16x16 tile
     numbers;
  3. the 16x16 tile table at [$B7] = $8C:8000 (set at $80:EB02): tile * 8 -> four 8x8 tile words.
Rooms are compared after decoding to 8x8 tile words, so a shared room is exact.

Week 4 keeps its tables. Blocks and tiles that week N needs and week 4 lacks are appended:
blocks to week 4's own dictionary (the rest of $AA is empty), tiles to a copy of week 4's
16x16 table made for week N (code follows week 4's table in $8C). Week N's loader is pointed
at both, its room tables at week 4's layer wherever the decoded layer is the same, else at
its own re-encoded layer, and its banks $AA-$AF are no longer needed.
"""
import dis65816 as D

ROOMS = 144
LAYER_TABLES = (0x80E778, 0x80E928)
DICT_SET = 0x80EAFD                     # LDA #$002A : STA $7E
TILES_SET = 0x80EB02                    # LDA #$8000 : STA $B7 : LDA #$008C : STA $B9
DICT = 0xAA8000
TILES = 0x8C8000
LIMIT = 4096                            # block and tile numbers: * 8 must stay in one bank


def w16(rom, pc):
    return rom[pc] | rom[pc + 1] << 8


def snes_pc(a):
    """LoROM CPU address (any mirror of a ROM bank's upper half) -> ROM offset."""
    return D.lorom_pc(a | 0x808000)


def layer_addrs(rom):
    out = []
    for t in LAYER_TABLES:
        p = D.lorom_pc(t)
        out.append([rom[p + 3 * r] | rom[p + 3 * r + 1] << 8 | rom[p + 3 * r + 2] << 16 for r in range(ROOMS)])
    return out


class Week:
    def __init__(self, rom):
        self.rom = rom
        for at, want in ((DICT_SET, b'\xa9\x2a\x00\x85\x7e'), (TILES_SET, b'\xa9\x00\x80\x85\xb7\xa9\x8c\x00\x85\xb9')):
            p = D.lorom_pc(at)
            if rom[p:p + len(want)] != want:
                raise SystemExit(f'rooms: unexpected loader bytes at ${at:06X}')
        self.layers = layer_addrs(rom)           # [layer][room] -> CPU address

    def layer(self, a):
        p = snes_pc(a)
        return [w16(self.rom, p + 2 * i) for i in range(256)]

    def block(self, n):
        p = snes_pc(DICT) + 8 * n
        return tuple(w16(self.rom, p + 2 * k) for k in range(4))

    def tile(self, n):
        p = snes_pc(TILES) + 8 * n
        return tuple(w16(self.rom, p + 2 * k) for k in range(4))

    def final_block(self, n):
        return tuple(self.tile(t & 0x1FFF) for t in self.block(n))

    def used(self):
        """Block numbers and tile numbers the rooms use, and the byte ranges they occupy."""
        blocks = set()
        for L in self.layers:
            for a in L:
                blocks.update(self.layer(a))
        tiles = {t & 0x1FFF for b in blocks for t in self.block(b)}
        return blocks, tiles


def plan(r4, rns):
    """Combine the low weeks (ROMs rns, in order) into week 4's tables. Returns (nb4, nt4,
    new_blocks, new_tiles, layer_maps): new_blocks/new_tiles are the entries appended after
    week 4's own (shared by all low weeks), and layer_maps[i] maps each of week i's layer
    addresses to ('w4', address) or ('own', [256 block numbers])."""
    W4 = Week(r4)
    b4, t4 = W4.used()
    nb4 = max(b4) + 1
    nt4 = max(t4) + 1
    tile_num = {}
    for n in range(nt4):
        tile_num.setdefault(W4.tile(n), n)
    block_num = {}
    for n in range(nb4):
        block_num.setdefault(tuple(W4.tile(t & 0x1FFF) for t in W4.block(n)), n)
    new_tiles, new_blocks = [], []

    def tnum(words):
        if words not in tile_num:
            tile_num[words] = nt4 + len(new_tiles); new_tiles.append(words)
        return tile_num[words]

    w4_layers = {}
    for L in W4.layers:
        for a in L:
            w4_layers.setdefault(tuple(tuple(W4.final_block(b)) for b in W4.layer(a)), a)
    layer_maps = []
    for rn in rns:
        WN = Week(rn)

        def bnum(n):
            fin = WN.final_block(n)
            if fin not in block_num:
                block_num[fin] = nb4 + len(new_blocks)
                new_blocks.append(tuple(tnum(w) for w in fin))
            return block_num[fin]
        layer_map = {}
        for L in WN.layers:
            for a in L:
                if a in layer_map:
                    continue
                blocks = WN.layer(a)
                fin = tuple(WN.final_block(b) for b in blocks)
                if fin in w4_layers:
                    layer_map[a] = ('w4', w4_layers[fin])
                else:
                    layer_map[a] = ('own', [bnum(b) for b in blocks])
        layer_maps.append(layer_map)
    if nb4 + len(new_blocks) > LIMIT or nt4 + len(new_tiles) > LIMIT:
        raise SystemExit(f'rooms: {nb4 + len(new_blocks)} blocks / {nt4 + len(new_tiles)} tiles exceed {LIMIT}')
    return nb4, nt4, new_blocks, new_tiles, layer_maps


def check_reads(rom, cdl):
    """Logged reads in banks $AA-$AF outside the dictionary and the room layers (should be none)."""
    W = Week(rom)
    blocks, tiles = W.used()
    ok = set()
    d = snes_pc(DICT)
    for b in blocks:
        ok.update(range(d + 8 * b, d + 8 * b + 8))
    for L in W.layers:
        for a in L:
            p = snes_pc(a)
            ok.update(range(p, p + 0x200))
    lo, hi = D.lorom_pc(0xAA8000), D.lorom_pc(0xAFFFFF) + 1
    return [i for i in range(lo, hi) if cdl[i] and i not in ok]


def relocate(out, W4, lows, store, cpu):
    """Apply plan() to the image. W4 and each of lows are build_merged.Week objects (rom,
    file_offset); store/cpu come from slides.py. Returns a stats dict per low week."""
    nb4, nt4, new_blocks, new_tiles, layer_maps = plan(W4.rom, [W.rom for W in lows])
    # 1. new blocks after week 4's own dictionary, in week 4's $AA
    o = W4.file_offset(D.lorom_pc(DICT) + 8 * nb4)
    body = b''.join(b''.join(t.to_bytes(2, 'little') for t in blk) for blk in new_blocks)
    end = W4.file_offset(D.lorom_pc(DICT) + 0x7FFF)
    if o + len(body) > end or any(out[o:o + len(body)]):
        raise SystemExit('rooms: week 4\'s $AA has no room for the new blocks')
    out[o:o + len(body)] = body
    # 2. the low weeks' 16x16 table: week 4's entries, then the new ones
    p4 = D.lorom_pc(TILES)
    table = bytes(W4.rom[p4:p4 + 8 * nt4]) + b''.join(b''.join(w.to_bytes(2, 'little') for w in t) for t in new_tiles)
    fo = store.alloc(len(table))
    if fo is None:
        raise SystemExit('rooms: no free space for the 16x16 table')
    out[fo:fo + len(table)] = table
    tab = cpu(fo)
    stats = []
    placed_data = {}
    for WN, layer_map in zip(lows, layer_maps):
        # 3. the week's own layers (an identical layer of an earlier low week is reused), and
        #    its room tables
        placed, own_bytes = {}, 0
        for a, (kind, v) in layer_map.items():
            if kind == 'w4':
                placed[a] = v | 0x800000
            else:
                data = b''.join(n.to_bytes(2, 'little') for n in v)
                if data not in placed_data:
                    f = store.alloc(len(data))
                    if f is None:
                        raise SystemExit('rooms: no free space for a room layer')
                    out[f:f + len(data)] = data
                    placed_data[data] = cpu(f); own_bytes += len(data)
                placed[a] = placed_data[data]
        WNr = Week(WN.rom)
        for t, L in zip(LAYER_TABLES, WNr.layers):
            for r, a in enumerate(L):
                q = WN.file_offset(D.lorom_pc(t) + 3 * r)
                if q is None:
                    raise SystemExit(f'rooms: week {WN.week}\'s room table is in a shared bank')
                out[q:q + 3] = placed[a].to_bytes(3, 'little')
        # 4. the week's loader: week 4's dictionary, the low weeks' 16x16 table
        q = WN.file_offset(D.lorom_pc(DICT_SET))
        out[q + 1] = DICT >> 16
        q = WN.file_offset(D.lorom_pc(TILES_SET))
        out[q + 1:q + 3] = (tab & 0xFFFF).to_bytes(2, 'little')
        out[q + 6:q + 8] = bytes([tab >> 16, 0])
        stats.append(dict(blocks=len(new_blocks), tiles=len(new_tiles),
                          own=sum(1 for k, _ in layer_map.values() if k == 'own'), layers=len(layer_map),
                          own_kb=own_bytes // 1024, table_kb=len(table) // 1024, tab=tab))
    return stats


def image_offset(a):
    """File offset of a CPU address in the 8 MB ExHiROM image (ROM areas only)."""
    b, o = a >> 16, a & 0xFFFF
    if b >= 0xC0:
        return (b - 0xC0) << 16 | o
    if b >= 0x80 and o >= 0x8000:
        return (b - 0x80) << 16 | o
    if 0x40 <= b < 0x7E:
        return 0x400000 + ((b - 0x40) << 16 | o)
    if b < 0x40 and o >= 0x8000:
        return 0x400000 + (b << 16 | o)
    raise ValueError(f'${a:06X} is not ROM')


def check(out, WN):
    """Decode every room of week N as its loader in the image would (pointers, dictionary bank
    and 16x16 table taken from the image) and compare with the original week's rooms.
    Returns the number of mismatching layers (0 expected)."""
    def r16(a):
        f = image_offset(a)
        return out[f] | out[f + 1] << 8
    q = WN.file_offset(D.lorom_pc(DICT_SET))
    dict_ptr = out[q + 1] << 16 | 0x8000
    q = WN.file_offset(D.lorom_pc(TILES_SET))
    tab = out[q + 6] << 16 | out[q + 1] | out[q + 2] << 8
    orig = Week(WN.rom)
    bad = 0
    for li, t in enumerate(LAYER_TABLES):
        for r in range(ROOMS):
            q = WN.file_offset(D.lorom_pc(t) + 3 * r)
            ptr = out[q] | out[q + 1] << 8 | out[q + 2] << 16
            got = []
            for i in range(256):
                blk = r16(ptr + 2 * i)
                got.append(tuple(tuple(r16(tab + ((r16(dict_ptr + 8 * blk + 2 * k) * 8) & 0xFFFF) + 2 * j)
                                       for j in range(4)) for k in range(4)))
            want = [orig.final_block(b) for b in orig.layer(orig.layers[li][r])]
            bad += got != want
    return bad
