"""Compressed graphics sheets (banks $91-$96 and others), reached only through the pointer
table in bank $8E: bank part at $8E:8000, high part at $80DF, low part at $81BE, 223 entries
($DF). The decompressor ($8E:9800) reads the stream through [$C8] one byte at a time.

Stream format (ALttP): header byte h; $FF ends the stream. If h & $E0 == $E0 the command is
(h >> 2) & 7 and the length ((h & 3) << 8 | next byte) + 1, else the command is h >> 5 and
the length (h & $1F) + 1. Command 0 copies `length` literal bytes; 1 and 3 take one byte
(fill, increasing fill); 2 takes two (alternating fill); 4-7 take a two-byte offset (copy
from earlier output)."""
import dis65816 as D

TABLE, COUNT = 0x8E8000, 0xDF


def stream_len(rom, pc):
    """Length in bytes of the compressed stream at file offset pc (LoROM image), including the
    $FF terminator. Follows the decompressor's own bank crossing ($FFFF -> next bank $8000)."""
    def nxt(p):
        p += 1
        return p
    p = pc
    while True:
        h = rom[p]; p += 1
        if h == 0xFF:
            return p - pc
        if h & 0xE0 == 0xE0:
            cmd = (h >> 2) & 7
            n = ((h & 3) << 8 | rom[p]) + 1; p += 1
        else:
            cmd = h >> 5
            n = (h & 0x1F) + 1
        p += n if cmd == 0 else (1 if cmd in (1, 3) else 2)


def sheets(rom, table=TABLE):
    """[(index, snes address, file offset, length)] for every table entry pointing into ROM."""
    t = D.lorom_pc(table)
    out = []
    for i in range(COUNT):
        a = rom[t + i] << 16 | rom[t + COUNT + i] << 8 | rom[t + 2 * COUNT + i]
        if not D.is_rom(a) or (a & 0xFFFF) < 0x8000:
            out.append((i, a, None, 0))
            continue
        p = D.lorom_pc(a)
        out.append((i, a, p, stream_len(rom, p)))
    return out


RAW = range(0x73, 0x7F)          # uncompressed 3bpp sheets, $600 bytes each ($90:F000-$91:B7FF)
BANKS = range(0x11, 0x17)        # LoROM banks $91-$96: nothing but sheets is read there


def sheet_data(rom, i, p, n):
    return bytes(rom[p:p + 0x600]) if i in RAW else bytes(rom[p:p + n])


def decompress(data, p=0):
    """The bytes the stream at data[p] decompresses to (no bank crossing: a stream read from a
    ROM image must not cross one)."""
    out = bytearray()
    while True:
        h = data[p]; p += 1
        if h == 0xFF:
            return bytes(out)
        if h & 0xE0 == 0xE0:
            cmd = (h >> 2) & 7
            n = ((h & 3) << 8 | data[p]) + 1; p += 1
        else:
            cmd = h >> 5
            n = (h & 0x1F) + 1
        if cmd == 0:
            out += data[p:p + n]; p += n
        elif cmd == 1:
            out += bytes([data[p]]) * n; p += 1
        elif cmd == 2:
            out += bytes(data[p + (k & 1)] for k in range(n)); p += 2
        elif cmd == 3:
            out += bytes((data[p] + k) & 0xFF for k in range(n)); p += 1
        else:
            o = data[p] | data[p + 1] << 8; p += 2
            for k in range(n):
                out.append(out[o + k])


def store(data):
    """A stream of short literal copies (command 0, up to $20 bytes each) that decompresses to
    data. No long headers: the decompressor's long-header path at $8E:9829 is hooked."""
    out = bytearray()
    for k in range(0, len(data), 0x20):
        part = data[k:k + 0x20]
        out += bytes([len(part) - 1]) + part
    return bytes(out + b'\xff')


def move_week4(out, W4, store, cpu, freed):
    """Move week 4's compressed sheets that have any byte in the banks of freed (LoROM bank ->
    first free offset) to free space (store.alloc / cpu), so other weeks' banks can use that
    space, and point week 4's table at them. Returns {old address: new address}, the sheet
    count and the bytes moved."""
    t = D.lorom_pc(TABLE)
    moved, nbytes = {}, 0
    for i, a, p, n in sheets(W4.rom):
        if p is None or i in RAW:
            continue
        if not any(b in freed and (p + n - 1 >= b * 0x8000 + freed[b]) and p < (b + 1) * 0x8000
                   for b in range(p >> 15, ((p + n - 1) >> 15) + 1)):
            continue
        if a not in moved:
            d = sheet_data(W4.rom, i, p, n)
            fo = store.alloc(len(d))
            if fo is None:
                raise SystemExit(f'gfxsheets: no room for week 4\'s sheet {i:02X} ({len(d)} bytes)')
            out[fo:fo + len(d)] = d
            moved[a] = cpu(fo); nbytes += len(d)
        new = moved[a]
        for part, v in ((0, new >> 16), (COUNT, new >> 8 & 0xFF), (2 * COUNT, new & 0xFF)):
            out[W4.file_offset(t + part + i)] = v
    return moved, len(moved), nbytes


def relocate(out, W4, WN, store, cpu, moved4=None):
    """Point week N's sheet table at week 4's copy of every sheet week 4 also has, store the
    rest in free space (store.alloc / cpu from slides.py), and clear week N's banks $91-$96
    (filled with STP, so a stray read halts at once). Returns (shared, stored, bytes)."""
    w4 = {}
    for i, a, p, n in sheets(W4.rom):
        if p is not None:
            w4.setdefault(sheet_data(W4.rom, i, p, n), (moved4 or {}).get(a, a | 0x800000))
    table = getattr(WN, 'tables', {}).get(TABLE, TABLE)     # moved (build_merged.TABLE_MOVES)
    t = D.lorom_pc(table)
    placed, shared, stored, nbytes = {}, 0, 0, 0
    for i, a, p, n in sheets(WN.rom, table):
        if p is None:
            continue
        d = sheet_data(WN.rom, i, p, n)
        if d in w4:
            new = w4[d]; shared += 1
        elif d in placed:
            new = placed[d]
        else:
            fo = store.alloc(len(d))
            if fo is None:
                raise SystemExit(f'gfxsheets: no room for sheet {i:02X} ({len(d)} bytes)')
            out[fo:fo + len(d)] = d
            new = placed[d] = cpu(fo); stored += 1; nbytes += len(d)
        for part, v in ((0, new >> 16), (COUNT, new >> 8 & 0xFF), (2 * COUNT, new & 0xFF)):
            o = WN.image_offset(t + part + i)
            if o is None:
                raise SystemExit('gfxsheets: the sheet table is not in the image')
            out[o] = v
    for b in BANKS:
        o = WN.file_offset(b * 0x8000)
        if o is not None:
            out[o:o + 0x8000] = b'\xdb' * 0x8000
    return shared, stored, nbytes
