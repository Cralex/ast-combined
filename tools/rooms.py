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


def relocate(out, W4, lows, store, cpu, mq_roms=None):
    """Apply plan() to the image. W4 and each of lows are build_merged.Week objects (rom,
    file_offset); store/cpu come from slides.py. mq_roms: the Master Quest version of each
    low week's ROM and of week 4's (in that order), or None. Returns a stats dict per low
    week, and the Master Quest rooms for install_mq (or None)."""
    nb4, nt4, new_blocks, new_tiles, layer_maps = plan(W4.rom, [W.rom for W in lows])
    mq = None
    if mq_roms:
        # Master Quest files: a dictionary of their own (week 4's blocks, then the MQ weeks'),
        # the same 16x16 table as the low weeks (the MQ tiles appended), their own layers
        mb4, mt4, mq_blocks, mq_tiles, mq_maps = plan(W4.rom, mq_roms)
        assert (mb4, mt4) == (nb4, nt4)
        shift = len(new_tiles)
        new_tiles = new_tiles + mq_tiles
        mq_blocks = [tuple(t + shift if t >= nt4 else t for t in blk) for blk in mq_blocks]
        p = D.lorom_pc(DICT)
        mq_dict = bytes(W4.rom[p:p + 8 * nb4]) + b''.join(b''.join(t.to_bytes(2, 'little') for t in blk) for blk in mq_blocks)
        assert len(mq_dict) <= 0x8000
        mq = dict(dict=mq_dict, blocks=len(mq_blocks), tiles=len(mq_tiles), tables=[], own=0, own_kb=0)
        placed_mq = {}
        for rom, layer_map in zip(mq_roms, mq_maps):
            placed = {}
            for a, (kind, v) in layer_map.items():
                if kind == 'w4':
                    placed[a] = v | 0x800000
                    continue
                data = b''.join(n.to_bytes(2, 'little') for n in v)
                if data not in placed_mq:
                    f = store.alloc(len(data))
                    if f is None:
                        raise SystemExit('rooms: no free space for a Master Quest room layer')
                    out[f:f + len(data)] = data
                    placed_mq[data] = cpu(f); mq['own_kb'] += len(data)
                placed[a] = placed_mq[data]
            mq['own'] = len(placed_mq)
            mq['tables'].append([[placed[a] for a in L] for L in Week(rom).layers])
        mq['own_kb'] //= 1024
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
    if mq:
        mq['tab'] = tab
    return stats, mq


LOADER = 0x80EAD8                       # the room's pointers ($08, $0C), [$7C] dictionary, [$B7] 16x16 table; RTS
LOADER_BYTES = bytes.fromhex('a5a029ff0085000a186500a8b978e78508')   # LDA $A0 ... LDA $E778,Y : STA $08


def ips_bytes(path):
    """A headered IPS (offsets $200 too high) -> {ROM offset: byte}."""
    d = open(path, 'rb').read()
    assert d[:5] == b'PATCH', path
    i, out = 5, {}
    while d[i:i + 3] != b'EOF':
        o = int.from_bytes(d[i:i + 3], 'big') - 0x200
        n = int.from_bytes(d[i + 3:i + 5], 'big'); i += 5
        if n == 0:
            b = bytes([d[i + 2]]) * int.from_bytes(d[i:i + 2], 'big'); i += 3
        else:
            b = d[i:i + n]; i += n
        for k, x in enumerate(b):
            out[o + k] = x
    return out


def mq_rom(rom, path, official):
    """rom with the Master Quest indoors patch (patches/mq/) in the room banks $AA-$AF (its
    other changes: the ROM title, and $A0:8474 in weeks 3 and 4, done by install_mq_events).

    The MQ patch replaces the official indoors patch (patches/indoors/): both are made for a
    ROM without indoor rooms, and our ROMs have the official one. Where only the official patch
    writes, the pre-indoors bytes come back first; in the room banks they are all 0 (checked
    against the site's prebuilt MQ ROMs: weeks 1-3 then match them in every room). Without
    this, week 1 room $53 kept two official wall blocks in MQ."""
    r = bytearray(rom)
    room = lambda o: 0x2A <= o >> 15 <= 0x2F
    for o in ips_bytes(official):
        if room(o):
            r[o] = 0
    for o, x in ips_bytes(path).items():
        if room(o):
            r[o] = x
    return bytes(r)


