# AST Merge

Work in progress: a single SNES ROM that holds all four weeks of *BS Zelda: Ancient Stone Tablets*.
It has one merged engine and a week select at boot, and all four weeks share one save file.

This repository contains **no game data**. You supply the four "Official version" ROMs from
bszelda.zeldalegends.net (`bszelda_ast1.smc` … `bszelda_ast4.smc`) in this folder. They are git-ignored.

- `docs/feasibility.md`: analysis, ROM layout, design decisions
- `tools/`: analysis scripts
  - `dis65816.py`: disassembler driven by Mesen2 code/data logs
  - `overworld.py`: overworld decoder
  - `ips.py`: IPS patch parser
  - `diffranges.py`: lists ranges where the four ROMs differ
  - `jpdasm_labels.py`: extracts labels from the ALttP JP disassembly
- `cdl/`: Mesen2 code/data logs from playthroughs. These are flags only (one byte per ROM byte) and contain no ROM content.
