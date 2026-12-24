"""Pack the slideshows of several weeks into one store (used by build_merged.py).

A slide is two LoROM banks of an original week: bank P-1 holds 32 KB of 8-bit tiles, bank P
another 24 KB of tiles at $8000, the tilemap at $E100 and the palette at $EA00, and at $F000
the slideshow program (SEI : CLC : XCE ...). The program uploads, during forced blank:

    tilemap   $E100, $0C00 bytes -> VRAM word $0000   (LDX #$E100 ... LDA #bank : STA $4304)
    palette   $EA00, $0200 bytes -> CGRAM             (LDX #$EA00 ...)
    tiles 1   P-1:$8000, $8000 bytes -> VRAM word $1000
    tiles 2   P:$8000, $6000 bytes (VRAM address continues)

Many slides repeat between weeks, or differ only in a few tiles (text). Packing:

- each distinct tilemap block ($0C00 bytes, which includes the palette at +$900) is stored
  once, and both uploads point at it;
- each slide's 896 tiles are stored whole, or only the tiles that differ from an earlier slide;
  either way the slide uploads every tile exactly once, in VRAM order, each run from wherever
  it is stored (so a slide uploads the same number of bytes as the original, and keeps its
  timing); runs of all-zero tiles are filled from a zero byte instead of stored;
- the "tiles 1" and "tiles 2" uploads become calls to a loader that runs the slide's list of
  uploads for that part of VRAM (so each part still starts right after a vertical blank, and
  the slides keep the original timing).

The programs stay where the builder placed them (with their jumps already rewritten); only the
uploads change. Everything else in the slide banks becomes free space for the packed data.

A slide can also have a second version (pack's variants: green Aginah, tools/looks.py): its
palette is stored apart (once per distinct palette), its tilemap block too if that differs, and
its tiles as a patch over the slide's own uploads, with their own upload lists (s['green']).
s['at'] gives where each upload sits in the program, for tools/looks.py's gates.
"""
import hashlib

TILES = 896                    # $E000 bytes of 8bpp tiles at VRAM word $1000
TILE = 64
SHARE_MIN = 8                  # shortest stretch of stored tiles a slide reuses (fewer, longer uploads)
SIG = b'\x78\x18\xfb'

# upload instructions in a slide program, as the builder leaves them (bank byte is a wildcard;
# the source addresses were moved down by $8000 with the slide banks)
PAT_MAP = bytes.fromhex('a200618e0243a9')       # LDX #$6100 : STX $4302 : LDA #bank   ($E100)
PAT_PAL = bytes.fromhex('a2006a8e0243a9')       # LDX #$6A00 : STX $4302 : LDA #bank   ($EA00)
PAT_T = bytes.fromhex('a200008e0243a9')         # LDX #$0000 : STX $4302 : LDA #bank   ($8000)
T1_TAIL = bytes.fromhex('8d0443a200808e0543a9018d0b42')   # STA $4304 : LDX #$8000 : STX $4305 : LDA #1 : STA $420B
T2_TAIL = bytes.fromhex('8d0443a200608e0543a9018d0b42')   # ... LDX #$6000 ...


def slide_programs(rom):
    return [b for b in range(0x41, 0x80, 2) if rom[b * 0x8000 + 0x7000:b * 0x8000 + 0x7003] == SIG]


class Store:
    """Free space in the image's lower halves: ranges [start, end) of file offsets, each inside
    one 32 KB lower half."""

    def __init__(self, ranges):
        self.ranges = sorted(ranges)

    def alloc(self, size):
        for r in self.ranges:
            if r[1] - r[0] >= size:
                a = r[0]
                r[0] += size
                return a
        return None

    def largest(self):
        return max((r[1] - r[0] for r in self.ranges), default=0)

    def free(self):
        return sum(r[1] - r[0] for r in self.ranges)


def cpu(fo):
    """CPU address of a file offset in a lower half ($C0+n:0000 or $40+n:0000)."""
    assert fo & 0xFFFF < 0x8000
    return ((0xC0 if fo < 0x400000 else 0x40) | ((fo >> 16) & 0x3F)) << 16 | (fo & 0xFFFF)


