"""List byte ranges where four headered ROMs differ.  usage: diffranges.py rom1 rom2 rom3 rom4 BANKLO BANKHI [minlen]"""
import sys
rs=[open(p,'rb').read()[512:] for p in sys.argv[1:5]]
lo=int(sys.argv[5],16)*0x8000; hi=int(sys.argv[6],16)*0x8000
minsz=int(sys.argv[7]) if len(sys.argv)>7 else 0
start=last=None
def emit(a,b):
    if b-a>=minsz: print('pc %06x-%06x  $%02X:%04X  len %6d'%(a,b,(a>>15)|0x80,0x8000|(a&0x7fff),b-a))
for o in range(lo,hi):
    if not (rs[0][o]==rs[1][o]==rs[2][o]==rs[3][o]):
        if start is None: start=o
        last=o
    elif start is not None and o-last>16:
        emit(start,last+1); start=None
if start is not None: emit(start,last+1)
