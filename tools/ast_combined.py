"""AST Combined: the program players run (the standalone release, or python3 tools/ast_combined.py).

With no arguments (a double-click) it checks the folder (the four ROMs, the patches), offers a
menu of images, builds the chosen ones into build/, and can name Conn's MSU-1 files for an
MSU-1 image. With arguments it passes them to the builder (tools/build_merged.py; --help lists
them), or to tools/msu_pack.py after "msu".

Each image is built in a fresh process: the builder keeps its settings in module globals.
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths
import patchfiles

IMAGES = [   # (menu label, builder arguments, image suffix)
    ('Standard (English slideshows, all languages selectable)', [], ''),
    ('French slideshows and end screens', ['--pictures', 'fr'], '_fr'),
    ('German slideshows and end screens', ['--pictures', 'de'], '_de'),
    ("Japanese title screen, Conn's", ['--pictures', 'ja-conn'], '_ja-conn'),
    ("Japanese title screen, Darkshade's", ['--pictures', 'ja-darkshade'], '_ja-darkshade'),
    ("MSU-1: Conn's SPC replacement (orchestrated songs)", ['--msu', 'spc'], '_msuspc'),
    ("MSU-1: Conn's English dub (voiced broadcast, intro video)", ['--msu', 'dub'], '_msudub'),
]
NEEDS = {'_fr': 'ast_trans_fr.zip', '_de': 'ger_translation_v2.zip', '_ja-conn': 'ast_restore_japa.zip',
         '_ja-darkshade': 'ast_restore_japa.zip', '_msuspc': 'ast_msu_spc_rep.zip', '_msudub': 'ast_msu.zip'}
FEATURES = [  # (zips, what they add), for the folder check
    (('mqindoors.zip', 'indoorsf.zip'), 'MASTER QUEST'), (('ast_str_boss.zip',), 'STRONGER BOSSES'),
    (('ast_timeless.zip',), 'TIMELESS'), (('itemfix.zip', 'mqindoors.zip', 'indoorsf.zip'), 'EXTRA ITEMS'),
    (('ast_l3meter.zip',), 'MAGIC UPGRADE'), (('ast_mascot.zip',), 'extra characters'),
    (('ast_grab_items.zip',), 'GRAB ITEMS'), (('potsast.zip',), 'SMASH POTS'), (('ast_hurricane.zip',), 'HURRICANE'),
    (('ast_lamp_burnsEnemies.zip',), 'LAMP BURNS'), (('ast_maple.zip',), 'MAPLE'), (('aginah.zip',), 'GREEN AGINAH'),
    (('ast_cancel_flute.zip',), 'cancel flute'), (('ast_trans_esp.zip',), 'Spanish'), (('ast_trans_fr.zip',), 'French'),
    (('ger_translation_v2.zip',), 'German'), (('ast_restore_japa.zip',), 'Japanese'),
]


def have(z):
    """The patch zip, or the folder patchfiles unpacks it into."""
    if os.path.exists(os.path.join(paths.PATCHES, z)):
        return True
    for folder, (zname, files) in patchfiles.FOLDERS.items():
        if zname == z:
            return all(os.path.exists(os.path.join(paths.PATCHES, folder, f)) for f in files)
    return False


def self_command():
    """How to run this program again (frozen: the executable itself)."""
    return [sys.executable] if paths.FROZEN else [sys.executable, os.path.abspath(__file__)]


def build(args, log=None):
    """Build in a fresh process; with log, its output goes to that file instead of the screen."""
    sys.stdout.flush()
    env = dict(os.environ, AST_COMBINED_DIR=paths.USER)
    cmd = self_command() + ['--build'] + args
    if not log:
        return subprocess.call(cmd, env=env)
    os.makedirs(os.path.dirname(log), exist_ok=True)
    with open(log, 'w', encoding='utf-8', errors='replace') as f:
        rc = subprocess.call(cmd, env=dict(env, PYTHONIOENCODING='utf-8'), stdout=f, stderr=subprocess.STDOUT)
    if rc != 0:
        lines = open(log, encoding='utf-8', errors='replace').read().splitlines()
        print('\n'.join('    ' + l for l in lines[-15:]))
    return rc


def ask(prompt):
    try:
        return input(prompt).strip()
    except EOFError:
        return ''


def menu():
    print(f'Folder: {paths.USER}\n')
    problems = patchfiles.roms()
    if problems:
        print('\n'.join(problems))
        print('\nPut the four Official version ROMs (ast1.zip ... ast4.zip from '
              'bszelda.zeldalegends.net, as downloaded) in this folder and run again.')
        return 1
    print('ROMs: the four Official version ROMs are here.')
    missing = [what for zips, what in FEATURES if not all(have(z) for z in zips)]
    print('Patches: ' + ('all found.' if not missing else 'missing for ' + ', '.join(missing)
                         + ' (left out of the image).'))
    print('\nWhich image? (several: e.g. 1 6; all: a)')
    for i, (label, _, suffix) in enumerate(IMAGES, 1):
        note = '' if suffix not in NEEDS or have(NEEDS[suffix]) else f'  [needs patches/{NEEDS[suffix]}]'
        print(f'  {i}  {label}{note}')
    choice = ask('Choice [1]: ') or '1'
    picks = list(range(len(IMAGES))) if choice.lower() == 'a' else []
    if not picks:
        for x in choice.replace(',', ' ').split():
            if x.isdigit() and 1 <= int(x) <= len(IMAGES):
                picks.append(int(x) - 1)
    picks = [i for i in dict.fromkeys(picks) if IMAGES[i][2] not in NEEDS or have(NEEDS[IMAGES[i][2]])]
    if not picks:
        print('Nothing to build.')
        return 1
    done = []
    for i in picks:
        label, args, suffix = IMAGES[i]
        log = os.path.join(paths.BUILD, f'ast-combined{suffix}.log')
        print(f'\nBuilding: {label} (a few minutes) ...', flush=True)
        if build(args, log) != 0:
            print(f'!!! The build failed; the last lines of its log ({log}) are above.')
            continue
        done.append((suffix, os.path.join(paths.BUILD, f'ast-combined{suffix}.sfc')))
        print('  done.')
    if done:
        print('\nBuilt:')
        for _, p in done:
            print('  ' + p)
    for suffix, p in done:
        if suffix.startswith('_msu'):
            kind = suffix[4:]
            print(f'\n{os.path.basename(p)} needs Conn\'s MSU-1 audio files (see README). If you have them,')
            d = ask('drag their folder here (or type its path) and press Enter; Enter alone skips: ')
            d = d.strip('"\'')
            if d:
                msu_pack([kind, p, d])
    return 0 if done else 1


def msu_pack(args):
    import msu_pack as MP
    sys.argv = ['msu_pack.py'] + args
    return MP.main()


def main():
    if hasattr(sys.stdout, 'reconfigure'):          # Windows consoles: don't fail on ä, é, ...
        sys.stdout.reconfigure(errors='replace')
        sys.stderr.reconfigure(errors='replace')
    args = sys.argv[1:]
    if args[:1] == ['--build']:                     # one image, in this fresh process
        import build_merged
        sys.argv = ['build_merged.py'] + args[1:]
        build_merged.main()
        return 0
    if args[:1] == ['msu']:
        return msu_pack(args[1:])
    if args:
        return build(args)
    print('AST Combined: all four weeks of BS Zelda: Ancient Stone Tablets in one ROM\n')
    try:
        return menu()
    finally:
        if paths.FROZEN:                            # a double-clicked window would close at once
            ask('\nPress Enter to close.')


if __name__ == '__main__':
    sys.exit(main())