def install_mq(out, mq, loaders, window, alloc, read_opts, bit):
    """Master Quest rooms, chosen per file. mq: from relocate. loaders: file offsets of each
    week's room setup (LOADER), in the order of relocate's mq_roms (low weeks, then week 4).
    window: a free window ($00-$3F) for the MQ dictionary. alloc(size) -> (file offset, CPU
    address). read_opts: CPU address of the option reader (tools/options.py); bit: the MQ
    bit. Each setup becomes JSL to a stub that loads what it did, or the MQ tables, dictionary
    and 16x16 table when the file's MQ bit is set."""
    from weekswitch import Asm, BNE
    o = 0x400000 + window * 0x10000 + 0x8000
    out[o:o + len(mq['dict'])] = mq['dict']
    stubs = []
    for q, tables in zip(loaders, mq['tables']):
        s = bytes(out[q:q + 0x35])
        assert s[:len(LOADER_BYTES)] == LOADER_BYTES and s[0x34] == 0x60, f'room setup at {q:06X}'
        assert s[0x25] == 0xA9 and s[0x2A] == 0xA9 and s[0x2F] == 0xA9
        cpu = ((0x80 | q >> 16) if q < 0x400000 else ((q - 0x400000) >> 16)) << 16
        dict_bank, tab, tab_bank = s[0x26], s[0x2B] | s[0x2C] << 8, s[0x30]
        mqt = b''.join(a.to_bytes(3, 'little') for L in tables for a in L)
        fo, mqt_cpu = alloc(len(mqt))
        out[fo:fo + len(mqt)] = mqt
        l2 = mqt_cpu + 3 * ROOMS

        def stub(org):              # M/X 16-bit, as the setup runs
            a = Asm(org)
            a(0xDA, 0xA5, 0xA0, 0x29, 0xFF, 0x00, 0x85, 0x00, 0x0A, 0x18, 0x65, 0x00, 0xA8, 0xAA)
            a.long(0x22, read_opts); a(0x29, bit, 0x00, (BNE, 'mq'))
            for t, d in ((cpu | 0xE778, 0x08), (cpu | 0xE77A, 0x0A), (cpu | 0xE928, 0x0C), (cpu | 0xE92A, 0x0E)):
                a.long(0xBF, t); a(0x85, d)
            a(0xA9, 0x00, 0x80, 0x85, 0x7C, 0xA9, dict_bank, 0x00, 0x85, 0x7E)
            a(0xA9, tab & 0xFF, tab >> 8, 0x85, 0xB7, 0xA9, tab_bank, 0x00, 0x85, 0xB9, 0xFA, 0x6B)
            a('mq:')
            for t, d in ((mqt_cpu, 0x08), (mqt_cpu + 2, 0x0A), (l2, 0x0C), (l2 + 2, 0x0E)):
                a.long(0xBF, t); a(0x85, d)
            a(0xA9, 0x00, 0x80, 0x85, 0x7C, 0xA9, window, 0x00, 0x85, 0x7E)
            a(0xA9, mq['tab'] & 0xFF, mq['tab'] >> 8 & 0xFF, 0x85, 0xB7, 0xA9, mq['tab'] >> 16, 0x00, 0x85, 0xB9, 0xFA, 0x6B)
            return a.done()
        size = len(stub(0x808000))
        fo, org = alloc(size)
        code = stub(org)
        assert len(code) == size
        out[fo:fo + size] = code
        out[q:q + 5] = b'\x22' + org.to_bytes(3, 'little') + b'\x60'
        stubs.append(org)
        mq.setdefault('placed', []).append(mqt_cpu)
    mq['window'] = window
    return stubs


# Weeks 3 and 4: the event code's tile drawing calls $A0:86F0, which draws a special tile
# group where the tilemap position X >= $3300, else goes on at $8700 (16-bit A: its LDA $A0 :
# CMP #$7C is dead code). The MQ patch calls $8700 directly. $86F0-$86FF (the last 3 bytes
# unused) becomes: on an MQ file go to $8700, else the original test.
A0_86F0 = bytes.fromhex('a5a0c97cf01ae00033b0158003000000a5a0c91e00')


