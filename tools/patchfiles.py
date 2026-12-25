"""Find the four ROMs, and unpack the site's patch zips into the folders the builder reads.

roms(): the four Official version ROMs, bszelda_ast1.smc ... bszelda_ast4.smc, in the user's
folder, or inside any zip there (the site's ast1.zip ... ast4.zip, as downloaded): those are
copied out next to it. Each is checked against the version AST Combined was made from.

Most patches are read straight from their zip in patches/ (as downloaded from
bszelda.zeldalegends.net). Six are read from folders; when a folder lacks its files and the zip
is there, unpack() copies the needed members out of it (patches/ is the user's own folder and
is never committed).
"""
import glob
import hashlib
import io
import os
import zipfile

import paths

# folder: (zip, {file in the folder: member in the zip, or (nested zip, member)})
FOLDERS = {
    'indoors': ('indoorsf.zip', {f'AST_indoors_w{n}.ips': f'AST_indoors_w{n}.ips' for n in range(1, 5)}),
    'mq': ('mqindoors.zip', {f'indoors_w{n}_MQ.ips': f'indoors_w{n}_MQ.ips' for n in range(1, 5)}),
    'itemfix': ('itemfix.zip', {n: n for n in ('w3_itemfix_compl.ips', 'official_w4_itemfix_compl.ips',
                                               'mq_w4_itemfix_compl.ips')}),
    'mascots': ('ast_mascot.zip', {'ast_link_impa.ips': 'ast_link_impa.ips',
                                   'ast_link_malon.ips': 'ast_link_malon.ips',
                                   'ast_link_saria.ips': 'ast_link_saria.ips',
                                   'ast_link_terra.ips': ('ast_link_terra.zip', 'ast_link_terra.ips'),
                                   'ast_link_terra2.ips': ('ast_link_terra.zip', 'ast_link_terra2.ips')}),
    'timeless': ('ast_timeless.zip', {f'timeless_w{n}.ips': f'timeless_clockhide/timeless_w{n}.ips'
                                      for n in range(1, 5)}),
    'strong_bosses': ('ast_str_boss.zip', {f'w{n}_str_boss.ips': f'w{n}_str_boss.ips' for n in range(1, 5)}),
}


def unpack(root):
    for folder, (zname, files) in FOLDERS.items():
        d = os.path.join(root, 'patches', folder)
        zp = os.path.join(root, 'patches', zname)
        missing = [f for f in files if not os.path.exists(os.path.join(d, f))]
        if not missing or not os.path.exists(zp):
            continue
        z = zipfile.ZipFile(zp)
        os.makedirs(d, exist_ok=True)
        for f in missing:
            m = files[f]
            data = (zipfile.ZipFile(io.BytesIO(z.read(m[0]))).read(m[1]) if isinstance(m, tuple)
                    else z.read(m))
            with open(os.path.join(d, f), 'wb') as out:
                out.write(data)
        print(f'patches: unpacked {len(missing)} file(s) from {zname} into patches/{folder}/')


def roms(user=None):
    """Returns a list of problems (empty when all four ROMs are there and as expected)."""
    user = user or paths.USER
    problems = []
    for w in range(1, 5):
        name = f'bszelda_ast{w}.smc'
        p = os.path.join(user, name)
        if not os.path.exists(p):
            for zp in sorted(glob.glob(os.path.join(user, '*.zip'))):
                try:
                    z = zipfile.ZipFile(zp)
                except zipfile.BadZipFile:
                    continue
                m = [n for n in z.namelist() if os.path.basename(n).lower() == name]
                if m:
                    with open(p, 'wb') as out:
                        out.write(z.read(m[0]))
                    print(f'roms: {name} taken from {os.path.basename(zp)}')
                    break
        if not os.path.exists(p):
            problems.append(f'{name} not found (put the site\'s ast{w}.zip in the folder)')
            continue
        h = hashlib.md5(open(p, 'rb').read()).hexdigest()
        if h != paths.MD5[w]:
            problems.append(f'{name} is not the Official version AST Combined was made from '
                            f'(MD5 {h}, expected {paths.MD5[w]}): download ast{w}.zip from the site again')
    return problems
