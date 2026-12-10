# AST multiboot: feasibility report (scoping pass, 2026-12-04)

Input: the four "Official version" ROMs from bszelda.zeldalegends.net (repatched 09/21/20).
Each is 4 MB LoROM, FastROM (map `$30`), 8 KB SRAM, with a 512-byte copier header.

## 1. Why a plain multiboot can't work

- Four × 4 MB = 16 MB. No standard SNES memory map goes past 8 MB (ExHiROM).
  snes9x caps ROMs at 8 MB, and FXPAK/EverDrive support the same layouts.
- The game reads its ROM through fixed bank addresses, and ROM can't be written at runtime.
  So "patch week N in at boot" is impossible on carts and emulators.
- The only chips that switch banks (SA-1, S-DD1, SPC7110) remap the wrong regions for a
  4 MB LoROM game, and they also top out at 8 MB.

**Conclusion:** one ROM needs the code changed, either by merging into one engine or by
relocating four engines.

## 2. How the 4 MB images are built

Read from the restoration IPS patches. Offsets include the copier header.

| Region (LoROM banks) | Origin | Notes |
|---|---|---|
| `$00`–`$1F` (1 MB) | Original broadcast dump for each week | The real per-week game |
| `$20`–`$3F` (1 MB) | **Base patch** (Roto / Dreamer Nom) expands to 2 MB | ALttP assets (world map, sound), floor data moved from BS-X PSRAM (`$4A`–`$4F`) to `$2A`–`$2F`. Indoor patches write each week's room layouts here |
| `$40`–`$7F` (2 MB) | **Intro/End patch** (Con, ASM by DaMarsMan, 2009) expands to 4 MB | Broadcast intro and ending sequences |

Also applied, each with a separate file per week: Upgrade, English translation, Sublines.

Unique content after removing duplicates (2 KB chunks, zero/FF chunks ignored):

| Region | wk1 | wk2 new | wk3 new | wk4 new | Total |
|---|---|---|---|---|---|
| `$00`–`$1F` | 1016 KB | 486 KB | 686 KB | 486 KB | **2.6 MB** |
| `$20`–`$3F` | 336 KB | 172 KB | 192 KB | 342 KB | **1.0 MB** |
| `$40`–`$7F` | 1082 KB | 560 KB | 440 KB | 348 KB | **2.4 MB** |
| | | | | | **≈ 6.1 MB** |

So the content fits in 8 MB, but only if it's shared at a finer grain than whole banks.
Counting whole unique 32 KB banks gives 10.5 MB (`$00`–`$1F`: 117, `$20`–`$3F`: 65,
`$40`–`$7F`: 148 banks), which does not fit.

## 3. AST compared with ALttP JP 1.0 (jpdasm)

- **Data** in banks `$00`–`$1F` largely keeps the JP layout, so jpdasm labels apply directly:
  `$03`/`$04` Map32 tables, `$0F` Map16 definitions, `$11`–`$17` compressed graphics,
  `$1F` room object/door pointers, `$0B`/`$0C` overworld screen data.
  (The Map32 quadrant tables are smaller in AST than in JP, and their size varies by week.)
- **Code is relocated.** Routines are not at JP addresses. For example, the overworld
  screen loader is at `$02:E9F4` in AST against `$02:F301` in JP, and the Map32 parser at
  `$02:EB00`. jpdasm has to be matched by instruction pattern, not by address.
