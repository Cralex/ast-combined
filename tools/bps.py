"""BPS patches (the format of beat/Flips), for the web patcher (tools/make_release.py web).

encode(source, target) finds where the target's bytes are in the source (any offset) or repeat
earlier target bytes, and stores the rest as they are. apply(source, patch) is the reverse, as
web/patcher.js does it; both check the CRC32s the format carries.
"""
import struct
import zlib

KEY = 16          # bytes a match is looked up by
STRIDE = 8        # source positions indexed (a match of KEY + STRIDE - 1 bytes is always found)
MIN_RUN = 24      # repeated bytes worth a TargetCopy


def varint(n):
    out = bytearray()
    while True:
        x = n & 0x7F
        n >>= 7
        if n == 0:
            out.append(x | 0x80)
            return bytes(out)
        out.append(x)
        n -= 1


def signed(n):
    return varint(abs(n) << 1 | (n < 0))


def same(a, ai, b, bi, limit):
    """How many bytes a[ai:] and b[bi:] have in common, up to limit."""
    n, step = 0, 4096
    while n < limit:
        k = min(step, limit - n)
        if a[ai + n:ai + n + k] == b[bi + n:bi + n + k]:
            n += k
            step *= 2
        elif k == 1:
            break
        else:
            step = max(1, k // 2)
    return n


def encode(source, target):
    source, target = bytes(source), bytes(target)
    index = {}
    for p in range(0, len(source) - KEY + 1, STRIDE):
        index.setdefault(source[p:p + KEY], p)
    out = bytearray(b'BPS1' + varint(len(source)) + varint(len(target)) + varint(0))
    src_rel = tgt_rel = 0
    lit = 0                         # start of the pending literal bytes
    i, n = 0, len(target)

    def flush(upto):
        nonlocal lit
        if upto > lit:
            out.extend(varint((upto - lit - 1) << 2 | 1))
            out.extend(target[lit:upto])
        lit = upto

    while i < n:
        best_len, best = 0, None
        # the same offset in the source (SourceRead: no offset to store)
        if i < len(source):
            k = same(source, i, target, i, min(n, len(source)) - i)
            if k >= 8:
                best_len, best = k, ('read', i)
        # a repeat of the byte before (fill)
        if i and target[i] == target[i - 1]:
            k = same(target, i - 1, target, i, n - i)
            if k >= MIN_RUN and k > best_len:
                best_len, best = k, ('tcopy', i - 1)
        # anywhere in the source, a few positions back as the index is sparse
        for d in range(STRIDE):
            p = index.get(target[i + d:i + d + KEY]) if i + d + KEY <= n else None
            if p is not None and p >= d:
                p -= d
                k = same(source, p, target, i, min(n - i, len(source) - p))
                if k > best_len:
                    best_len, best = k, ('scopy', p)
                if k >= KEY:
                    break
        if best is None or best_len < (8 if best[0] == 'read' else KEY if best[0] == 'scopy' else MIN_RUN):
            i += 1
            continue
        # take matching bytes back from the pending literals
        kind, p = best
        if kind in ('read', 'scopy'):
            while i > lit and p > 0 and source[p - 1] == target[i - 1]:
                i -= 1; p -= 1; best_len += 1
        flush(i)
        if kind == 'read':
            out.extend(varint((best_len - 1) << 2 | 0))
        elif kind == 'scopy':
            out.extend(varint((best_len - 1) << 2 | 2) + signed(p - src_rel))
            src_rel = p + best_len
        else:
            out.extend(varint((best_len - 1) << 2 | 3) + signed(p - tgt_rel))
            tgt_rel = p + best_len
        i += best_len
        lit = i
    flush(n)
    out.extend(struct.pack('<II', zlib.crc32(source), zlib.crc32(target)))
    out.extend(struct.pack('<I', zlib.crc32(out)))
    return bytes(out)


def apply(source, patch):
    assert patch[:4] == b'BPS1', 'not a BPS patch'
    assert zlib.crc32(patch[:-4]) == struct.unpack('<I', patch[-4:])[0], 'the patch is damaged'
    pos = 4

    def num():
        nonlocal pos
        data, shift = 0, 1
        while True:
            x = patch[pos]; pos += 1
            data += (x & 0x7F) * shift
            if x & 0x80:
                return data
            shift <<= 7
            data += shift

    ssize, tsize, msize = num(), num(), num()
    pos += msize
    s_crc, t_crc = struct.unpack('<II', patch[-12:-4])
    assert len(source) == ssize and zlib.crc32(source) == s_crc, 'wrong source'
    out = bytearray(tsize)
    o = src_rel = tgt_rel = 0
    end = len(patch) - 12
    while pos < end:
        d = num()
        cmd, length = d & 3, (d >> 2) + 1
        if cmd == 0:
            out[o:o + length] = source[o:o + length]
        elif cmd == 1:
            out[o:o + length] = patch[pos:pos + length]; pos += length
        elif cmd == 2:
            v = num(); src_rel += -(v >> 1) if v & 1 else v >> 1
            out[o:o + length] = source[src_rel:src_rel + length]; src_rel += length
        else:
            v = num(); tgt_rel += -(v >> 1) if v & 1 else v >> 1
            for k in range(length):
                out[o + k] = out[tgt_rel + k]
            tgt_rel += length
        o += length
    assert zlib.crc32(out) == t_crc, 'the result is wrong'
    return bytes(out)
