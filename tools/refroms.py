"""Reference ROMs for comparing the merged image against (room sweeps, play testing).

    python3 tools/refroms.py            -> build/ref/ast{N}_{official,mq}[_itemfix].smc

- official: our ROM as it is (it has the official indoors patch).
- mq: the Master Quest indoors patch (patches/mq/) on the pre-indoors ROM. MQ replaces the
  official indoors patch; both are made for a ROM without indoor rooms. Every byte only the
  official patch (patches/indoors/) writes goes back to its pre-indoors value, 0 (the site's
  prebuilt MQ ROMs have 0 at all of them in weeks 1-3), then the whole MQ patch is applied.
- _itemfix (weeks 3 and 4): Con and Duke Serkol's item fix (patches/itemfix/): w3_itemfix_compl
  for week 3, official_w4_ or mq_w4_itemfix_compl for week 4, by the rooms it is made for.

The site's prebuilt MQ ROMs add more patches (mascot, timeless, stronger bosses, item fix ...);
their rooms match mq (weeks 1-3) and mq_itemfix (week 4).
"""
import os
import sys

from rooms import ips_bytes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = f'{ROOT}/patches'
ITEMFIX = {3: {'official': 'w3_itemfix_compl', 'mq': 'w3_itemfix_compl'},
           4: {'official': 'official_w4_itemfix_compl', 'mq': 'mq_w4_itemfix_compl'}}


def apply(patch, body):
    for o, x in patch.items():
        assert o < len(body), f'patch writes past the ROM at {o:X}'
        body[o] = x


def main():
    out = f'{ROOT}/build/ref'
    os.makedirs(out, exist_ok=True)
    for w in (1, 2, 3, 4):
        raw = open(f'{ROOT}/bszelda_ast{w}.smc', 'rb').read()
        head, body = raw[:0x200], raw[0x200:]
        kinds = {'official': bytearray(body)}
        mq = bytearray(body)
        for o in ips_bytes(f'{P}/indoors/AST_indoors_w{w}.ips'):
            mq[o] = 0
        apply(ips_bytes(f'{P}/mq/indoors_w{w}_MQ.ips'), mq)
        kinds['mq'] = mq
        for kind, b in list(kinds.items()):
            if w in ITEMFIX:
                p = f'{P}/itemfix/{ITEMFIX[w][kind]}.ips'
                if not os.path.exists(p):
                    sys.exit(f'missing {p}')
                f = bytearray(b)
                apply(ips_bytes(p), f)
                kinds[kind + '_itemfix'] = f
        for kind, b in kinds.items():
            path = f'{out}/ast{w}_{kind}.smc'
            open(path, 'wb').write(head + bytes(b))
            print(path)


if __name__ == '__main__':
    main()
