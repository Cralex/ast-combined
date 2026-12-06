import re,glob,bisect,sys,json
J=sys.argv[1]
labs=[]
for f in sorted(glob.glob(J+'/bank_*.asm')):
    pend=None
    for line in open(f,encoding='utf-8',errors='replace'):
        m=re.match(r'^([A-Za-z_][A-Za-z0-9_]*):',line)
        if m: pend=m.group(1); continue
        m=re.match(r'^\|([0-9A-F]{6})\|',line)
        if m and pend:
            a=int(m.group(1),16); labs.append((a,pend)); pend=None
labs.sort()
json.dump(labs,open(sys.argv[2],'w'))
print(len(labs),'labels')
