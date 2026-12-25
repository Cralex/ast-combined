"""Make AST Combined's release files.

usage: make_release.py exe
           the standalone program for this computer's system, with PyInstaller (dist/ast-combined
           or dist/ast-combined.exe); .github/workflows/release.yml runs it on Windows, macOS
           and Linux
       make_release.py bundle [--exe SYSTEM=PATH ...] [--out DIR]
           the zips players download (default DIR: build/release):
             ast-combined-<version>-<system>.zip  the program, the patches, README, CREDITS
             ast-combined-<version>-python.zip    the source (git HEAD) and the patches
           SYSTEM is windows, macos or linux; each zip holds the site's patch zips exactly as
           downloaded (checked against PATCHES below), never a ROM

The patches go out as their authors published them (the French and German readmes allow
passing the archives on unchanged, not applied to a ROM). Players add the four ROMs.
"""
import argparse
import hashlib
import io
import os
import subprocess
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATCHES = {   # the site's zips the builder uses, as downloaded (MD5)
    'mqindoors.zip': '7ab787cd1bdf28f77e53cb5491a95766',
    'indoorsf.zip': '7166eca99a3b90bd5dacc450a392b14d',
    'ast_str_boss.zip': '2c3d8fa8150c0c4233f31f38967bd329',
    'ast_timeless.zip': 'b8be452718348188dc548feb941fe5a3',
    'itemfix.zip': '2125cc63a1aba8ae962537de1af2f2ef',
    'ast_l3meter.zip': '2c6c3918f8055d53bd2e381ff28ed8c0',
    'ast_mascot.zip': '7b357d6fbdb05f00a9d173b26046841e',
    'ast_grab_items.zip': '93af56bb3ee11dbfbfb3993fdd142973',
    'potsast.zip': 'a8e170382e6cd03a6882a6181ec5ca48',
    'ast_hurricane.zip': '53186f616cdff0f8e8080de4ad7022a4',
    'ast_lamp_burnsEnemies.zip': '3afad61d62385ee4d117a62ebd991260',
    'ast_maple.zip': 'acf7fc0ecb359a475bb4e418cdcb68e8',
    'aginah.zip': 'cad0b6a914747d2c286f024c4840dc1b',
    'ast_cancel_flute.zip': '4db2c5a1426d53ebcc8bec6d10f33786',
    'ast_trans_esp.zip': 'ad6279fe64ebfe7afeb7b4d9f529fb28',
    'ast_trans_fr.zip': '7a4b0695e0eca88108f2deb7053681e1',
    'ger_translation_v2.zip': 'c4a3b16702b7f412bad82744eee7b9f5',
    'ast_restore_japa.zip': '88aece65593c58324e4fa9fe8b8b87df',
    'ast_msu_spc_rep.zip': '1349133b712b860cc4cd2aebc60035f8',
    'ast_msu.zip': 'c4c9eacede38408a227a395b0e1e99db',
}
DOCS = ['README.md', 'CREDITS.md', 'LICENSE']
ROMS_HERE = '''Put the four Official version ROMs in this folder: ast1.zip, ast2.zip, ast3.zip and ast4.zip
from http://bszelda.zeldalegends.net/sekibanfiles.shtml (section "A, Patched Roms", Official
Version), as downloaded. No need to unzip them.

Then run ast-combined (Windows: ast-combined.exe). See README.md.
'''


def version():
    import build_merged
    return build_merged.VERSION.lower().replace(' ', '-')


def exe():
    sep = os.pathsep                    # PyInstaller's --add-data separator (';' on Windows)
    cmd = [sys.executable, '-m', 'PyInstaller', '--onefile', '--console', '--clean', '--noconfirm',
           '--name', 'ast-combined', '--paths', os.path.join(REPO, 'tools'),
           '--add-data', f'{os.path.join(REPO, "cdl")}{sep}cdl',
           '--add-data', f'{os.path.join(REPO, "tools", "subs_es.txt")}{sep}tools',
           '--distpath', os.path.join(REPO, 'dist'), '--workpath', os.path.join(REPO, 'build', 'pyinstaller'),
           '--specpath', os.path.join(REPO, 'build', 'pyinstaller'),
           os.path.join(REPO, 'tools', 'ast_combined.py')]
    subprocess.check_call(cmd)


def put(z, arc, data, executable=False):
    info = zipfile.ZipInfo(arc, date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = (0o100755 if executable else 0o100644) << 16
    z.writestr(info, data)


def patches():
    out = {}
    for name, md5 in PATCHES.items():
        p = os.path.join(paths.PATCHES, name)
        if not os.path.exists(p):
            sys.exit(f'bundle: patches/{name} missing (download it from the site)')
        data = open(p, 'rb').read()
        if hashlib.md5(data).hexdigest() != md5:
            sys.exit(f'bundle: patches/{name} differs from the site\'s file')
        out[name] = data
    return out


def bundle(exes, out_dir):
    ver = version()
    os.makedirs(out_dir, exist_ok=True)
    P = patches()
    top = 'AST Combined'

    def common(z):
        for d in DOCS:
            put(z, f'{top}/{d}', open(os.path.join(REPO, d), 'rb').read())
        for name, data in P.items():
            put(z, f'{top}/patches/{name}', data)
        put(z, f'{top}/PUT THE FOUR ROM ZIPS HERE.txt', ROMS_HERE.replace('\n', '\r\n').encode())

    made = []
    for system, path in exes.items():
        name = 'ast-combined.exe' if system == 'windows' else 'ast-combined'
        zp = os.path.join(out_dir, f'ast-combined-{ver}-{system}.zip')
        with zipfile.ZipFile(zp, 'w') as z:
            put(z, f'{top}/{name}', open(path, 'rb').read(), executable=True)
            common(z)
        made.append(zp)
    src = subprocess.check_output(['git', '-C', REPO, 'archive', '--format=zip', 'HEAD'])
    zp = os.path.join(out_dir, f'ast-combined-{ver}-python.zip')
    with zipfile.ZipFile(zp, 'w') as z, zipfile.ZipFile(io.BytesIO(src)) as g:
        for i in g.infolist():
            if not i.is_dir():
                put(z, f'{top}/{i.filename}', g.read(i), executable=bool((i.external_attr >> 16) & 0o111))
        for name, data in P.items():
            put(z, f'{top}/patches/{name}', data)
        put(z, f'{top}/PUT THE FOUR ROM ZIPS HERE.txt',
            ROMS_HERE.replace('run ast-combined (Windows: ast-combined.exe)', 'run: python3 tools/ast_combined.py')
            .replace('\n', '\r\n').encode())
    made.append(zp)
    for zp in made:
        print(f'{zp} ({os.path.getsize(zp) // 1024} KB)')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('what', choices=['exe', 'bundle'])
    ap.add_argument('--exe', action='append', default=[], help='SYSTEM=PATH (windows, macos, linux)')
    ap.add_argument('--out', default=os.path.join(REPO, 'build', 'release'))
    a = ap.parse_args()
    if a.what == 'exe':
        exe()
    else:
        exes = dict(x.split('=', 1) for x in a.exe)
        bad = set(exes) - {'windows', 'macos', 'linux'}
        if bad:
            sys.exit(f'bundle: unknown system {bad}')
        bundle(exes, a.out)


if __name__ == '__main__':
    main()
