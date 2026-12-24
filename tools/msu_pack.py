"""Name Conn's MSU-1 files for a merged image (build_merged.py --msu spc|dub).

usage: msu_pack.py dub IMAGE DIR...     the English dub (patches/ast_msu.zip's tracks and videos)
       msu_pack.py spc IMAGE DIR...     the SPC replacement (one week's song tracks)

DIR...: folders holding Conn's files as he names them (bszelda_ast{N}.msu, bszelda_ast{N}-{t}.pcm,
for any of the weeks); the files for IMAGE go next to it.

- dub: IMAGE's .msu holds 'ASTV', each week's offset (4 bytes each, weeks 1-4; 0 for a week not
  found), then the weeks' videos (tools/msu.py's player seeks to the running week's); week N's
  track t becomes track N*10+t (IMAGE-11.pcm ... IMAGE-45.pcm), as tools/msu.py numbers them.
- spc: the track number is the song number in every week: one week's tracks (week 4's if
  found) become IMAGE-t.pcm; IMAGE.msu is an empty file (some emulators look for it).

Tracks are hard links where the file system allows (no copy of the audio), copies otherwise.
"""
import os
import re
import shutil
import struct
import sys

PCM = re.compile(r'bszelda_ast([1-4])-(\d+)\.pcm$', re.I)
MSU = re.compile(r'bszelda_ast([1-4])\.msu$', re.I)


def link(src, dst):
    if os.path.exists(dst):
        os.remove(dst)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def scan(dirs):
    pcm, msu = {}, {}
    for d in dirs:
        for name in sorted(os.listdir(d)):
            m = PCM.match(name)
            if m:
                pcm.setdefault(int(m[1]), {})[int(m[2])] = os.path.join(d, name)
            m = MSU.match(name)
            if m:
                msu[int(m[1])] = os.path.join(d, name)
    return pcm, msu


def main():
    if len(sys.argv) < 4 or sys.argv[1] not in ('dub', 'spc'):
        sys.exit(__doc__)
    kind, image, dirs = sys.argv[1], sys.argv[2], sys.argv[3:]
    base = os.path.splitext(image)[0]
    pcm, msu = scan(dirs)
    if not pcm:
        sys.exit('no bszelda_ast{N}-{t}.pcm files found')
    if kind == 'spc':
        week = 4 if 4 in pcm else min(pcm)
        for t, src in sorted(pcm[week].items()):
            link(src, f'{base}-{t}.pcm')
        open(base + '.msu', 'wb').close()
        print(f'{len(pcm[week])} tracks from week {week}')
        return
    for w, tracks in sorted(pcm.items()):
        for t, src in sorted(tracks.items()):
            link(src, f'{base}-{w * 10 + t}.pcm')
    offsets, at = [], 4 + 16
    for w in (1, 2, 3, 4):
        if w in msu:
            offsets.append(at)
            at += os.path.getsize(msu[w])
        else:
            offsets.append(0)
    with open(base + '.msu', 'wb') as out:
        out.write(b'ASTV' + struct.pack('<4I', *offsets))
        for w in (1, 2, 3, 4):
            if w in msu:
                with open(msu[w], 'rb') as f:
                    shutil.copyfileobj(f, out, 1 << 20)
    print(f'tracks: ' + ', '.join(f'week {w} {len(t)}' for w, t in sorted(pcm.items()))
          + f'; videos: weeks {", ".join(str(w) for w in sorted(msu)) or "none"} in {base}.msu')


if __name__ == '__main__':
    main()
