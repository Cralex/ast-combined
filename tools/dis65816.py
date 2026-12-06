"""65816 disassembler driven by Mesen2 CDL files.

usage:
  dis65816.py ROM.smc CDL [CDL ...] [--out listing.asm] [--refs refs.tsv]

The ROM may carry a 512-byte copier header.  Several CDL files for the same ROM are OR-merged.
Instruction starts come from the CDL: Mesen marks every byte the CPU fetched as code (0x01) and
records the M/X flags (0x20/0x10) that were active at the time, so each code run can be swept
linearly with the correct operand sizes.

Besides a listing, the tool writes every *bank reference* it can see in the code: long
addressing operands, JSL/JML targets, and immediate values that are later used as a bank
byte (written to a pointer's bank byte or pushed and pulled into DB).  These are the
places a merged engine has to make week-aware.
"""
import sys, zlib, argparse

# --- opcode table -----------------------------------------------------------------------------
# addressing modes -> (operand size, format)  'M' / 'X' = size depends on flag
MODES = {
    'imp': (0, '{m}'), 'acc': (0, '{m} A'),
    'imm8': (1, '{m} #${o:02X}'), 'immM': ('M', None), 'immX': ('X', None),
    'dp': (1, '{m} ${o:02X}'), 'dpx': (1, '{m} ${o:02X},X'), 'dpy': (1, '{m} ${o:02X},Y'),
    'dpi': (1, '{m} (${o:02X})'), 'dpxi': (1, '{m} (${o:02X},X)'), 'dpiy': (1, '{m} (${o:02X}),Y'),
    'dpil': (1, '{m} [${o:02X}]'), 'dpily': (1, '{m} [${o:02X}],Y'),
    'sr': (1, '{m} ${o:02X},S'), 'sriy': (1, '{m} (${o:02X},S),Y'),
    'abs': (2, '{m} ${o:04X}'), 'absx': (2, '{m} ${o:04X},X'), 'absy': (2, '{m} ${o:04X},Y'),
    'absi': (2, '{m} (${o:04X})'), 'absxi': (2, '{m} (${o:04X},X)'), 'absil': (2, '{m} [${o:04X}]'),
    'long': (3, '{m} ${o:06X}'), 'longx': (3, '{m} ${o:06X},X'),
    'rel8': (1, None), 'rel16': (2, None), 'bm': (2, None),
}
_T = """
00 BRK imm8|01 ORA dpxi|02 COP imm8|03 ORA sr|04 TSB dp|05 ORA dp|06 ASL dp|07 ORA dpil
08 PHP imp|09 ORA immM|0A ASL acc|0B PHD imp|0C TSB abs|0D ORA abs|0E ASL abs|0F ORA long
10 BPL rel8|11 ORA dpiy|12 ORA dpi|13 ORA sriy|14 TRB dp|15 ORA dpx|16 ASL dpx|17 ORA dpily
18 CLC imp|19 ORA absy|1A INC acc|1B TCS imp|1C TRB abs|1D ORA absx|1E ASL absx|1F ORA longx
20 JSR abs|21 AND dpxi|22 JSL long|23 AND sr|24 BIT dp|25 AND dp|26 ROL dp|27 AND dpil
28 PLP imp|29 AND immM|2A ROL acc|2B PLD imp|2C BIT abs|2D AND abs|2E ROL abs|2F AND long
30 BMI rel8|31 AND dpiy|32 AND dpi|33 AND sriy|34 BIT dpx|35 AND dpx|36 ROL dpx|37 AND dpily
38 SEC imp|39 AND absy|3A DEC acc|3B TSC imp|3C BIT absx|3D AND absx|3E ROL absx|3F AND longx
40 RTI imp|41 EOR dpxi|42 WDM imm8|43 EOR sr|44 MVP bm|45 EOR dp|46 LSR dp|47 EOR dpil
48 PHA imp|49 EOR immM|4A LSR acc|4B PHK imp|4C JMP abs|4D EOR abs|4E LSR abs|4F EOR long
50 BVC rel8|51 EOR dpiy|52 EOR dpi|53 EOR sriy|54 MVN bm|55 EOR dpx|56 LSR dpx|57 EOR dpily
58 CLI imp|59 EOR absy|5A PHY imp|5B TCD imp|5C JML long|5D EOR absx|5E LSR absx|5F EOR longx
60 RTS imp|61 ADC dpxi|62 PER rel16|63 ADC sr|64 STZ dp|65 ADC dp|66 ROR dp|67 ADC dpil
68 PLA imp|69 ADC immM|6A ROR acc|6B RTL imp|6C JMP absi|6D ADC abs|6E ROR abs|6F ADC long
70 BVS rel8|71 ADC dpiy|72 ADC dpi|73 ADC sriy|74 STZ dpx|75 ADC dpx|76 ROR dpx|77 ADC dpily
78 SEI imp|79 ADC absy|7A PLY imp|7B TDC imp|7C JMP absxi|7D ADC absx|7E ROR absx|7F ADC longx
80 BRA rel8|81 STA dpxi|82 BRL rel16|83 STA sr|84 STY dp|85 STA dp|86 STX dp|87 STA dpil
88 DEY imp|89 BIT immM|8A TXA imp|8B PHB imp|8C STY abs|8D STA abs|8E STX abs|8F STA long
90 BCC rel8|91 STA dpiy|92 STA dpi|93 STA sriy|94 STY dpx|95 STA dpx|96 STX dpy|97 STA dpily
98 TYA imp|99 STA absy|9A TXS imp|9B TXY imp|9C STZ abs|9D STA absx|9E STZ absx|9F STA longx
A0 LDY immX|A1 LDA dpxi|A2 LDX immX|A3 LDA sr|A4 LDY dp|A5 LDA dp|A6 LDX dp|A7 LDA dpil
A8 TAY imp|A9 LDA immM|AA TAX imp|AB PLB imp|AC LDY abs|AD LDA abs|AE LDX abs|AF LDA long
B0 BCS rel8|B1 LDA dpiy|B2 LDA dpi|B3 LDA sriy|B4 LDY dpx|B5 LDA dpx|B6 LDX dpy|B7 LDA dpily
B8 CLV imp|B9 LDA absy|BA TSX imp|BB TYX imp|BC LDY absx|BD LDA absx|BE LDX absy|BF LDA longx
C0 CPY immX|C1 CMP dpxi|C2 REP imm8|C3 CMP sr|C4 CPY dp|C5 CMP dp|C6 DEC dp|C7 CMP dpil
C8 INY imp|C9 CMP immM|CA DEX imp|CB WAI imp|CC CPY abs|CD CMP abs|CE DEC abs|CF CMP long
D0 BNE rel8|D1 CMP dpiy|D2 CMP dpi|D3 CMP sriy|D4 PEI dp|D5 CMP dpx|D6 DEC dpx|D7 CMP dpily
D8 CLD imp|D9 CMP absy|DA PHX imp|DB STP imp|DC JML absil|DD CMP absx|DE DEC absx|DF CMP longx
E0 CPX immX|E1 SBC dpxi|E2 SEP imm8|E3 SBC sr|E4 CPX dp|E5 SBC dp|E6 INC dp|E7 SBC dpil
E8 INX imp|E9 SBC immM|EA NOP imp|EB XBA imp|EC CPX abs|ED SBC abs|EE INC abs|EF SBC long
F0 BEQ rel8|F1 SBC dpiy|F2 SBC dpi|F3 SBC sriy|F4 PEA abs|F5 SBC dpx|F6 INC dpx|F7 SBC dpily
F8 SED imp|F9 SBC absy|FA PLX imp|FB XCE imp|FC JSR absxi|FD SBC absx|FE INC absx|FF SBC longx
"""
OPS = {}
for cell in _T.replace('\n', '|').split('|'):
    cell = cell.strip()
    if cell:
        h, m, mode = cell.split()
        OPS[int(h, 16)] = (m, mode)
