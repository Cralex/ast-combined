"""Where AST Combined finds its files.

DATA: what ships with the builder (cdl/, the code/data logs): the repository, or inside the
      standalone program (PyInstaller unpacks it to sys._MEIPASS).
USER: the player's folder: the four ROMs, patches/, and build/ for the images. The repository
      when run from source; the folder holding the standalone program when frozen. The
      environment variable AST_COMBINED_DIR overrides it.
"""
import glob
import os
import sys

FROZEN = getattr(sys, 'frozen', False)
_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = getattr(sys, '_MEIPASS', _REPO) if FROZEN else _REPO
USER = os.environ.get('AST_COMBINED_DIR') or (os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else _REPO)
PATCHES = os.path.join(USER, 'patches')
BUILD = os.path.join(USER, 'build')

# The site's Official version ROMs (repatched 09/21/20), as AST Combined was made from them
MD5 = {1: '839f62fa190e54488498963d2ef79168', 2: '99ad9cb2d693283fdcc230fc007b04e4',
       3: '49e0ae8a0d73075a0a4333760eaa6136', 4: '74cc3c3e31261ee1f0e699f6e8cec3ed'}


def rom(week):
    return os.path.join(USER, f'bszelda_ast{week}.smc')


def cdl(week):
    return sorted(glob.glob(os.path.join(DATA, 'cdl', f'week{week}*.cdl')))
