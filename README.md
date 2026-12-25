# AST Merge

**Prerelease 1**

All four weeks of *BS Zelda no Densetsu: Kodai no Sekiban* (*BS Zelda: Ancient Stone Tablets*)
in one SNES ROM. They run on one merged engine and share one save file, and the community's
optional patches can be switched on per file or at any time, instead of being chosen once with
an IPS tool.

This repository contains **no game data and no patches**. It is a builder: you download the
ROMs and patches from [bszelda.zeldalegends.net](http://bszelda.zeldalegends.net/sekibanfiles.shtml),
and the builder makes the ROM on your computer.

AST Merge is the work of the patch authors listed in [CREDITS.md](CREDITS.md), combined by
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

## What you need

- **Python 3** (no extra packages).
- **The four Official version ROMs**: on the site's download page, section *A, Patched Roms*,
  *Official Version*, weeks 1-4 (`ast1.zip` ... `ast4.zip`). Unzip `bszelda_ast1.smc` ...
  `bszelda_ast4.smc` into this folder (next to this README).
- **The patches**, from the same page. Put the zips, as downloaded and not unzipped, in a folder
  named `patches` in this folder:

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

  The builder reads most zips directly. For six of them it unpacks the files it needs into
  folders inside `patches` (`indoors`, `mq`, `itemfix`, `mascots`, `timeless`,
  `strong_bosses`) the first time it runs.

## Building

```
python3 tools/build_merged.py
```

writes `build/ast_merged_w312.sfc`, an 8 MB ExHiROM image with every feature whose patch it
found. The build takes a few minutes and prints what it did; lines ending in "left out" name a
missing patch.

Build options (one image each; `--msu` can't be combined with a Japanese title screen, and
`--pictures fr`/`de` with `--msu` is untested):

| Option | Image | What changes |
|---|---|---|
| `--pictures fr` / `--pictures de` | `..._fr.sfc` / `..._de.sfc` | The intro and ending slideshows, end-of-week screens and the title's week card in French or German, and that language by default. The other languages stay selectable. |
| `--pictures ja-conn` / `--pictures ja-darkshade` | `..._ja-conn.sfc` / `..._ja-darkshade.sfc` | The Japanese title screen, Conn's (the early official one) or Darkshade's (a recreation of the final one, animated) |
| `--msu spc` | `..._msuspc.sfc` | MSU-1: Conn's SPC replacement, orchestrated songs that change with the location |
| `--msu dub` | `..._msudub.sfc` | MSU-1: Conn's English dub of the whole broadcast, with the intro video. MUSIC is hidden and SUBTITLES starts off. |

`--out FILE` names the image yourself; `--help` lists the testing options too
(`--boot N`, `--quick-end`, `--options`).

### MSU-1 files

An MSU-1 image needs Conn's audio files next to it, named after the image. Download them from
the links in the patch's readme (`ast_msu_spc_rep.docx` or `ast_msu.docx` inside the zip), then:

```
python3 tools/msu_pack.py spc build/ast_merged_w312_msuspc.sfc FOLDER_WITH_CONNS_FILES
python3 tools/msu_pack.py dub build/ast_merged_w312_msudub.sfc FOLDER_WITH_CONNS_FILES
```

For the dub this renames each week's tracks (week N's track t becomes track N*10+t) and puts
the four weeks' videos into one `.msu` file. The tracks are hard links where possible, so no
extra space is used.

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

## Status of Prerelease 1

Every feature was checked in the [Mesen2](https://github.com/SourMesen/Mesen2) emulator against
the original weeks with the same patches (the checks are described in
[docs/merge-plan.md](docs/merge-plan.md)), and the weeks have been play-tested, but not every
combination of options has been played through. Known gaps:

- Tested in Mesen2 only. Other emulators and flash carts need to support 8 MB ExHiROM images.
- The eight Item Fix messages in Spanish, French, German and Japanese were written for this
  project; the translations didn't have them.
- TIMELESS together with the MSU-1 dub, and builds missing some of the patches, have not been
  played.

Please report problems in the issue tracker, with the build options, the week and what you
were doing.

## Please don't share the ROM

Share this builder, not the image it makes. The image contains Nintendo's game and the patch
authors' work, and some patch readmes ask that their patches not be distributed applied to a
ROM.

## License

The builder, the tools, the test scripts and the documentation in this repository are under the
[MIT License](LICENSE). The game belongs to Nintendo, and each patch belongs to its authors
([CREDITS.md](CREDITS.md)); neither is in this repository or covered by the license.

## Contents

- `tools/build_merged.py`: the builder. The other modules in `tools/` each add one part (the
  week switch, the options pages, each patch, the slideshow packing, FastROM, MSU-1); their
  first lines say what they do.
- `tools/msu_pack.py`: names Conn's MSU-1 files for an image.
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

AST Merge itself: **Cralex** (idea, direction, design decisions, play testing) and **Claude**
(Anthropic's AI model, in Claude Code), which wrote the builder, the tools, the tests and the
documentation.
