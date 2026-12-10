"""Proof of concept: convert one week's 4 MB LoROM image into an 8 MB ExHiROM image that should
play identically, with the layout the merged ROM will use.

usage: build_exhirom.py ROM CDL... --out build/ast_w4_exhirom.sfc

Layout (file offsets of the 8 MB image; "LoROM bank n" = 32 KB at n*0x8000 of the source):
  0x000000 + n*0x10000 + 0x8000  LoROM bank n (n < 0x40)   CPU $80+n:8000 (also $C0+n:8000)
  0x400000 + n*0x10000 + 0x8000  LoROM bank n again         CPU $00+n:8000, so code that uses
                                  the $00-$3F mirror banks keeps working (also $40+n:8000)
  0x400000 + n*0x10000           LoROM bank $40+n (intro)   CPU $40+n:0000-7FFF
  CPU $00:FFC0 (0x40FFC0)        header, map mode $35 (ExHiROM, FastROM)

Code rewrites (found from the code/data logs plus extend.py's static pass):
  - save RAM: LoROM $70:xxxx -> ExHiROM $A0:6000 + (xxxx & $1FFF) (8 KB, same mirroring)
  - the save routine that sets DB=$70 and uses short addresses
  - the intro/ending slideshow moves from $C0+n:8000-FFFF to $40+n:0000-7FFF
"""
import sys, argparse
sys.path.insert(0, __file__.rsplit('/', 1)[0])
import dis65816 as D
import extend as E

INTRO_FIRST = 0x40           # LoROM banks >= $40 hold the fan-made intro/ending
MAIN_BANKS = 0x40


def file_offsets(pc):
    """All places in the 8 MB image that hold the byte at LoROM file offset pc."""
    bank, off = pc >> 15, pc & 0x7FFF
    if bank < MAIN_BANKS:
        return [bank * 0x10000 + 0x8000 + off, 0x400000 + bank * 0x10000 + 0x8000 + off]
    return [0x400000 + (bank - INTRO_FIRST) * 0x10000 + off]


def is_intro_addr(a):
    b = a >> 16
    return (0xC0 <= b <= 0xFF or 0x40 <= b <= 0x7D) and (a & 0xFFFF) >= 0x8000


def intro_addr(a):
    """Old CPU address in the intro region -> new CPU address."""
    return ((a >> 16) & 0x7F) << 16 | ((a & 0xFFFF) - 0x8000)


def sram_addr(a):
    return 0xA00000 | 0x6000 | (a & 0x1FFF)