def loader_bytes(tab):
    """The loader. Entry: A 8-bit, X 16-bit = offset of the slide's list from `tab` (a CPU
    address). List entries (8 bytes): DMA control ($01 copy, $09 fill from a fixed byte; 0
    ends the list), VRAM word address (2), source (3), length (2)."""
    def lda(k):                          # LDA tab+k,X (long)
        a = tab + k
        return bytes([0xBF, a & 0xFF, a >> 8 & 0xFF, a >> 16])
    c = bytearray()
    c += b'\x08'                                  # PHP
    c += b'\xe2\x20\xc2\x10'                      # SEP #$20 : REP #$10
    loop = len(c)
    c += lda(0)                                   # control
    beq_at = len(c)
    c += b'\xf0\x00'                              # BEQ done
    c += b'\x8f\x00\x43\x00'                      # STA $004300
    c += b'\xa9\x18\x8f\x01\x43\x00'              # LDA #$18 : STA $004301
    c += b'\xc2\x20'                              # REP #$20
    c += lda(1) + b'\x8f\x16\x21\x00'               # VRAM word address -> $2116
    c += lda(3) + b'\x8f\x02\x43\x00'               # source address -> $4302
    c += lda(6) + b'\x8f\x05\x43\x00'               # length -> $4305
    c += b'\xe2\x20'                              # SEP #$20
    c += lda(5) + b'\x8f\x04\x43\x00'               # source bank -> $4304
    c += b'\xa9\x01\x8f\x0b\x42\x00'              # LDA #$01 : STA $00420B
    c += b'\xc2\x20\x8a\x18\x69\x08\x00\xaa\xe2\x20' # X += 8
    back = loop - (len(c) + 2)
    c += bytes([0x80, back & 0xFF])               # BRA loop
    c[beq_at + 1] = len(c) - (beq_at + 2)
    c += b'\xa9\x01\x8f\x00\x43\x00'              # done: DMA channel 0 back to word copy
    c += b'\x28\x6b'                              # PLP : RTL
    return bytes(c)