- Engine code is nearly identical across weeks (banks `$00`–`$02` differ by 17–1084 bytes),
  but not completely: bank `$07` (Link's movement, swimming, tile detection) differs
  between weeks 1–2 and weeks 3–4.

## 4. Week differences found so far

The big differing blocks are data:

- overworld Map32/Map16 tables and screen data
- graphics sheets (`$11`–`$17`)
- dungeon room data and pointers (`$0A`, `$1F`)
- overworld screen pointer tables (`$82:EDA4`, `$82:EF84`, 160 entries)
- text

### Overworld claim ("weeks 1–3 incomplete, week 4 is a superset")

**Confirmed in substance (2026-12-05).** `tools/overworld.py` decompresses all 160 screens
in each week and expands them to final 8×8 tile words. It reads each week's own Map32
quadrant table addresses: top-right and bottom-right sit at `$83/$84:B2FA`, `B330`, `B32A`
and `B30C` for weeks 1–4. Collision comes from the shared tile-type table at `$8E:AFD7`.

- Final tile words (and collision) are **identical to week 4** on every screen except:

  | Week | Screens that differ from week 4 | 8×8 tiles changed |
  |---|---|---|
  | 1 | 59 (34 Light World + 25 others, incl. `$80`–`$9B` specials) | 21,651 |
  | 2 | 23: `02 03 07 0B 0C 13 14 23 24 2A 2B 33 34 36 39 3B 3C`, `6A 6B 73 74 7B 7C` | 10,795 |
  | 3 | 8: `02 03 07 0B 0C 14 3B 7B` | 4,379 |

  Each week opens more of the map, as you described. The differing screens should be the
  obstacles and unfinished areas. That still needs a visual check, but collision changes on
  exactly those screens.
- The Map32/Map16 *dictionaries* are rebuilt per week (only 300–550 of 4096 Map16 entries
  match), but they produce the same tiles. So a merged ROM can use week 4's overworld
  dictionaries plus a small set of per-week screen overrides, re-encoded against week 4's
  dictionaries. Any tile combination week 4 lacks gets appended.
- Screens `$40`–`$7F` mirror `$00`–`$3F` almost exactly (AST has no Dark World).

## 5. Two possible designs

Both need a **complete map of every bank reference** in all four ROMs: long addresses, `dl`
tables, bank bytes loaded as immediates, and data bank register setup. That's the main cost
either way.

**A. Merged engine (your preferred option).** One engine; each week-specific data block
is chosen by a "current week" variable. Each difference needs a decision (shared,
per-week, or superset), and code differences like bank `$07` need merging too.
Smallest ROM, most work, and the most chance of subtle gameplay changes.

**B. Four relocated engines in one 8 MB ExHiROM.** Each week keeps its own code byte for
byte; only bank numbers are rewritten. Shared assets are stored once.
More mechanical and behaviour-preserving, but the address space is tight:
- ExHiROM gives 128 LoROM-shaped 32 KB windows (`$00`–`$3F` and `$80`–`$BF`, `:8000-FFFF`).
- The rest is only reachable as lower bank halves.
- The intro/end region (2.4 MB unique) must be compacted, by understanding that fan-written
  subsystem.

**Save sharing works the same way in both:** all weeks already use the same SRAM layout. In
ExHiROM the SRAM moves from `$70:0000` to `$A0`–`$BF:6000`, so every SRAM access gets
rewritten to one shared 8 KB bank. That meets the "same save bank" requirement.

A middle path is possible: start with B as the scaffold, then merge identical engines
(e.g. weeks 1–2 or 3–4 where the code matches) to free space.

## 6. Proposed next steps

**Decision (2026-12-05): merged engine (A).** It is more flexible for optional patches
added later as runtime or build options. Mesen2 2.1.1 is installed for code/data logging
(logs go in `cdl/weekN.cdl`).

1. **Tooling:** a 65816 disassembler that follows code paths and tracks the M/X flags
   (Python), seeded by Mesen2 code/data logs captured from short play sessions of each
   week. Output: every bank reference, per week.
2. **Pattern-match jpdasm routines** onto AST code, to carry over names and data formats.
3. **Overworld renderer** (graphics + palettes) to test the week-4-superset claim visually.
4. **Pick A or B** based on how many references (1) turns up and how much (3) shows the
   overworld can be shared.
5. **Boot menu, ExHiROM header, build tool** that patches user-supplied ROMs (we ship
   no game data; ROMs are git-ignored). Later: the site's optional patches (timer,
   mascot sprites, subtitles, MQ indoors) as build-time or menu options. Most of them are
   per-week IPS files that touch the same regions analysed here.

## Reference material

