"""Compare two lockstep.lua result files (Mesen2 .srm). usage: compare.py A.srm B.srm"""
import sys


def load(p):
    d = open(p, 'rb').read()
    if sum(d[:0x1FFC]) & 0xFFFFFFFF != int.from_bytes(d[0x1FFC:0x2000], 'little'):
        sys.exit(f'{p}: results corrupted (checksum mismatch); rerun')
    n = d[0] | d[1] << 8
    s = [(d[2 + i * 4], int.from_bytes(d[3 + i * 4:6 + i * 4], 'little')) for i in range(n)]
    h = [int.from_bytes(d[0x1C00 + i * 4:0x1C04 + i * 4], 'little') for i in range(255)]
    return s, h


def modules(s):
    seq = []
    for m, _ in s:
        if seq and seq[-1][0] == m:
            seq[-1][1] += 16
        else:
            seq.append([m, 16])
    return ' '.join(f'{m:02X}x{f}' for m, f in seq)


a, ha = load(sys.argv[1])
b, hb = load(sys.argv[2])
print('A modules:', modules(a))
print('B modules:', modules(b))
diff = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), None)
print(f'{len(a)} / {len(b)} samples;', 'WRAM identical in every sample' if diff is None and len(a) == len(b)
      else f'first WRAM difference at frame {16 * (diff + 1)}')
sd = next((i for i, (x, y) in enumerate(zip(ha, hb)) if x != y), None)
print('save RAM identical at every check' if sd is None else f'first save RAM difference at frame {512 * (sd + 1)}')