class Patcher:
    def __init__(self, out):
        self.out, self.n = out, 0

    def operand(self, ins, value):
        pc, f, op, m, mode, length, operand = ins
        for o in file_offsets(pc):
            self.out[o + 1:o + length] = value.to_bytes(length - 1, 'little')
        self.n += 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('rom'); ap.add_argument('cdl', nargs='+')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    rom, cdl = D.load(a.rom, a.cdl)
    if len(rom) != 0x400000:
        sys.exit('expected a 4 MB LoROM image')

    # entry points the logs may lack: every intro slide's code, and a save-clearing routine
    seeds = [(b * 0x8000 + 0x7000, D.MF | D.XF) for b in range(INTRO_FIRST, 0x80)
             if rom[b * 0x8000 + 0x7000:b * 0x8000 + 0x7003] == b'\x78\x18\xfb']
    seeds.append((D.lorom_pc(0xA48820), D.MF | D.XF))
    cdl, added = E.extend(rom, cdl, seeds)
    ins = list(D.sweep(rom, cdl))
    print(f'{len(ins)} instructions ({added} found statically)')

    out = bytearray(b'\xff' * 0x800000)
    for n in range(0x80):
        src = rom[n * 0x8000:(n + 1) * 0x8000]
        for o in file_offsets(n * 0x8000):
            out[o:o + 0x8000] = src
    P = Patcher(out)
    counts = {}

    def note(k):
        counts[k] = counts.get(k, 0) + 1

    # --- save RAM ---
    for x in ins:
        pc, f, op, m, mode, length, operand = x
        if mode in ('long', 'longx') and 0x70 <= (operand >> 16) <= 0x7D and (operand & 0xFFFF) < 0x8000:
            P.operand(x, sram_addr(operand)); note('sram long')
    # the routine at $80:8996 sets DB=$70 (LDA #$70 : PHA : PLB) until its PLB at $80:89E1
    lo, hi = D.lorom_pc(0x808998), D.lorom_pc(0x8089E1)
    for x in ins:
        pc, f, op, m, mode, length, operand = x
        if pc == lo and m == 'LDA' and operand == 0x70:
            P.operand(x, 0xA0); note('sram DB')
        elif lo < pc < hi and mode in ('abs', 'absx', 'absy') and operand < 0x8000:
            P.operand(x, 0x6000 | (operand & 0x1FFF)); note('sram DB-relative')

    # pointer tables (24-bit) into save RAM, used by file select via STA [$00] / [$0C]
    for t in range(0x8CEA12, 0x8CEA2A, 3):
        pc = D.lorom_pc(t)
        v = int.from_bytes(rom[pc:pc + 3], 'little')
        if v >> 16 != 0x70:
            sys.exit(f'unexpected save pointer table contents at {t:06X}: {v:06X}')
        for o in file_offsets(pc):
            out[o:o + 3] = sram_addr(v).to_bytes(3, 'little')
        note('sram pointer table')

    # --- intro/ending relocation ---
    for k, x in enumerate(ins):
        pc, f, op, m, mode, length, operand = x
        intro = (pc >> 15) >= INTRO_FIRST
        if mode in ('long',) and m in ('JML', 'JSL') and is_intro_addr(operand):
            P.operand(x, intro_addr(operand)); note('intro jump')
        elif intro and m in ('JSR', 'JMP') and mode == 'abs' and operand >= 0x8000:
            P.operand(x, operand - 0x8000); note('intro jsr/jmp')
        elif intro and m in ('LDA', 'LDX', 'LDY') and mode.startswith('imm') and k + 1 < len(ins):
            nxt = ins[k + 1]
            if nxt[3] in ('STA', 'STX', 'STY') and nxt[6] is not None and 0x4300 <= nxt[6] < 0x4380:
                reg = nxt[6] & 0xF
                if reg == 4 and (0xC0 <= operand <= 0xFF or 0x40 <= operand <= 0x7D):
                    P.operand(x, operand & 0x7F); note('intro DMA bank')
                elif reg == 2 and operand >= 0x8000:
                    P.operand(x, operand - 0x8000); note('intro DMA address')
        if intro and mode in ('abs', 'absx', 'absy') and operand is not None and operand >= 0x8000 \
                and m not in ('JSR', 'JMP'):
            sys.exit(f'unexpected ROM data access in intro code at {D.lorom_snes(pc):06X}')

    # --- header and vectors ---
    for base in (0x40FFC0, 0x00FFC0):       # CPU $00:FFC0 (ExHiROM header) and its old LoROM copy
        out[base + 0x15] = 0x35              # map mode: ExHiROM, FastROM
        out[base + 0x17] = 0x0D              # ROM size: 8 MB
        out[base + 0x1C:base + 0x20] = b'\xff\xff\x00\x00'
    s = sum(out) & 0xFFFF
    for base in (0x40FFC0, 0x00FFC0):
        out[base + 0x1C:base + 0x20] = ((s ^ 0xFFFF).to_bytes(2, 'little') + s.to_bytes(2, 'little'))
    open(a.out, 'wb').write(out)
    for k, v in counts.items():
        print(f'  {k:20s}{v}')
    print(f'wrote {a.out} (checksum {s:04X})')


if __name__ == '__main__':
    main()
