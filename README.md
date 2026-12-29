# AST Combined

**Prerelease 6**

All four weeks of *BS Zelda no Densetsu: Kodai no Sekiban* (*BS Zelda: Ancient Stone Tablets*)
in one SNES ROM. They run on one merged engine and share one save file, and the community's
optional patches can be switched on per file or at any time, instead of being chosen once with
an IPS tool.

AST Combined contains **no game data**. It is a builder: you add the four ROMs from
[bszelda.zeldalegends.net](http://bszelda.zeldalegends.net/sekibanfiles.shtml), and it makes the
ROM on your computer, or in your browser with the web patcher.

AST Combined is the work of the patch authors listed in [CREDITS.md](CREDITS.md), combined by
Cralex and Claude (Anthropic's AI model), who wrote the builder. See [Credits](#credits).

## What you get

- **The four weeks in order on one file.** When a week's time runs out, its ending plays and
  the next week starts on the same file. No renaming of save files.
- **New-game options**, chosen when you make a file and kept for it:
  MASTER QUEST (the harder Master Quest dungeons), STRONGER BOSSES, TIMELESS (the last minute
  loops until the week's goal is done), EXTRA ITEMS (Item Fix: the shovel, Magic Cape, Book of
  Mudora and Mighty Boomerang), MAGIC UPGRADE (the unused 1/4 magic meter, from week 3).
- **Eight characters** on the new-game menu: the boy, the girl, Link, Impa, Malon, Saria, Terra
  and Terra 2.
- **An OPTIONS page** on the file menu, changeable at any time: LANGUAGE (English, Spanish,
  French, German, Japanese), SUBTITLES, MUSIC, GRAB ITEMS (with the sword), SMASH POTS,
  HURRICANE (spin, week 4), LAMP BURNS (enemies), MAPLE, GREEN AGINAH.
- Cancel flute transport is always on (B on the flute map cancels the bird).
- **Day select**: replay an earlier week with your file (see [Playing](#playing)).
- **Build options**: French or German slideshows and end screens, a Japanese title screen
  (Conn's or Darkshade's), and two MSU-1 versions (Conn's SPC replacement or his English dub).

Each feature needs its patch: a patch you don't download is simply left out.

## Quick start

**In your browser** (the simplest way): download the four **Official version** ROMs from the
site's [download page](http://bszelda.zeldalegends.net/sekibanfiles.shtml) (section *A, Patched
Roms*, *Official Version*, weeks 1-4: `ast1.zip` to `ast4.zip`), open the
[web patcher](https://cralex.github.io/ast-combined/), choose the four zips as they are, pick an
image (the table below) and press *Build and download*. Nothing is uploaded: the page patches
the ROMs in your browser, in a few seconds. It needs a current Firefox, Chrome, Edge or Safari.

**With the program** (no browser needed):

1. Download the zip for your system from the
   [Releases page](https://github.com/Cralex/ast-combined/releases) (Windows, macOS or Linux)
   and unzip it. It holds the program, the community's patches (exactly as their authors
   published them on the site) and these instructions.
2. Download the four **Official version** ROMs from the site's
   [download page](http://bszelda.zeldalegends.net/sekibanfiles.shtml), section *A, Patched
   Roms*, *Official Version*, weeks 1-4: `ast1.zip`, `ast2.zip`, `ast3.zip`, `ast4.zip`. Put them
   in the unzipped `AST Combined` folder as they are (no need to unzip them).
3. Run `ast-combined` (Windows: `ast-combined.exe`). It checks the folder, asks which image to
   build, and writes it to the `build` folder in a few minutes. Several images can be built in
   one go (for example `1 7`, or `a` for all).

The images:

| Choice | Image | What it is |
|---|---|---|
| 1 | `ast-combined.sfc` | The standard image: English slideshows, every language selectable |
| 2, 3 | `ast-combined_fr.sfc`, `ast-combined_de.sfc` | The intro and ending slideshows, end-of-week screens and the title's week card in French or German, and that language by default (the others stay selectable) |
| 4, 5 | `ast-combined_ja-conn.sfc`, `ast-combined_ja-darkshade.sfc` | The Japanese title screen: Conn's (the early official one) or Darkshade's (a recreation of the final one, animated) |
| 6 | `ast-combined_msuspc.sfc` | MSU-1: Conn's SPC replacement, orchestrated songs that change with the location |
| 7 | `ast-combined_msudub.sfc` | MSU-1: Conn's English dub of the whole broadcast, with the intro video. MUSIC is hidden and SUBTITLES starts off. Loading a file starts the day over (see [MSU-1 audio](#msu-1-audio)). |

**First start:** the programs aren't signed, so the system may warn you.
- Windows: SmartScreen says it "protected your PC": *More info*, then *Run anyway*.
- macOS: it "cannot be opened" or "cannot be verified": open *System Settings*, *Privacy &
  Security*, and choose *Open Anyway* for ast-combined (or run
  `xattr -d com.apple.quarantine ast-combined` in Terminal, in the folder). The macOS program is
  for Apple silicon; on an Intel Mac, use Python (below).
- Linux: run `./ast-combined` in a terminal (`chmod +x ast-combined` if needed).

### MSU-1 audio

An MSU-1 image needs Conn's audio files next to it, named after the image. Download them from
the links in the patch's readme (`ast_msu_spc_rep.docx` or `ast_msu.docx` inside
`patches/ast_msu_spc_rep.zip` or `patches/ast_msu.zip`). After building an MSU-1 image the
program asks for the folder holding them and names them for the image (for the dub, each
week's track t becomes track N*10+t for week N, and the four weeks' videos go into one `.msu`
file). The tracks are hard links where possible, so no extra space is used. Later:
`ast-combined msu dub build/ast-combined_msudub.sfc FOLDER` (or `spc`).

The web patcher does the same in its step 4, for phones and anyone without the program: choose
Conn's files there (the page reads only their names, and for the dub joins the four videos into
the image's `.msu`), download the `.msu`, then rename the tracks as the page lists them (or save
renamed copies from its links).

**The dub restarts the day when you load a file.** In the dub image, loading a saved file
(after a reset or power-off, for example) always starts the day over at 1:05, with Link waking
up in bed, instead of at the saved time. This isn't a bug: Conn's dub patch does the same in
the original weeks. The broadcast's narration is one audio track per day, which can only play
from its start, at 1:06; starting the day over keeps the voices in step with the game. Your
progress is kept as usual (items, hearts, everything the save holds). The other images,
including the SPC replacement, continue at the saved time as the originals do.

## With Python instead

The `-python` zip on the Releases page (or this repository) runs on any system with Python 3
and no extra packages. Put the four ROM zips in its folder as above and run:

```
python3 tools/ast_combined.py
```

for the same menu, or call the builder directly:

```
python3 tools/build_merged.py                  # build/ast-combined.sfc
python3 tools/build_merged.py --msu dub        # build/ast-combined_msudub.sfc
python3 tools/msu_pack.py dub build/ast-combined_msudub.sfc FOLDER_WITH_CONNS_FILES
```

Options: `--pictures fr|de|ja-conn|ja-darkshade`, `--msu spc|dub` (not with a Japanese title
screen; `--pictures fr`/`de` with `--msu` is untested), `--out FILE`; `--help` lists the
testing options too.

From this repository you also need the patches: the release zips have them, or download them
from the site into a folder named `patches`, as downloaded:

| Zip | Section on the site | For |
|---|---|---|
| `mqindoors.zip` and `indoorsf.zip` | Interesting patches; Important patches | MASTER QUEST (needs both) |
| `ast_str_boss.zip` | Optional patches | STRONGER BOSSES |
| `ast_timeless.zip` | Optional patches | TIMELESS |
| `itemfix.zip` | Optional patches | EXTRA ITEMS (needs `mqindoors.zip` and `indoorsf.zip` too) |
| `ast_l3meter.zip` | Optional patches | MAGIC UPGRADE |
| `ast_mascot.zip` | Optional patches | the six extra characters |
| `ast_grab_items.zip`, `potsast.zip`, `ast_hurricane.zip`, `ast_lamp_burnsEnemies.zip` | Optional patches | GRAB ITEMS, SMASH POTS, HURRICANE, LAMP BURNS |
| `ast_maple.zip`, `aginah.zip` | Optional patches | MAPLE, GREEN AGINAH |
| `ast_cancel_flute.zip` | Optional patches | cancel flute transport |
| `ast_trans_esp.zip`, `ast_trans_fr.zip`, `ger_translation_v2.zip`, `ast_restore_japa.zip` | Translations | the four languages; French and German picture builds; Japanese title builds |
| `ast_msu_spc_rep.zip`, `ast_msu.zip` | MSU-1 | the two MSU-1 builds |

A missing patch is left out of the image (the build says so). The builder unpacks six of the
zips into folders inside `patches` the first time it runs.

## Playing

The four broadcasts ("weeks"; in the game's story each one is a day) are played in order with
one file.

- **A new game starts on day 1.** Loading a saved file always continues the day it is on.
- **When a day's time runs out**, its ending and results play as in the original. At the
  closing picture, press any button: the picture and music fade out and the next day starts.
  The day counts as finished from the first frame of the ending, so a reset or power-off
  during the ending, the results or the picture also moves on to the next day.
- **File menu:** Up and Down move the cursor (the originals used Select). START plays,
  ERASE erases the file, OPTIONS opens the options page. On the new-game menu, Left/Right
  choose the character; START opens the new-game options (Up/Down to move, Left/Right or A to
  change, START to begin, B to go back).
- **Day select (optional):** with a save, hold **Select** while pressing **START** on the file
  menu. A list of days 1-4 appears: Up/Down to choose, START or A to play it, B to go back.
  The chosen day starts right away (after a few seconds of black screen if it is another day
  than the current one).
  - Playing an earlier day with your file keeps everything you have. When that day ends, the
    file returns to the furthest day it had reached.
  - **Drawback:** that furthest day then starts again from its beginning (its clock and the
    day's events reset; items and upgrades are kept), so time already spent on it is lost.
  - Progressing through the days in order is the intended way to play; the day select is for
    replaying a day, for example to pick up something you missed.
  - Items from later days can open areas an earlier day doesn't use. These are not supported:
    the leftover code there can misbehave, so reset if you get stuck.

## Status of Prerelease 6

Every feature was checked in the [Mesen2](https://github.com/SourMesen/Mesen2) emulator against
the original weeks with the same patches (the checks are described in
[docs/merge-plan.md](docs/merge-plan.md)), and the weeks have been play-tested, but not every
combination of options has been played through. Known gaps:

- Tested in Mesen2 only. Other emulators and flash carts need to support 8 MB ExHiROM images.
- The macOS program and the Python route were tested with full builds; the Windows and Linux
  programs are built and started automatically, but haven't built an image on those systems
  yet.
- The eight Item Fix messages in Spanish, French, German and Japanese were written for this
  project; the translations didn't have them.
- The MSU-1 dub has been play-tested with Conn's real audio and video files since Prerelease 4
  (that found the silent broadcast fixed in Prerelease 5). The SPC replacement image hasn't been
  played with real files yet: its hooks were checked in the emulator (which tracks are requested
  and when, against the original MSU-1 weeks). The dub's intro video was
  checked in the emulator with Conn's real files: all four weeks show it as his patched weeks
  do. (In Prerelease 1 the dub's video was garbled, a grid of coloured squares; fixed in
  Prerelease 2. Before Prerelease 3 the dub's menus showed no character heads.)
- The MSU-1 dub of Prerelease 3 and earlier could freeze the game where it uses an interrupt
  (a crash reported in week 2 at 2:29). Fixed in Prerelease 4; rebuild the image (the MSU-1
  files stay as they are).
- In the MSU-1 dub of Prerelease 4 and earlier, the broadcast's voices and music stayed silent
  for the whole hour after choosing a week on the day select, or starting a new game outside
  week 1. Starting from the title screen, and moving on to the next week, were not affected.
  Fixed in Prerelease 5; rebuild the image (the MSU-1 files stay as they are).
- Up to Prerelease 5, the top few lines of the screen flashed black on some frames, for example
  on pausing: the original weeks do it too (2-3 lines), the combined images more (6 lines).
  Fixed in Prerelease 6 for those frames; rebuild the image (an MSU-1 build keeps its files).
- Before Prerelease 3, some characters and objects in weeks 1-3 were drawn with partly wrong
  graphics (sprite sheets those weeks don't share with week 4). Fixed; rebuild the image (an
  MSU-1 build keeps its audio and video files as they are).
- The web patcher was tested in Chrome (the live page: the files chosen, three images built and
  downloaded, identical to the program's) and Firefox (all seven images); Edge and Safari
  haven't been tried yet, and drag and drop has only been tried by hand-written test code. Its
  MSU-1 step gives the same files as the program (tested in Chrome with stand-in files, not
  Conn's real ones, and not yet on a phone).
- TIMELESS together with the MSU-1 dub, and builds missing some of the patches, have not been
  played.

Please report problems in the issue tracker, with the build options, the week and what you
were doing.

## Please don't share the ROM

Share the release zips or this page, not the image they make. The image contains Nintendo's
game and the patch authors' work, and some patch readmes ask that their patches not be
distributed applied to a ROM. The release zips carry the patches only as their authors
published them.

## License

The builder, the tools, the test scripts and the documentation in this repository are under the
[MIT License](LICENSE). The game belongs to Nintendo, and each patch belongs to its authors
([CREDITS.md](CREDITS.md)); neither is covered by the license (the release zips include the patches unchanged, as their
authors published them).

## Contents

- `tools/ast_combined.py`: the program players run (the menu); `tools/make_release.py` makes
  the release zips, and `.github/workflows/release.yml` builds the standalone programs.
- `tools/build_merged.py`: the builder. The other modules in `tools/` each add one part (the
  week switch, the options pages, each patch, the slideshow packing, FastROM, MSU-1); their
  first lines say what they do.
- `tools/msu_pack.py`: names Conn's MSU-1 files for an image.
- `web/`: the web patcher (`index.html`, `patcher.js`). `tools/make_release.py web` builds the
  images and makes a BPS patch for each (`tools/bps.py`; the patch's source is the four ROMs one
  after the other, weeks 1-4), with the page and its `manifest.json`, into `build/web`.
- `tools/mesen/`: Mesen2 test scripts (`verify.sh` runs the full regression against the
  original weeks).
- `cdl/`: Mesen2 code/data logs from playthroughs of the original weeks (one flag byte per ROM
  byte; no ROM content), which tell the builder what is code.
- `docs/merge-plan.md`: how the merge was done, step by step, with what was tested.
- `docs/patches.md`: every patch on the site, what it changes, and how it is included.
- `docs/feasibility.md`, `docs/data-catalogue.md`: the early analysis of the ROMs.

## Credits

Everyone who made the patches this builds on, and every other patch on the site, is listed
in [CREDITS.md](CREDITS.md). In short: the restoration and its patches are by Con (Conn),
Duke Serkol, Euclid, Dreamer Nom, Roto, Mottzilla, SmashManiac, MadHatter, Real Hotdog and many
more; the translations by RedScorpion, blyn, Dervour Traducciones and Conn; the MSU-1 patches by
Conn.

AST Combined itself: **Cralex** (idea, direction, design decisions, play testing) and **Claude**
(Anthropic's AI model, in Claude Code), which wrote the builder, the tools, the tests and the
documentation.