assert len(OPS) == 256

CODE, DATA, JUMP, SUB, XF, MF = 0x01, 0x02, 0x04, 0x08, 0x10, 0x20


def lorom_pc(addr):
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def lorom_snes(pc):
    return 0x800000 | ((pc >> 15) << 16) | 0x8000 | (pc & 0x7FFF)


def is_rom(addr):
    """True if a 24-bit address is LoROM cartridge ROM (not WRAM / registers / SRAM)."""
    bank, off = addr >> 16, addr & 0xFFFF
    if bank in (0x7E, 0x7F):
        return False
    return off >= 0x8000


def load(rom_path, cdl_paths):
    rom = open(rom_path, 'rb').read()
    if len(rom) % 0x8000 == 512:
        rom = rom[512:]
    crc = zlib.crc32(rom)
    cdl = bytearray(len(rom))
    for p in cdl_paths:
        d = open(p, 'rb').read()
        if d[:5] != b'CDLv2' or int.from_bytes(d[5:9], 'little') != crc:
            sys.exit(f'{p}: not a CDL for this ROM')
        for i, b in enumerate(d[9:]):
            cdl[i] |= b
    return rom, cdl


def decode(rom, pc, flags):
    op = rom[pc]
    m, mode = OPS[op]
    size, fmt = MODES[mode]
    if size == 'M':
        size = 1 if flags & MF else 2
    elif size == 'X':
        size = 1 if flags & XF else 2
    operand = int.from_bytes(rom[pc + 1:pc + 1 + size], 'little') if size else None
    return op, m, mode, 1 + size, operand