def install_mq_events(out, read_opts, bit):
    """Returns the CPU addresses patched (one per week 3 / 4 copy of $A0)."""
    from weekswitch import Asm, BNE, BCS, BRA
    done, i = [], out.find(A0_86F0)
    while i >= 0:
        cpu = ((0x80 | i >> 16) if i < 0x400000 else ((i - 0x400000) >> 16)) << 16 | (i & 0xFFFF)
        assert cpu & 0xFFFF == 0x86F0, f'${cpu:06X}'
        a = Asm(cpu)
        a.long(0x22, read_opts); a(0x29, bit, 0x00, (BNE, 'mq'), 0xE0, 0x00, 0x33, (BCS, 'x'), (BRA, 'mq'))
        a.labels.update(mq=cpu + 0x10, x=cpu + 0x20)
        code = a.done()
        assert len(code) == 16
        out[i:i + 16] = code
        done.append(cpu)
        i = out.find(A0_86F0, i + 1)
    return done


def check_mq(out, mq, mq_roms):
    """Decode every Master Quest room as the stubs load it (install_mq) and compare with the
    MQ ROMs. Returns the number of mismatching layers (0 expected)."""
    def r16(a):
        f = image_offset(a)
        return out[f] | out[f + 1] << 8
    bad = 0
    dict_ptr, tab = mq['window'] << 16 | 0x8000, mq['tab']
    for rom, mqt in zip(mq_roms, mq['placed']):
        W = Week(rom)
        for li in range(2):
            for r in range(ROOMS):
                q = image_offset(mqt + 3 * (li * ROOMS + r))
                ptr = out[q] | out[q + 1] << 8 | out[q + 2] << 16
                got = [tuple(tuple(r16(tab + ((r16(dict_ptr + 8 * r16(ptr + 2 * i) + 2 * k) * 8) & 0xFFFF) + 2 * j)
                                   for j in range(4)) for k in range(4)) for i in range(256)]
                want = [W.final_block(b) for b in W.layer(W.layers[li][r])]
                bad += got != want
    return bad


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


def room_patch(rom, patch):
    """rom with the bytes of patch ({offset: byte}) that fall in the room banks $AA-$AF."""
    r = bytearray(rom)
    for o, x in patch.items():
        if 0x2A <= o >> 15 <= 0x2F:
            r[o] = x
    return bytes(r)


def unused_writes(base, new):
    """Room-bank bytes that differ between base and new and are neither in one of new's layers
    nor in the dictionary entry of a block a layer uses (expected: none, or only dictionary
    entries of blocks no room uses)."""
    W = Week(new)
    blocks, _ = W.used()
    d = snes_pc(DICT)
    ok = set()
    for b in blocks:
        ok.update(range(d + 8 * b, d + 8 * b + 8))
    for L in W.layers:
        for a in L:
            p = snes_pc(a)
            ok.update(range(p, p + 0x200))
    lo, hi = D.lorom_pc(0xAA8000), D.lorom_pc(0xAFFFFF) + 1
    return [i for i in range(lo, hi) if base[i] != new[i] and i not in ok and not d <= i < d + 0x8000]


