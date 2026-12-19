"""Check the eight mascots in a merged image (tools/mascots.py): for each character, start a
new game from an empty save, choosing it on the new-game menu, and check 300 frames into play
that
- the file's character byte ($001C) is the one chosen,
- the sprite sheet bank ($1E7E) is the image's table entry, and for the six new characters,
  that bank holds the patch's sheet,
- the player's palette row ($7EC4E2) is the character's first armor row from its patch.
usage: mascotcheck.py IMAGE.sfc [WORK]   (runs 4 emulators at a time; needs patches/mascots/)
Exit status 1 if any character fails."""
import sys, os, re, shutil, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor

here = os.path.dirname(os.path.abspath(__file__))
root = os.path.dirname(os.path.dirname(here))
sys.path.insert(0, os.path.join(root, 'tools'))
import mascots as MC
import dis65816 as D

MESEN = '/Applications/Mesen.app/Contents/MacOS/Mesen'
SUP = os.path.expanduser('~/Library/Application Support/Mesen2')
image = sys.argv[1]
work = sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp(prefix='mascots')
os.makedirs(work, exist_ok=True)
img = open(image, 'rb').read()
chars, _ = MC.assets(D.load(os.path.join(root, 'bszelda_ast4.smc'), [])[0], root)
sites = [m.start() for m in re.finditer(rb'\xaf\x1c\x60\xa0\xaa\xbf(...)\x8d\x7e\x1e', img, re.S)]
assert sites, 'sheet lookup not found'
tables = {bytes(img[MC.file_offset(int.from_bytes(img[s + 6:s + 9], 'little')):][:8]) for s in sites}
assert len({t[2:] for t in tables}) == 1, 'the weeks\' tables differ in the new entries'
lua = open(os.path.join(here, 'mascots.lua')).read()


def run(n):
    name = f'zt_mc{n}'
    rom, srm = os.path.join(work, name + '.sfc'), os.path.join(SUP, 'Saves', name + '.srm')
    script = os.path.join(work, name + '.lua')
    shutil.copy(image, rom)
    open(srm, 'wb').write(bytes(0x2000))
    open(script, 'w').write(lua.replace('__N__', str(n)))
    out = subprocess.run([MESEN, '--testRunner', '--timeout=300', script, rom],
                         capture_output=True, text=True).stdout
    for p in (rom, srm, script, os.path.join(SUP, 'SaveStates', name + '_11.mss')):
        if os.path.exists(p):
            os.remove(p)
    line = next((l for l in out.splitlines() if l.startswith('RESULT')), None)
    if not line:
        return n, ['no result (the run did not reach play)']
    _, _, sex, bank, pal = line.split()
    sex, bank, pal = int(sex, 16), int(bank, 16), bytes.fromhex(pal)
    c, bad = chars[n], []
    if sex != n:
        bad.append(f'$001C = {sex}')
    if not all(t[n] == bank for t in tables):
        bad.append(f'sheet bank ${bank:02X}, table ' + ' '.join(f'${t[n]:02X}' for t in tables))
    elif c['sheet'] is not None:
        o = 0x400000 + bank * 0x10000 + 0x8000
        if img[o:o + 0x8000] != c['sheet']:
            bad.append(f'window ${bank:02X} does not hold the sheet')
    if pal != c['body'][:30]:
        bad.append(f'palette {pal.hex()} expected {c["body"][:30].hex()}')
    return n, bad


with ThreadPoolExecutor(4) as ex:
    results = list(ex.map(run, range(len(chars))))
fail = 0
for n, bad in results:
    print(f'{n} {chars[n]["name"]:8} ' + ('ok' if not bad else 'FAIL: ' + '; '.join(bad)))
    fail |= bool(bad)
sys.exit(fail)