def pack(out, weeks, verbose=True, variants=None):
    """weeks: [(name, rom, file_offset_of_lorom_pc)], in packing order. Rewrites out in place.
    variants: {(name, slide bank P): (896 tiles, $C00-byte tilemap block)}, a second version
    of those slides. Returns a dict of statistics."""
    slides = []
    for name, rom, fo in weeks:
        for P in slide_programs(rom):
            t = rom[(P - 1) * 0x8000:P * 0x8000] + rom[P * 0x8000:P * 0x8000 + 0x6000]
            slides.append({
                'week': name, 'P': P, 'fo': fo,
                'tiles': [t[i:i + TILE] for i in range(0, TILES * TILE, TILE)],
                'map': rom[P * 0x8000 + 0x6100:P * 0x8000 + 0x6D00],
                'prog': fo(P * 0x8000 + 0x7000),
            })
    # free space: every slide bank's lower half except the program areas ($7000-$7FFF of P)
    ranges, progs = [], []
    for name, rom, fo in weeks:
        for P in slide_programs(rom):
            a = fo((P - 1) * 0x8000)
            ranges.append([a, a + 0x8000])
            b = fo(P * 0x8000)
            ranges.append([b, b + 0x7000])
            progs.append(b + 0x7000)
    # with several low weeks, one week's program area can fall in another's slide banks
    # (week_k places them in different lower halves): cut those out, and keep the ranges apart
    for p in progs:
        cut = []
        for a, e in ranges:
            if a < p + 0x1000 and p < e:
                if a < p:
                    cut.append([a, p])
                if p + 0x1000 < e:
                    cut.append([p + 0x1000, e])
            else:
                cut.append([a, e])
        ranges = cut
    merged, seen = [], set()
    for a, e in ranges:
        if (a, e) not in seen:
            seen.add((a, e)); merged.append([a, e])
    ranges = merged
    for i, (a, e) in enumerate(ranges):
        for a2, e2 in ranges[i + 1:]:
            if a < e2 and a2 < e:
                raise SystemExit(f'slides: free ranges overlap at {a:06X}')
    for a, e in ranges:
        out[a:e] = bytes(e - a)
    store = Store(ranges)

    def put(data):
        a = store.alloc(len(data))
        if a is None:
            raise SystemExit(f'slides: no room for {len(data)} bytes')
        out[a:a + len(data)] = data
        return cpu(a)

    zero = put(b'\x00')                  # fixed source for fill uploads
    stats = {'slides': len(slides), 'whole': 0, 'patched': 0, 'same': 0, 'shared': 0}

    stored = {}                          # tile -> file offsets where it is stored (first 50)

    def same_half(a, n):
        return (a & ~0x7FFF) == ((a + n * TILE - 1) & ~0x7FFF)

    def longest(tiles, seq):
        """The longest stretch of tiles seq already stored one after another (in one lower
        half): (length, file offset)."""
        best = (0, None)
        for a in stored.get(tiles[seq[0]], ()):
            n = 1
            while (n < len(seq) and same_half(a, n + 1)
                   and out[a + n * TILE:a + (n + 1) * TILE] == tiles[seq[n]]):
                n += 1
            if n > best[0]:
                best = (n, a)
        return best

    def store_run(tiles, run, at):
        while run:
            n = min(len(run), store.largest() // TILE)
            if n <= 0:
                raise SystemExit('slides: out of space for tiles')
            data = b''.join(tiles[i] for i in run[:n])
            a = store.alloc(len(data))
            out[a:a + len(data)] = data
            for m, i in enumerate(run[:n]):
                at[i] = cpu(a + m * TILE)
                lst = stored.setdefault(tiles[i], [])
                if len(lst) < 50:
                    lst.append(a + m * TILE)
            run = run[n:]

    def store_tiles(tiles, idx):
        """Store the non-zero tiles idx (ascending) in runs; return {tile index: address}.
        A stretch of SHARE_MIN or more consecutive tiles that is already stored in that order
        (by any slide) is used where it is instead."""
        at = {}
        k = 0
        while k < len(idx):
            j = k
            while j + 1 < len(idx) and idx[j + 1] == idx[j] + 1:
                j += 1
            run = idx[k:j + 1]
            pend, p = [], 0
            while p < len(run):
                n, a = longest(tiles, run[p:])
                if n >= SHARE_MIN:
                    store_run(tiles, pend, at)
                    pend = []
                    for m in range(n):
                        at[run[p + m]] = cpu(a + m * TILE)
                    p += n
                    stats['shared'] += n
                else:
                    pend.append(run[p])
                    p += 1
            store_run(tiles, pend, at)
            k = j + 1
        return at

    def ops_from(srcs):
        """Uploads that write every tile once, in VRAM order: runs of tiles whose sources are
        consecutive in ROM become one copy, runs of zero tiles one fill."""
        ops = []
        i = 0
        while i < TILES:
            j = i
            if srcs[i] is None:
                while j + 1 < TILES and srcs[j + 1] is None:
                    j += 1
                ops.append((0x09, 0x1000 + i * TILE // 2, zero, (j - i + 1) * TILE))
            else:
                while (j + 1 < TILES and srcs[j + 1] is not None and srcs[j + 1] == srcs[j] + TILE
                       and srcs[j + 1] >> 16 == srcs[i] >> 16):
                    j += 1
                ops.append((0x01, 0x1000 + i * TILE // 2, srcs[i], (j - i + 1) * TILE))
            i = j + 1
        return ops

    maps = {}
    done = []
    for s in slides:
        key = hashlib.md5(s['map']).digest()
        if key not in maps:
            maps[key] = put(s['map'])
        s['map_at'] = maps[key]
        best = None
        for d in done:
            diff = [i for i in range(TILES) if d['tiles'][i] != s['tiles'][i]]
            if best is None or len(diff) < len(best[1]):
                best = (d, diff)
        if best is None or len(best[1]) > TILES * 0.6:
            srcs = [None] * TILES
            at = store_tiles(s['tiles'], [i for i in range(TILES) if any(s['tiles'][i])])
            stats['whole'] += 1
        else:
            d, diff = best
            srcs = list(d['srcs'])
            at = store_tiles(s['tiles'], [i for i in diff if any(s['tiles'][i])])
            for i in diff:
                srcs[i] = None
            stats['same' if not diff else 'patched'] += 1
        for i, a in at.items():
            srcs[i] = a
        s['srcs'] = srcs
        s['ops'] = ops_from(srcs)
        done.append(s)

    # second versions: the palette apart, the tilemap block if it differs, the tiles as a patch
    pals = {}
    for s in slides:
        v = (variants or {}).get((s['week'], s['P']))
        if v is None:
            continue
        gtiles, gmap = v
        assert len(gtiles) == TILES and len(gmap) == 0xC00
        g = {'tiles': gtiles, 'map': gmap}
        if gmap[:0x900] != s['map'][:0x900] or gmap[0xB00:] != s['map'][0xB00:]:
            key = hashlib.md5(gmap).digest()
            if key not in maps:
                maps[key] = put(gmap)
            g['map_at'] = maps[key]
            g['pal_at'] = maps[key] + 0x900
        elif gmap[0x900:0xB00] != s['map'][0x900:0xB00]:
            pal = gmap[0x900:0xB00]
            if pal not in pals:
                pals[pal] = put(pal)
            g['pal_at'] = pals[pal]
        diff = [i for i in range(TILES) if gtiles[i] != s['tiles'][i]]
        if diff:
            srcs = list(s['srcs'])
            at = store_tiles(gtiles, [i for i in diff if any(gtiles[i])])
            for i in diff:
                srcs[i] = at.get(i)
            g['ops'] = ops_from(srcs)
        s['green'] = g
    stats['green'] = sum(1 for s in slides if 'green' in s)
    stats['green_palettes'] = len(pals)

    # Split each slide's uploads at the original's boundary: "tiles 1" wrote VRAM bytes below
    # $A000 (tiles 0-511) and "tiles 2" the rest, each just after a vertical blank. Doing all of
    # it at "tiles 1" runs past the next vertical blank and costs a frame per slide. Each VRAM
    # byte belongs to one part, and the order within a part is kept, so patches still land on
    # top of their base.
    BOUND = 0xA000
    def split(ops):
        lo, hi = [], []
        for ctl, vword, src, n in ops:
            a = vword * 2
            if a < BOUND:
                n1 = min(n, BOUND - a)
                lo.append((ctl, vword, src, n1))
                if n > n1:
                    hi.append((ctl, BOUND // 2, src + n1 if ctl == 0x01 else src, n - n1))
            else:
                hi.append((ctl, vword, src, n))
        return lo, hi

    # upload tables (one per distinct op list) and the loader, all in one lower half
    tables = {}
    tab_bytes = bytearray()
    def table(ops):
        key = tuple(ops)
        if key not in tables:
            tables[key] = len(tab_bytes)
            for ctl, vram, src, n in ops:
                tab_bytes.extend(bytes([ctl]) + vram.to_bytes(2, 'little') + src.to_bytes(3, 'little') + n.to_bytes(2, 'little'))
            tab_bytes.extend(b'\x00' * 8)
        return tables[key]
    for s in slides:
        lo, hi = split(s['ops'])
        s['table'], s['table2'] = table(lo), table(hi)
        if 'ops' in s.get('green', {}):
            lo, hi = split(s['green']['ops'])
            s['green']['table'], s['green']['table2'] = table(lo), table(hi)
    size = len(tab_bytes) + 0x80
    a = store.alloc(size)
    if a is None:
        raise SystemExit('slides: no room for the upload tables')
    tab_at = cpu(a)
    out[a:a + len(tab_bytes)] = tab_bytes
    ld_at = tab_at + len(tab_bytes)
    code = loader_bytes(tab_at)
    assert len(code) <= 0x80
    out[a + len(tab_bytes):a + len(tab_bytes) + len(code)] = code

    # rewrite each program's uploads
    for s in slides:
        p = s['prog']
        prog = bytes(out[p:p + 0x1000])
        def find(pat, tail=None, start=0):
            i = prog.find(pat, start)
            while i >= 0 and tail is not None and prog[i + 8:i + 8 + len(tail)] != tail:
                i = prog.find(pat, i + 1)
            if i < 0:
                raise SystemExit(f'slides: upload not found in week {s["week"]} slide ${s["P"] | 0x80:02X}')
            return i
        s['at'] = {}
        i = find(PAT_MAP)
        s['at']['map'] = p + i
        out[p + i + 1:p + i + 3] = (s['map_at'] & 0xFFFF).to_bytes(2, 'little')
        out[p + i + 7] = s['map_at'] >> 16
        i = find(PAT_PAL)
        s['at']['pal'] = p + i
        pal = s['map_at'] + 0x900
        out[p + i + 1:p + i + 3] = (pal & 0xFFFF).to_bytes(2, 'little')
        out[p + i + 7] = pal >> 16
        # Each upload ends with A = $01 and X = its length, and the code after relies on A: the
        # fade-in after "tiles 2" counts the brightness up from A. So the replacements leave
        # A and X as the originals did.
        # tiles 1 (22 bytes): LDX #table : JSL loader : LDX #$8000 : LDA #$01, then NOPs
        i = find(PAT_T, T1_TAIL)
        s['at']['t1'] = p + i
        call = (b'\xa2' + (s['table'] & 0xFFFF).to_bytes(2, 'little') + b'\x22' + ld_at.to_bytes(3, 'little')
                + b'\xa2\x00\x80\xa9\x01')
        out[p + i:p + i + 22] = call + b'\xea' * (22 - len(call))
        # tiles 2 (22 bytes): LDX #table2 : JSL loader : LDX #$6000 : LDA #$01, then NOPs
        i = find(PAT_T, T2_TAIL)
        s['at']['t2'] = p + i
        call = (b'\xa2' + (s['table2'] & 0xFFFF).to_bytes(2, 'little') + b'\x22' + ld_at.to_bytes(3, 'little')
                + b'\xa2\x00\x60\xa9\x01')
        out[p + i:p + i + 22] = call + b'\xea' * (22 - len(call))
    stats['tile_ops'] = sum(len(s['ops']) for s in slides)
    stats['list'] = slides
    stats['free'] = store.free()
    stats['store'] = store
    stats['largest'] = store.largest()
    stats['loader'] = ld_at
    stats['tables'] = tab_at
    if verbose:
        print(f"slides: {stats['slides']} slides; tiles stored whole {stats['whole']}, as patches "
              f"{stats['patched']}, same as another {stats['same']}; {stats['shared']} tiles from other slides' "
              f"stretches; {len(maps)} tilemaps; "
              f"{stats['free'] // 1024} KB of the slide area left free"
              + (f"; second versions of {stats['green']} ({stats['green_palettes']} palettes)" if stats['green'] else ''))
    check(out, slides)
    return stats


def check(out, slides):
    """Replay each slide's uploads on a model of VRAM and compare with the original."""
    def read(a, n):
        bank, off = a >> 16, a & 0xFFFF
        fo = ((bank & 0x3F) << 16) + off + (0 if bank >= 0xC0 else 0x400000)
        return bytes(out[fo:fo + n])
    for s in slides:
        vram = bytearray(0x10000)
        for ctl, vword, src, n in s['ops']:
            data = read(src, n) if ctl == 0x01 else read(src, 1) * n
            vram[vword * 2:vword * 2 + n] = data
        want = b''.join(s['tiles'])
        if vram[0x2000:0x2000 + len(want)] != want:
            raise SystemExit(f'slides: week {s["week"]} slide ${s["P"] | 0x80:02X} tiles differ after packing')
        if read(s['map_at'], 0xC00) != s['map']:
            raise SystemExit(f'slides: week {s["week"]} slide ${s["P"] | 0x80:02X} tilemap differs')
        g = s.get('green')
        if g is None:
            continue
        vram = bytearray(0x10000)
        for ctl, vword, src, n in g.get('ops', s['ops']):
            data = read(src, n) if ctl == 0x01 else read(src, 1) * n
            vram[vword * 2:vword * 2 + n] = data
        if vram[0x2000:0x2000 + len(want)] != b''.join(g['tiles']):
            raise SystemExit(f'slides: week {s["week"]} slide ${s["P"] | 0x80:02X}: its second version\'s tiles differ')
        m = read(g.get('map_at', s['map_at']), 0x900) + read(g.get('pal_at', s['map_at'] + 0x900), 0x200) \
            + read(g.get('map_at', s['map_at']) + 0xB00, 0x100)
        if m != g['map']:
            raise SystemExit(f'slides: week {s["week"]} slide ${s["P"] | 0x80:02X}: its second version\'s tilemap differs')
