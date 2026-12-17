# AST Merge

Work in progress: a single SNES ROM that holds all four weeks of *BS Zelda: Ancient Stone Tablets*.
It has one merged engine, and all four weeks share one save file.

This repository contains **no game data**. You supply the four "Official version" ROMs from
bszelda.zeldalegends.net (`bszelda_ast1.smc` … `bszelda_ast4.smc`) in this folder. They are git-ignored.

## Playing

The four broadcasts ("weeks"; in the game's story each one is a day) are played in order with
one file:

- **A new game starts on day 1.** Loading a saved file always continues the day it is on.
- **When a day's time runs out**, its ending and results play as in the original. At the
  closing picture, press any button: the picture and music fade out and the next day starts.
  The day counts as finished from the first frame of the ending, so a reset or power-off
  during the ending, the results or the picture also moves on to the next day.
- **File menu:** Up and Down move the cursor (the originals used Select). ERASE erases the
  file. A new game always starts on day 1: START goes straight into play there, whichever
  day's title screen you came from.
- **Day select (optional):** with a save (one from earlier play, or one just made on the
  BOY / GIRL menu), hold **Select** while pressing **START** on the file menu. A list of days
  1-4 appears: Up/Down to choose, START or A to play it, B to go back. The chosen day starts
  right away (another day than the current one after a few seconds of black screen while it
  loads), so there's no title screen or menu in between.
  - Playing an earlier day with your file keeps everything you have. When that day ends, the
    file returns to the furthest day it had reached.
  - **Drawback:** that furthest day then starts again from its beginning (its clock and the
    day's events reset; items and upgrades are kept), so time already spent on it is lost.
  - Progressing through the days in order is the intended way to play; the day select is for
    replaying a day, for example to pick up something you missed.
  - Items from later days can open areas an earlier day doesn't use. These are not supported:
    the leftover code there can misbehave, so reset if you get stuck.

## Building

`python3 tools/build_merged.py --weeks 3,1,2` writes `build/ast_merged_w312.sfc` (8 MB, ExHiROM).
Testing options: `--quick-end` (every day ends about a minute into play) and `--boot N`
(always start week N).

## Contents

- `docs/merge-plan.md`: the merge, step by step, with what was tested
- `docs/feasibility.md`: analysis, ROM layout, design decisions
- `tools/`: the build and analysis scripts
  - `build_merged.py`: builds the merged ROM
  - `weekswitch.py`: week progression, day select, file menu changes
  - `text.py`: dialogue text changes
  - `dis65816.py`: disassembler driven by Mesen2 code/data logs
  - `overworld.py`: overworld decoder
  - `ips.py`: IPS patch parser
  - `diffranges.py`: lists ranges where the four ROMs differ
  - `jpdasm_labels.py`: extracts labels from the ALttP JP disassembly
- `tools/mesen/`: Mesen2 test scripts. `verify.sh` runs the full regression (room and exit
  sweeps of weeks 1-3 against the originals, week 4 lockstep) and stops a week early when it
  is clearly broken
- `cdl/`: Mesen2 code/data logs from playthroughs. These are flags only (one byte per ROM byte) and contain no ROM content.
