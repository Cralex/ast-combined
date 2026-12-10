"""Decode readers.lua output. usage: readers.py RESULT.srm [...] -> reader PC, bank, lowest offset, count"""
import sys, collections
rows = collections.OrderedDict()
for p in sys.argv[1:]:
    d = open(p, 'rb').read()
    n = d[0] | d[1] << 8
    for i in range(n):
        o = 2 + i * 8
        pc = int.from_bytes(d[o:o + 3], 'little'); bank = d[o + 3]
        lo = d[o + 4] | d[o + 5] << 8; cnt = d[o + 6] | d[o + 7] << 8
        k = (pc, bank)
        if k in rows:
            rows[k] = (min(rows[k][0], lo), rows[k][1] + cnt)
        else:
            rows[k] = (lo, cnt)
for (pc, bank), (lo, cnt) in sorted(rows.items(), key=lambda x: (x[0][1], x[0][0])):
    print(f'{pc:06X}  ${bank:02X}:{lo:04X}  {cnt}')
