"""Preflight for the sweeps: check that the dispatcher and room-hook addresses given for a
merged image hold the same code as the original week's $80:8136 and $82:D00A.

    python3 preflight.py ORIGINAL MERGED DISPATCH ROOMHOOK

Exits 1 with a message if they don't (for example when the window banks moved after a
rebuild and the addresses are stale). Takes well under a second, so a wrong address fails
before any emulator starts.
"""
import sys

N = 8  # bytes compared from each address on (the bytes before $8136 are a bank table)


def lorom(a):
    return ((a >> 16) & 0x7F) * 0x8000 + (a & 0xFFFF) - 0x8000


def exhirom(a):
    b = a >> 16
    return ((b & 0x3F) << 16 | a & 0xFFFF) + (0 if b >= 0x80 else 0x400000)


def main():
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    orig = open(sys.argv[1], 'rb').read()
    orig = orig[len(orig) % 0x8000:]  # copier header
    merged = open(sys.argv[2], 'rb').read()
    bad = []
    for name, home, arg in (('dispatch', 0x808136, sys.argv[3]), ('roomhook', 0x82D00A, sys.argv[4])):
        a = int(arg, 16)
        want = orig[lorom(home):lorom(home) + N]
        got = merged[exhirom(a):exhirom(a) + N]
        if want != got:
            bad.append(f'{name} ${a:06X} holds {got.hex()}, expected {want.hex()} (original ${home:06X})')
    if bad:
        sys.exit('preflight FAILED: ' + '; '.join(bad))
    print('preflight ok')


if __name__ == '__main__':
    main()