def fmt_ins(m, mode, length, operand, addr):
    if mode in ('immM', 'immX'):
        return f'{m} #${operand:0{2 * (length - 1)}X}'
    if mode == 'rel8':
        t = (addr & 0xFF0000) | ((addr + 2 + (operand - 256 if operand > 127 else operand)) & 0xFFFF)
        return f'{m} ${t & 0xFFFF:04X}'
    if mode == 'rel16':
        t = (addr & 0xFF0000) | ((addr + 3 + (operand - 65536 if operand > 32767 else operand)) & 0xFFFF)
        return f'{m} ${t & 0xFFFF:04X}'
    if mode == 'bm':
        return f'{m} ${operand & 0xFF:02X},${operand >> 8:02X}'
    return MODES[mode][1].format(m=m, o=operand)


def sweep(rom, cdl):
    """Yield (pc, flags, op, mnemonic, mode, length, operand) for every logged instruction."""
    pc, n = 0, len(rom)
    while pc < n:
        f = cdl[pc]
        if not f & CODE:
            pc += 1
            continue
        op, m, mode, length, operand = decode(rom, pc, f)
        # Operand bytes are also flagged as code; stop if the decoded length runs past the run.
        if any(not cdl[pc + k] & CODE for k in range(1, length) if pc + k < n):
            yield (pc, f, op, '???', 'imp', 1, None)
            pc += 1
            continue
        yield (pc, f, op, m, mode, length, operand)
        pc += length


BANK_SINKS_DP = {0x02, 0x05, 0x08, 0x0B, 0x0E, 0x72, 0x7E, 0xC2, 0xC4, 0xCA, 0xB9}


def find_refs(ins):
    """Classify bank references. Returns list of (pc, kind, value, text)."""
    refs = []
    for i, (pc, f, op, m, mode, length, operand) in enumerate(ins):
        addr = lorom_snes(pc)
        if mode in ('long', 'longx') and m not in ('???',):
            if is_rom(operand):
                kind = 'jsl' if m == 'JSL' else 'jml' if m == 'JML' else 'long'
                refs.append((pc, kind, operand, fmt_ins(m, mode, length, operand, addr)))
        elif mode in ('immM', 'imm8') and m == 'LDA' or (mode == 'immX' and m in ('LDX', 'LDY')):
            # immediate bank byte: look ahead a few instructions for the value being used as a bank
            val = operand & 0xFF if length == 2 else operand
            for j in range(i + 1, min(i + 4, len(ins))):
                _, _, op2, m2, mode2, l2, o2 = ins[j]
                if m2 == 'PHA' and j + 1 < len(ins) and ins[j + 1][3] == 'PLB':
                    refs.append((pc, 'db', val, 'LDA #$%02X / PHA / PLB' % (val & 0xFF)))
                    break
                if m2 in ('STA', 'STX', 'STY') and mode2 == 'dp' and o2 in BANK_SINKS_DP and length == 2:
                    if 0x80 <= val <= 0xFF or val < 0x7E:
                        refs.append((pc, 'bankbyte', val, f'#${val:02X} -> ${o2:02X}'))
                    break
                if m2 in ('JSR', 'JSL', 'RTS', 'RTL', 'JMP', 'BRA'):
                    break
        elif m == 'PEA' and is_rom(operand << 8 & 0xFF0000 | 0x8000) and (operand >> 8) == (operand & 0xFF):
            refs.append((pc, 'pea-db', operand, f'PEA ${operand:04X}'))
    return refs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('rom')
    ap.add_argument('cdl', nargs='+')
    ap.add_argument('--out')
    ap.add_argument('--refs')
    a = ap.parse_args()
    rom, cdl = load(a.rom, a.cdl)
    ins = list(sweep(rom, cdl))
    bad = sum(1 for x in ins if x[3] == '???')
    if a.out:
        with open(a.out, 'w') as fo:
            last_bank = None
            for pc, f, op, m, mode, length, operand in ins:
                addr = lorom_snes(pc)
                if addr >> 16 != last_bank:
                    fo.write(f'\n; ==== bank ${addr >> 16:02X} ====\n')
                    last_bank = addr >> 16
                tag = ('S' if f & SUB else ' ') + ('J' if f & JUMP else ' ')
                mx = ('m' if f & MF else 'M') + ('x' if f & XF else 'X')
                b = rom[pc:pc + length].hex(' ')
                text = '???' if m == '???' else fmt_ins(m, mode, length, operand, addr)
                fo.write(f'{addr:06X} {tag} {mx}  {b:<12} {text}\n')
    refs = find_refs(ins)
    if a.refs:
        with open(a.refs, 'w') as fo:
            fo.write('addr\tkind\tvalue\ttext\n')
            for pc, kind, val, text in refs:
                fo.write(f'{lorom_snes(pc):06X}\t{kind}\t{val:06X}\t{text}\n')
    from collections import Counter
    print(f'instructions {len(ins)}  undecodable {bad}  bank refs {len(refs)}', dict(Counter(k for _, k, _, _ in refs)))


if __name__ == '__main__':
    main()