- jpdasm (ALttP JP 1.0 disassembly): https://github.com/spannerisms/jpdasm
- snesrev/zelda3 (C reimplementation): https://github.com/snesrev/zelda3
- AST patches and notes: https://bszelda.zeldalegends.net/sekibanfiles.shtml
  (`technical.txt`, patch readmes; the Base patch notes document the BS-X PSRAM tricks)

## 7. Code comparison (updated 2026-12-06: week 1 and week 2 both fully played)

`tools/dis65816.py` disassembles each week from its Mesen2 logs (week 1: 68,944 logged
instructions; week 2: 74,170). `tools/match_routines.py` pairs routines across weeks with ROM
addresses masked out. Week 1 against week 2, by share of week 1's instructions:

| Category | Share | Meaning |
|---|---|---|
| Identical (44% logged in both, 14% same bytes at the same address but not reached in the week 2 log, 0.4% moved) | ~58% | Share one copy |
| Near-identical (fuzzy ≥ 0.85, 218 routines) | ~37% | Same routine with small edits. 89 differ by 3 instructions or fewer; some of that is routine-boundary noise, some real edits (e.g. a `BEQ` replaced by `NOP NOP` at `$82:83AA`) |
| Week 1 only | ~4% (62 routines, 2,990 ins) | Mostly bank `$9F` (1,105 ins), then `$86`, `$85`, `$9B`, `$A0` |

Week 2 adds 5,277 instructions that have no counterpart anywhere in week 1, concentrated in
`$9F` (2,124), `$9E` (982), `$86` (994) and `$85` (386). In JP, `$85`/`$86` hold sprite
(enemy/boss) logic, so those are likely each week's own enemies and bosses.

Each week's code is a fresh build of slightly different source, so inserted code shifts
addresses inside a bank. Comparisons have to use the instruction stream, not raw bytes.

### Week 3 (2026-12-07: full play including minigame and side content)

70,677 instructions logged, on par with weeks 1 (68,944) and 2 (74,170). Compared with weeks 1
and 2 combined: 48% identical, 38% near-identical, 9% identical bytes not yet logged in the
earlier weeks (or moved), and 5% (3,768 ins) with no routine-level match. About half of that
5% is made of 6-instruction runs that also appear in weeks 1/2.

The unmatched code is spread across `$86` (642 ins), `$9F` (623), `$A0` (611), `$9E` (486),
`$87` (452) and `$85` (422). That is the same pattern as week 2: sprite banks (`$85`/`$86`,
likely the week's own enemies and bosses), the week-specific `$9E`/`$9F` code and the
restoration code in `$A0`. Bank `$87` (Link's movement) shrank with each log: 2,007 unmatched
instructions after the first dungeon, 1,140 after both, 452 now. Most of the apparent rewrite
was code the earlier weeks' logs had covered but week 3's had not.

### Week 4 (2026-12-09: full play, every reachable area)

84,036 instructions logged, the most of any week (weeks 1–3: 68,944 / 74,170 / 70,677).
Compared with weeks 1–3 combined: 53% identical, 29% near-identical, 13% identical bytes not
yet logged in the earlier weeks (or moved), and 5% (4,441 ins) with no routine-level match;
about half of that 5% is made of 6-instruction runs seen in weeks 1–3. The unmatched code is
in `$9F` (747), `$86` (574), `$9D` (520), `$9E` (504), `$85` (480), `$A0` (431) and `$9C` (244).

Exact routine matches by week: week 1 989 routines (26,219 ins), week 2 1,124 (33,700),
week 3 1,108 (33,296). Weeks 2 and 3 are closer to week 4 than week 1 is.

### Summary of the code survey

All four weeks share one engine. In each week, roughly 85–95% of logged code is identical or
near-identical to code in the other weeks, and the week-specific remainder sits in the same
places: sprite banks `$85`/`$86` (likely each week's enemies and bosses), the `$9C`–`$9F`
region, and the restoration code in `$A0`. Week 4 has the largest logged coverage and the full
overworld, so it is the natural base for the merged engine; the other weeks' differences
become week-specific additions to it.
