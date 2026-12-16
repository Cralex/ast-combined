"""Dialogue text (bank $BC, read only by the index builder at $9C:C097).

At boot $9C:C097 walks the text from $BC:8000 and stores a pointer to every message at
$7F:71C0. Each byte below $F6 is one character; $F6-$FB and $FF take 1 byte, $FC-$FE take 2
($FE then a third when the 16-bit word at $9C:C016 + its parameter is negative). $FB ends a message.
The walk stops when a message ends exactly at $BC:FE5F, so the total length is fixed: a message
made shorter is padded by one extra message of spaces at the end (index 364 in weeks 1-3,
never shown; the index entry it adds at $7F:749A is otherwise unused: only the boot-time RAM
clears touch it).

Characters (the translation's font): A-Z $00-$19, a-z $1A-$33, space $FF, . $41, , $42,
! $3E, ? $3F, ' $4D. Line 2 starts at $F8, line 3 at $F9; $FA waits for a button and $F7 starts a new page.
"""

END = 0xFE5F
SPACE, EOM = 0xFF, 0xFB
CHARS = {' ': SPACE, '.': 0x41, ',': 0x42, '!': 0x3E, "'": 0x4D, '?': 0x3F}


def encode(s):
    """Text with up to two newlines -> bytes (no end code)."""
    out, line = bytearray(), 0
    for c in s:
        if c == '\n':
            line += 1
            out.append(0xF8 if line == 1 else 0xF9)
        elif 'A' <= c <= 'Z':
            out.append(ord(c) - 65)
        elif 'a' <= c <= 'z':
            out.append(ord(c) - 97 + 0x1A)
        else:
            out.append(CHARS[c])
    return bytes(out)


def messages(bank, fe_table):
    """bank: the 32 KB at $BC:8000. Returns the start offsets (bank-relative) of every message,
    plus the end, or None if the walk does not end at $FE5F."""
    p, starts = 0, [0]
    while p < 0x8000:
        c = bank[p]
        if c in (0xFC, 0xFD):
            p += 2
        elif c == 0xFE:
            p += 3 if fe_table[bank[p + 1] + 1] & 0x80 else 2   # LDA $9CC016,X (16-bit): bit 15
        else:
            p += 1
        if c == EOM:
            starts.append(p)
            if p + 0x8000 == END:
                return starts
    return None


def replace_message(buf, base, fe_table, old, new):
    """Replace the message whose bytes are `old` (with its $FB) by `new` (with $FB) in the text
    bank at file offset `base`; later messages move up and a message of spaces fills the end.
    Returns the message's index."""
    bank = bytes(buf[base:base + 0x8000])
    starts = messages(bank, fe_table)
    assert starts, 'text does not end at $FE5F'
    i = next(k for k in range(len(starts) - 1) if bank[starts[k]:starts[k + 1]] == old)
    assert len(new) < len(old) and new[-1] == EOM and EOM not in new[:-1]
    a, b, e = starts[i], starts[i + 1], END - 0x8000
    pad = len(old) - len(new)
    body = new + bank[b:e] + bytes([SPACE] * (pad - 1)) + bytes([EOM])
    buf[base + a:base + e] = body
    after = messages(bytes(buf[base:base + 0x8000]), fe_table)
    assert after and len(after) == len(starts) + 1 and after[i + 1] == a + len(new)
    return i
