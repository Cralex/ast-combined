"""Run sweep.lua on a ROM from a save and print the results.
usage: sweep.py ROM SAVE.srm [--first N] [--last N] [--wait N] [--banks LO-HI] [--rooms ENTRANCE]
Entrances run $01-$5C in AST (93-entry table at $82:C3CE); rooms $000-$127.
The ROM's basename must start with zt_ so that no real save is touched."""
import sys, os, subprocess, argparse, shutil
ap = argparse.ArgumentParser()
ap.add_argument('rom'); ap.add_argument('save')
ap.add_argument('--first', default='0'); ap.add_argument('--last', default='0x84')
ap.add_argument('--wait', default='300'); ap.add_argument('--rooms', default='-1', help='entrance to enter for a room sweep')
ap.add_argument('--exit', action='store_true', help='walk back out of each entrance; record area, sprite types, tilemap hash')
ap.add_argument('--low', action='store_true', help='the week runs from the low banks of a merged image')
ap.add_argument('--map', action='store_true', help='record a hash of the decoded room map ($7E:2000-$5FFF) instead of the screen')
ap.add_argument('--sprites', action='store_true', help='record a hash of the sprite types loaded, and their count in the overworld column; '
                'pass --roomhook $82:D00D (after STA $048E, which the sprite loader reads; $D00A is that store)')
ap.add_argument('--dispatch', help='CPU address of the mode dispatcher (default $80:8136, or $00:8136 with --low)')
ap.add_argument('--roomhook', help='CPU address after the room loader\'s STA $A0 (default $82:D00A, or $02:D00A with --low)')
ap.add_argument('--press', default='', help='button:frame, held for 4 frames that many game frames after each warp (e.g. x:150)')
ap.add_argument('--mirror', action='store_true', help='trace use of the $00-$3F mirror instead of --banks'); ap.add_argument('--banks', default='A0-BF')
a = ap.parse_args()
name = os.path.splitext(os.path.basename(a.rom))[0]
assert name.startswith('zt_'), 'use a zt_* copy of the ROM'
saves = os.path.expanduser('~/Library/Application Support/Mesen2/Saves')
dst = os.path.join(saves, name + '.srm')
shutil.copy(a.save, dst)
lo, hi = a.banks.split('-')
here = os.path.dirname(os.path.abspath(__file__))
lua = open(os.path.join(here, 'sweep.lua')).read()
for k, v in (('__FIRST__', a.first), ('__LAST__', a.last), ('__WAIT__', a.wait), ('__ROOMS__', a.rooms), ('__MIRROR__', 'true' if a.mirror else 'false'), ('__EXIT__', 'true' if a.exit else 'false'), ('__MAP__', 'true' if a.map else 'false'), ('__SPRITES__', 'true' if a.sprites else 'false'), ('__PRESS__', a.press),
             ('__DISPATCH__', a.dispatch or ('0x008136' if a.low else '0x808136')), ('__ROOMHOOK__', a.roomhook or ('0x02D00A' if a.low else '0x82D00A')), ('__LO__', '0x' + lo), ('__HI__', '0x' + hi)):
    lua = lua.replace(k, v)
script = os.path.splitext(os.path.abspath(a.rom))[0] + '.sweep.lua'
open(script, 'w').write(lua)
subprocess.run(['/Applications/Mesen.app/Contents/MacOS/Mesen', '--testRunner', '--timeout=580', script, a.rom],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
d = open(dst, 'rb').read()
os.remove(dst); os.remove(script)
if d[0x0C:0x10] != b'SWP1':
    sys.exit('no results: the run did not finish (raise --timeout or sweep fewer entries)')
n = d[0] | d[1] << 8
if d[8] | d[9]:
    w = f'# WARNING: wrong data bank at the dispatcher {d[8] | d[9] << 8} times, first at ${d[10]:02X} (low byte of the entrance or room)'
    print(w); print(w, file=sys.stderr)
print('# entrance mode ' + ('area sprites tilemaps' if a.exit else 'room ow screenhash'))
for i in range(n):
    r = d[0x10 + i * 8:0x18 + i * 8]
    if a.exit:
        print(f'{(int(a.first, 0) + i):03X} {r[1]:02X} {r[2]:02X} {r[3] | r[4] << 8:04X} {int.from_bytes(r[5:8], "little"):06X}')
        continue
    print(f'{(int(a.first, 0) + i):03X} {r[1]:02X} {r[2] | r[3] << 8:04X} {r[4]:02X} {int.from_bytes(r[5:8], "little"):06X}')
m = d[0x1000] | d[0x1001] << 8
print(f'# readers ({m})')
for i in range(m):
    o = 0x1002 + i * 6
    print(f'R {int.from_bytes(d[o:o + 3], "little"):06X} ${d[o + 3]:02X}:{d[o + 4] | d[o + 5] << 8:04X}')
