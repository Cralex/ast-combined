"""Week hooks: let two weeks share one copy of a bank that differs in a few places.

For a bank both weeks use (week 4's fast copy), every byte range where week N's rewritten
code differs from week 4's becomes a hook: the range (whole instructions, at least 4 bytes)
is replaced by JML to a stub, and the stub runs one week's original instructions:

    PHP : SEP #$20 : PHA : LDA $7FFFF9 : CMP #N : BEQ wN
    PLA : PLP : <week 4's instructions> : JML back
wN: PLA : PLP : <week N's instructions> : JML back

$7FFFF9 holds the running week (each week's boot code stores it at $80:8041). PHP/PLP keep
every flag (and the M/X widths the instructions were decoded with); SEP #$20 makes the PHA,
LDA and PLA one byte wide whatever M is, so A comes back unchanged.

A range can't be hooked if a branch or call lands inside it (after its first byte), or if it
holds bytes the game reads as data. Relative branches inside it are re-expressed with JML,
and in-bank jumps (JSR/JMP abs) need the stub in the same bank.
"""
import dis65816 as D

WEEK = 0x7FFFF9


class FreeSpace:
    """Runs of unused bytes in week 4's main-game banks (00/FF, never logged as code or data)."""

    def __init__(self, rom, cdl, out, file_offset, reserve=(), occ=None):
        """occ(bank): occupancy of the physical bank that LoROM bank b of this rom lands in
        (build_merged.allocate: nonzero = used by a bank placed there, or by a stub), or None.
        With occ, only bytes it leaves free are handed out, and allocations mark it."""
        self.occ = occ
        self.runs = {}                       # LoROM bank -> list of [start pc, end pc)
        for b in range(0x40):
            if b in reserve:
                continue
            lo, s = b * 0x8000, None
            for i in range(lo, lo + 0x8000 + 1):
                free = i < lo + 0x8000 and rom[i] in (0x00, 0xFF) and not cdl[i]
                if free and s is None:
                    s = i
                elif not free and s is not None:
                    if i - s >= 32:
                        self.runs.setdefault(b, []).append([s + 8, i])   # keep a small margin
                    s = None
        self.out, self.file_offset = out, file_offset

    def alloc(self, size, bank=None):
        banks = [bank] if bank is not None else sorted(self.runs, key=lambda b: -sum(e - s for s, e in self.runs[b]))
        for b in banks:
            o = self.occ(b) if self.occ else None
            for r in self.runs.get(b, []):
                s = r[0]
                while r[1] - s >= size:
                    if o is not None:
                        # taken: used by a bank in this physical bank (its own included: only
                        # the space used_mask calls free is safe), or by an earlier stub
                        hit = [k for k in range(size) if o[(s + k) & 0x7FFF]]
                        if hit:
                            s += hit[-1] + 1
                            continue
                        for k in range(size):
                            o[(s + k) & 0x7FFF] = 2
                    r[0] = s + size
                    return s
        return None


def _rel_target(pc_snes, length, operand):
    off = operand - 256 if length == 2 and operand > 127 else operand - 65536 if length == 3 and operand > 32767 else operand
    return (pc_snes & 0xFF0000) | ((pc_snes + length + off) & 0xFFFF)


INVERT = {0x10: 0x30, 0x30: 0x10, 0x50: 0x70, 0x70: 0x50, 0x90: 0xB0, 0xB0: 0x90, 0xD0: 0xF0, 0xF0: 0xD0}


def relocate(code, at_snes, stub_snes):
    """Re-emit decoded instructions [(snes, bytes, mnemonic, mode, length, operand)] for a stub.
    Returns bytes, or None if something can't move. Relative branches become JML; in-bank
    JSR/JMP, RTS and PHK (they use the current bank, K) need the stub in the same bank."""
    # A branch to one of the moved instructions stays inside the stub (BRL, position-independent:
    # a variant that carries a routine's tail with its loops); others become JML to the target.
    pos, at = {}, 0
    for snes, raw, m, mode, length, operand in code:
        pos[snes] = at
        if mode in ('rel8', 'rel16'):
            inner = _rel_target(snes, length, operand) in {c[0] for c in code}
            at += (3 if inner else 4) if raw[0] in (0x80, 0x82) else (5 if inner else 6)
        else:
            at += len(raw)
    out = bytearray()
    for snes, raw, m, mode, length, operand in code:
        if mode in ('rel8', 'rel16'):
            t = _rel_target(snes, length, operand)
            op = raw[0]
            if t in pos:
                if op in (0x80, 0x82):                               # BRA / BRL -> BRL
                    out += b'\x82' + ((pos[t] - (len(out) + 3)) & 0xFFFF).to_bytes(2, 'little')
                elif op in INVERT:                                   # Bcc: skip over a BRL
                    out += bytes([INVERT[op], 3]) + b'\x82' + ((pos[t] - (len(out) + 5)) & 0xFFFF).to_bytes(2, 'little')
                else:
                    return None
                continue
            if op in (0x80, 0x82):                                   # BRA / BRL
                out += b'\x5c' + t.to_bytes(3, 'little')
            elif op in INVERT:                                       # Bcc: skip over a JML
                out += bytes([INVERT[op], 4]) + b'\x5c' + t.to_bytes(3, 'little')
            else:
                return None
            continue
        if m in ('JSR', 'JMP') and mode in ('abs', 'absxi', 'absi') and (stub_snes >> 16) != (snes >> 16):
            return None
        if m in ('RTS', 'PHK') and (stub_snes >> 16) != (snes >> 16):
            return None                                              # the current bank: K
        # MVN/MVP move: their operands are banks (the rewritten ones), addresses are in X/Y
        if m in ('PER', 'BRK', 'COP', 'RTI', 'STP', 'WAI') or m == '???':
            return None
        out += raw
    return bytes(out)


def stub_bytes(variants, back, stub_snes, default=4):
    """variants: {week: bytes}, including the default week's (the week whose copy holds the
    hook; the others are compared for). Returns the stub as bytes."""
    head = bytes([0x08, 0xE2, 0x20, 0x48, 0xAF]) + WEEK.to_bytes(3, 'little')
    others = [w for w in sorted(variants) if w != default]
    tail4 = bytes([0x68, 0x28]) + variants[default] + b'\x5c' + back.to_bytes(3, 'little')
    tails = [bytes([0x68, 0x28]) + variants[w] + b'\x5c' + back.to_bytes(3, 'little') for w in others]
    # compare chain: CMP #w : BEQ to its tail, laid out after week 4's tail; when a tail is out
    # of BEQ's reach (long variants), every link is CMP #w : BNE +3 : BRL tail
    far = len(head) + 4 * len(others) + len(tail4) + sum(len(t) for t in tails[:-1]) > 127
    link = 7 if far else 4
    chain_len = link * len(others)
    body = bytearray(head)
    offset_after_chain = len(head) + chain_len + len(tail4)
    pos = offset_after_chain
    for i, w in enumerate(others):
        here = len(body) + link
        rel = pos - here
        if far:
            body += bytes([0xC9, w, 0xD0, 0x03, 0x82]) + (rel & 0xFFFF).to_bytes(2, 'little')
        else:
            body += bytes([0xC9, w, 0xF0, rel])
        pos += len(tails[i])
    body += tail4
    for t in tails:
        body += t
    return bytes(body)