def install_variants(out, W4, roms, window, store, cpu, alloc, read_opts, bits):
    """Week 4 rooms for option combinations beyond normal and MQ (Item Fix: tools/itemfix.py).
    roms: [(rom, test)] in order of priority, test = (mask, value) on the option bits; the first
    match wins, else week 4's room setup goes on as before (normal or MQ). They share one
    dictionary in window (week 4's blocks, then theirs) and week 4's own 16x16 table (they may
    need no tiles week 4 lacks). Returns (stub CPU address, report dict, tables for check)."""
    from weekswitch import Asm, BNE, BEQ, JMP
    nb4, nt4, blocks, tiles, maps = plan(W4.rom, [r for r, _ in roms])
    if tiles:
        raise SystemExit(f'rooms: the week 4 variants need {len(tiles)} tiles week 4 lacks')
    p = D.lorom_pc(DICT)
    dic = bytes(W4.rom[p:p + 8 * nb4]) + b''.join(b''.join(t.to_bytes(2, 'little') for t in blk) for blk in blocks)
    assert len(dic) <= 0x8000
    o = 0x400000 + window * 0x10000 + 0x8000
    assert out[o:o + 0x8000] == b'\xdb' * 0x8000, f'window ${window:02X} is not free'
    out[o:o + len(dic)] = dic
    placed_data, own_kb, tables = {}, 0, []
    for (rom, _), layer_map in zip(roms, maps):
        placed = {}
        for a, (kind, v) in layer_map.items():
            if kind == 'w4':
                placed[a] = v | 0x800000
                continue
            data = b''.join(n.to_bytes(2, 'little') for n in v)
            if data not in placed_data:
                f = store.alloc(len(data))
                if f is None:
                    raise SystemExit('rooms: no free space for a week 4 variant layer')
                out[f:f + len(data)] = data
                placed_data[data] = cpu(f); own_kb += len(data)
            placed[a] = placed_data[data]
        t = b''.join(placed[a].to_bytes(3, 'little') for L in Week(rom).layers for a in L)
        fo, tc = alloc(len(t))
        out[fo:fo + len(t)] = t
        tables.append(tc)
    # week 4's room setup: JSL stub : RTS (install_mq); its JSL now goes here first
    q = W4.file_offset(D.lorom_pc(LOADER))
    assert out[q] == 0x22 and out[q + 4] == 0x60, 'week 4 room setup (install_mq first)'
    prev = int.from_bytes(out[q + 1:q + 4], 'little')
    s = bytes(W4.rom[D.lorom_pc(LOADER):D.lorom_pc(LOADER) + 0x35])
    tab, tab_bank = s[0x2B] | s[0x2C] << 8, s[0x30]

    def stub(org):                  # M/X 16-bit, as the setup runs
        a = Asm(org)
        a(0xDA, 0xA5, 0xA0, 0x29, 0xFF, 0x00, 0x85, 0x00, 0x0A, 0x18, 0x65, 0x00, 0xAA)   # X = room * 3
        for i, (_, (mask, val)) in enumerate(roms):
            a.long(0x22, read_opts); a(0x29, mask, 0x00, 0xC9, val, 0x00, (BNE, f'n{i}'))
            l1 = tables[i]; l2 = l1 + 3 * ROOMS
            for t, d in ((l1, 0x08), (l1 + 2, 0x0A), (l2, 0x0C), (l2 + 2, 0x0E)):
                a.long(0xBF, t); a(0x85, d)
            a((JMP, 'common'), f'n{i}:')
        a(0xFA); a.long(0x5C, prev)                                 # PLX : the normal/MQ stub
        a('common:', 0xA9, 0x00, 0x80, 0x85, 0x7C, 0xA9, window, 0x00, 0x85, 0x7E)
        a(0xA9, tab & 0xFF, tab >> 8, 0x85, 0xB7, 0xA9, tab_bank, 0x00, 0x85, 0xB9, 0xFA, 0x6B)
        return a.done()
    n = len(stub(0x808000))
    fo, org = alloc(n)
    out[fo:fo + n] = stub(org)
    out[q + 1:q + 4] = org.to_bytes(3, 'little')
    return org, dict(blocks=len(blocks), own=len(placed_data), own_kb=own_kb // 1024, window=window), \
        dict(tables=tables, dict_ptr=window << 16 | 0x8000, tab=tab_bank << 16 | tab)


def check_variants(out, info, roms):
    """Decode every layer of each variant as install_variants' stub loads it; compare with the
    variant ROMs. Returns the number of mismatching layers (0 expected)."""
    def r16(a):
        f = image_offset(a)
        return out[f] | out[f + 1] << 8
    bad = 0
    for rom, tbl in zip(roms, info['tables']):
        W = Week(rom)
        for li in range(2):
            for r in range(ROOMS):
                q = image_offset(tbl + 3 * (li * ROOMS + r))
                ptr = out[q] | out[q + 1] << 8 | out[q + 2] << 16
                got = [tuple(tuple(r16(info['tab'] + ((r16(info['dict_ptr'] + 8 * r16(ptr + 2 * i) + 2 * k) * 8) & 0xFFFF) + 2 * j)
                                   for j in range(4)) for k in range(4)) for i in range(256)]
                want = [W.final_block(b) for b in W.layer(W.layers[li][r])]
                bad += got != want
    return bad
