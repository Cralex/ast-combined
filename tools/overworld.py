"""AST overworld decoder: screen pointer tables -> LZ decompression (big-endian copy offsets)
-> Map32 quadrant tables -> Map16 tile words. Addresses are AST (all weeks), not JP ALttP."""
import sys
def pc(a): return ((a>>16)&0x7f)*0x8000+(a&0x7fff)
def decomp(r,p,big_endian_copy):
    out=bytearray()
    while True:
        b=r[p];p+=1
        if b==0xFF: return bytes(out)
        if b&0xE0==0xE0:
            cmd=(b<<3)&0xE0; ln=(((b&3)<<8)|r[p])+1; p+=1
        else: cmd=b&0xE0; ln=(b&0x1F)+1
        if cmd==0: out+=r[p:p+ln]; p+=ln
        elif cmd==0x20: out+=bytes([r[p]])*ln; p+=1
        elif cmd==0x40:
            pat=bytes([r[p],r[p+1]]); p+=2
            out+=(pat*ln)[:ln]
        elif cmd==0x60:
            v=r[p];p+=1
            out+=bytes((v+i)&0xff for i in range(ln))
        else:
            o=(r[p]<<8|r[p+1]) if big_endian_copy else (r[p]|r[p+1]<<8); p+=2
            if o>=len(out): raise ValueError('bad copy off %d >= %d'%(o,len(out)))
            for i in range(ln): out.append(out[o+i])
        if len(out)>0x4000: raise ValueError('runaway')
def screens(r,hi_tbl=0x82EDA4,lo_tbl=0x82EF84,n=160,be=True):
    res=[]
    for i in range(n):
        ha=int.from_bytes(r[pc(hi_tbl)+3*i:pc(hi_tbl)+3*i+3],'little')
        la=int.from_bytes(r[pc(lo_tbl)+3*i:pc(lo_tbl)+3*i+3],'little')
        try:
            h=decomp(r,pc(ha),be); l=decomp(r,pc(la),be)
            res.append([(h[k]<<8)|l[k] for k in range(min(len(h),len(l)))])
        except Exception as e:
            res.append(None)
    return res
import re
def map32_tables(r):
    """Quadrant table addresses differ per week; read them from the Map32 parser (LDA long,X ; STA $44x0)."""
    t=[int.from_bytes(m.group(1),'little') for m in re.finditer(rb'\xBF(...)\x8D(?:\x00|\x10|\x20|\x30)\x44',r,re.S)]
    assert len(t)==4,t
    return t
_tcache={}
def map32_quads(r,m):
    if id(r) not in _tcache: _tcache[id(r)]=map32_tables(r)
    v=(m>>2)*6; idx=m&3; q=[]
    for t in _tcache[id(r)]:
        base=pc(t)
        lo=r[base+v+idx]; hb=r[base+v+4+(idx>>1)]
        hi=(hb>>4) if idx&1==0 else (hb&0xF)
        q.append(hi<<8|lo)
    return q  # TL,TR,BL,BR map16 ids
def map16_tiles(r,m16):
    b=pc(0x8F8000)+m16*8
    return tuple(int.from_bytes(r[b+2*k:b+2*k+2],'little') for k in range(4))
def render(r,scr):
    """Expand one decompressed screen (16x16 Map32 = 512x512 px) to a 64x64 grid of 8x8 tile words."""
    g=[[0]*64 for _ in range(64)]
    for j,m in enumerate(scr):
        y,x=divmod(j,16)
        for qi,m16 in enumerate(map32_quads(r,m)):
            t=map16_tiles(r,m16)
            by=y*4+(qi>>1)*2; bx=x*4+(qi&1)*2
            g[by][bx],g[by][bx+1],g[by+1][bx],g[by+1][bx+1]=t
    return g
