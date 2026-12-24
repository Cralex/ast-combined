"""Keep FastROM on during play.

The game sets $420D (MEMSEL) to 1 at reset ($80:8073). Every slideshow program clears it with
the other CPU registers (the run of STA $4200-$420D with A = 0, e.g. $C1:F10D), and the slides
need that: with FastROM on, the intro slideshow ignores Start (the original week 4, patched to
skip the clear, played the whole show, 2000 frames, instead of skipping it at frame 429).

The game turns it back on when a slideshow returns through $9C:D21B (LDA #$01 : STA $420D
before re-enabling NMI), but not through the intro's return at $A8:8676 (PLA : PLP : LDA #$81 :
STA $4200 : JML $9C:C097), which only re-enables NMI. So all four weeks play at 2.68 MHz after
the intro. That JML is pointed at a stub that also sets $420D: in busy rooms the game then
needs about 17% less CPU time for code in banks $80-$FF.

usage: fastrom.py IN OUT   (patch a copy of any week's original ROM, for comparison runs)
"""
import re
import sys

# the end of the intro slideshow's return to the game, up to the JML's operand (Conn's MSU-1
# dub, tools/msu.py, puts STZ $2006 before the JML)
RETURN = re.compile(rb'\x68\x28\xa9\x81\x8d\x00\x42(?:\x9c\x06\x20)?\x5c')


def patch(buf, alloc):
    """Point every such return's JML at a stub: LDA #$01 : STA $420D : LDA #$81 : JML target
    (A as the return left it). alloc(size) -> (file offset, CPU address). Returns the stubs'
    CPU addresses."""
    done = []
    for m in list(RETURN.finditer(buf)):
        j = m.end()
        tgt = bytes(buf[j:j + 3])
        stub = b'\xa9\x01\x8d\x0d\x42\xa9\x81\x5c' + tgt
        o, cpu = alloc(len(stub))
        buf[o:o + len(stub)] = stub
        buf[j:j + 3] = cpu.to_bytes(3, 'little')
        done.append(cpu)
    return done


def _lorom_alloc(buf, hdr):
    """Free space for a stub in an original (LoROM, maybe headered) ROM: the end of the last run
    of at least 64 $FF bytes in the main game's banks ($80-$BF)."""
    run, best = 0, None
    for p in range(hdr, hdr + 0x200000):
        run = run + 1 if buf[p] == 0xFF and (p - hdr) & 0x7FFF else 0
        if run >= 64:
            best = p
    if best is None:
        sys.exit('no free space')

    def alloc(size):
        nonlocal best
        o = best - 8 - size + 1
        best = o - 1
        return o, (0x80 + ((o - hdr) >> 15)) << 16 | ((o - hdr) & 0x7FFF) | 0x8000
    return alloc


if __name__ == '__main__':
    src, dst = sys.argv[1:3]
    d = bytearray(open(src, 'rb').read())
    hdr = len(d) % 0x8000
    s = patch(d, _lorom_alloc(d, hdr))
    print(f'{len(s)} returns patched: ' + ' '.join(f'${a:06X}' for a in s))
    open(dst, 'wb').write(d)
