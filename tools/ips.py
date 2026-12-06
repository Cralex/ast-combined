import sys
def parse(path):
    d=open(path,'rb').read(); assert d[:5]==b'PATCH',path
    i=5; recs=[]; trunc=None
    while True:
        off=int.from_bytes(d[i:i+3],'big'); i+=3
        if off==0x454f46 and (i==len(d) or i+3==len(d)):
            if i+3==len(d): trunc=int.from_bytes(d[i:i+3],'big')
            break
        n=int.from_bytes(d[i:i+2],'big'); i+=2
        if n==0:
            rl=int.from_bytes(d[i:i+2],'big'); b=d[i+2:i+3]; i+=3; recs.append((off,b*rl))
        else:
            recs.append((off,d[i:i+n])); i+=n
    return recs,trunc
def apply(rom,path):
    rom=bytearray(rom); recs,t=parse(path)
    for off,data in recs:
        if off+len(data)>len(rom): rom.extend(b'\0'*(off+len(data)-len(rom)))
        rom[off:off+len(data)]=data
    if t: del rom[t:]
    return bytes(rom)
if __name__=='__main__':
    for p in sys.argv[1:]:
        recs,t=parse(p)
        tot=sum(len(x) for _,x in recs); mx=max(o+len(x) for o,x in recs)
        # bank histogram (32K LoROM banks)
        banks={}
        for o,x in recs:
            for b in range(o//0x8000,(o+len(x)-1)//0x8000+1): banks[b]=1
        print(f'{p.split("/")[-1]:28s} recs={len(recs):5d} bytes={tot:8d} max=0x{mx:06x} trunc={t} banks={",".join("%02x"%b for b in sorted(banks))}')
