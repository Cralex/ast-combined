# Merged engine: plan (draft, 2026-12-09)

Builds on `docs/feasibility.md`. Week 4 is the base: it has the full overworld, the most logged
code (84,036 instructions), and its code is the closest match to weeks 2 and 3.

## 1. How each week's code maps onto week 4

`tools/weekmap.py` places every logged instruction of weeks 1–3 against week 4's code. It writes
`build/weekmap_wN.map.tsv` (address map) and `build/weekmap_wN.hunks.txt` (every remaining edit).

| Class | Week 1 | Week 2 | Week 3 | Meaning |
|---|---|---|---|---|
| same | 75.9% | 79.7% | 80.1% | Same instruction in a matched routine |
| unlogged | 2.3% | 2.1% | 2.1% | Branch one week's log didn't take; the code is in both ROMs |
| bytes | 8.6% | 8.2% | 12.7% | Routine not logged in week 4, but byte-identical in its ROM |
| aligned | 8.1% | 4.9% | 2.8% | Matched by whole-bank alignment (routine boundaries differed) |
| **edited** | 0.6% (233 hunks) | 0.7% (223) | 0.5% (164) | Same routine, a real local edit |
| **port** | 4.5% (3,123 ins) | 4.5% (3,367) | 1.7% (1,242) | No counterpart in week 4 |

Percentages count both sides of one-sided hunks, so they are approximate.

Port code by bank:
- week 1: `$87` 721, `$8A` 655, `$9F` 449, `$85` 298, `$88` 272, `$A0` 201
- week 2: `$9F` 1,001, `$87` 768, `$9E` 730, `$86` 235, `$A0` 161
- week 3: `$9E` 296, `$85` 240, `$86` 200, `$A0` 178, `$9F` 111

Port routines overlap little between weeks, so each week carries its own, roughly 7,700
instructions (well under 32 KB) in total.

How the merged engine handles each class:
- **same / unlogged / bytes / aligned:** nothing to do; week 4's code runs.
- **edited:** most hunks are a changed immediate (`CMP #$74` → `#$40`) or a few inserted or
  removed instructions. Each becomes either a per-week constant table indexed by the week
  number, or a branch on it. Each hunk needs review: some are bug fixes in later weeks that
  could simply be kept for all weeks.
- **port:** reassembled into free space, with its calls into shared code retargeted through
  the address map; week 4 code dispatches to it by week.

## 2. The week variable already exists

Every week runs `LDA #week : STA $7FFFF9` at boot (`$80:8041`). The rest of the game reads it:
- `$80:8A5A`: splits it into digits for display.
- `$8C:E7E3`: on file select (week 4 addresses), compares it with the week stored in the save
  file (`$70:2414`, WRAM copy `$7E:F414`) and takes a different path when they differ.
- `$8C:E8F0`: writes the current week into the save.

So the save file already records which week it was last played in, and the game has logic
for loading a save from another week. The merged ROM's boot menu writes `$7FFFF9`, and all
week-specific code keys off the same byte.

## 3. ROM layout (8 MB ExHiROM)

| Space | Size |
|---|---|
| Week 4 image: unique content | 2,528 KB |
| Week 4 image: empty / duplicate | 1,510 KB / 58 KB |
| Weeks 1–3 content not already in week 4 (2 KB chunks) | 3,618 KB (week 1: 1,694; week 2: 816; week 3: 1,108) |
| **Total needed** | **≈ 6.1 MB of 8 MB** |

Draft placement:
- **Week 4's lower 2 MB** (LoROM `$80`–`$BF`, engine and main data) keeps its CPU addresses:
  ExHiROM maps `$80`–`$BF:8000-FFFF` as 32 KB windows exactly like LoROM. Week 4 code there
  needs no address changes.
- **Week 4's upper 2 MB** (LoROM `$C0`–`$FF`: the fan-made intro/ending) moves to the
  `$00`–`$3D:8000-FFFF` windows. Only 3 references reach it from the main game (25 in total),
  so it is cheap to relocate. Caveat: `$00`–`$3F` run at SlowROM speed, which the intro's
  timing must tolerate.
- **Weeks 1–3 data and port code** go in the lower bank halves (`$C0`–`$FF:0000-7FFF` and
  `$40`–`$7D:0000-7FFF`) and in week 4's empty space, reached by long addresses and per-week
  pointer tables.
- **SRAM:** one 8 KB bank at the ExHiROM SRAM location; 132 logged week 4 instructions
  address `$70:xxxx` directly and get rewritten (plus any indirect accesses found later).

## 4. Next steps

1. **Data catalogue:** list each week-specific data block (rooms, sprites, graphics, text,
   overworld screens), the code that references it, and its format. Decide shared, per-week
   or superset for each.
2. **Review the edited hunks** (`build/weekmap_wN.hunks.txt`) and sort them into per-week
   constants, per-week branches, or later-week fixes that apply to all weeks.
3. **Proof of concept:** a build tool that takes the four user ROMs and produces a week 4
   ExHiROM image with the intro relocated and SRAM remapped. Week 4 should play identically.
   Then add one other week's data and code on top.
