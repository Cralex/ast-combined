# Week-specific data: catalogue (2026-12-10)

What data weeks 1–3 need that week 4 doesn't have, what it is, how the game reaches it, and how
the merged ROM can carry it. Week 4 is the base (see `docs/merge-plan.md`).

## Method

`tools/datamap.py` takes every ROM byte that each week read as data during the full
playthroughs (the code/data logs in `cdl/`) and checks it against week 4:

- **same:** week 4 has the same byte at the same address.
- **moved:** week 4 has the same 16 bytes somewhere else.
- **differs:** week-specific content.

Areas are named from the Japanese *A Link to the Past* disassembly (jpdasm). AST keeps the
Japanese data layout in banks `$80`–`$9F`. The expansion banks (`$A0`–`$BF`, added by the
restoration patches) were identified by tracing the code that reads them
(`tools/mesen/readers.lua`) and by searching for code that loads their bank numbers.

Limits:

- Only data that was read is counted. Content in places you never visited isn't counted, but
  you covered every week thoroughly.
- "Moved" uses 16-byte windows, so a few short matches are coincidences.

## How much differs

KB of data read during play that week 4 doesn't have at the same address:

| Area | Week 1 | Week 2 | Week 3 |
|---|---|---|---|
| Overworld Map32 tables (`$83`, `$84`) | 19.8 | 22.7 | 27.0 |
| Overworld screen data (`$8B`, `$8C:8000-B9FF`) | 11.0 | 15.6 | 17.1 |
| Title / file select screens (`$8C:BA00+`) | 0.7 | 1.4 | 2.1 |
| Overworld Map16 tiles (`$8F`) | 0.6 | 0.4 | 0.3 |
| Tile attributes (`$87`) | 0.5 | 0.5 | 0 |
| Dungeon sprite lists (`$89`) | 0.5 | 0.6 | 0.8 |
| Dungeon rooms (`$8A`, `$9F`, including the pointer tables) | 3.1 | 3.3 | 3.6 |
| Font (`$8E:8000`) | 0.2 | 0.2 | 0.2 |
| Compressed graphics (`$91`–`$96`) | 6.0 | 3.8 | 5.2 |
| Expansion tile maps (`$AA`–`$AF`) | 11.3 | 21.3 | 22.6 |
| End-of-week screen (`$B2`–`$B3`) | 50.9 | 48.6 | 50.6 |
| Graphics uploads (`$B8`) | 3.8 | 2.7 | 3.5 |
| Dialogue text (`$BC`–`$BD`) | 0.4 | 0.4 | 0.4 |
| **Main game total** | **≈ 109** | **≈ 122** | **≈ 134** |
| Intro / ending slideshow (`$C0`–`$FF`) | 262 | 63 | 59 |

The main game's week-specific data is small: about 365 KB for weeks 1–3 together. The earlier
estimate of 3.6 MB (merge plan section 3) counted every unique 2 KB chunk of each image, much
of which is never read or is the slideshow. The slideshow is the only large item. It is
self-contained, so each week can keep its whole slideshow: 2.4 MB of unique slideshow content
across all four weeks (feasibility report section 2).

So everything fits in 8 MB **even with** the 2 MB copy of the main game in banks `$00`–`$3F`:

- Free now: the lower halves of `$C0`–`$FF` (2 MB) and week 4's empty space (about 1.5 MB).
- Needed: about 0.4 MB of main-game data, plus the weeks 1–3 slideshow content that week 4
  lacks (at most about 2 MB).

## What each area is and how the game reaches it

### Overworld (`$82`, `$83`, `$84`, `$8B`, `$8C`, `$8F`)

- **Format:** 160 compressed screens are expanded through the Map32 quadrant tables into Map16
  tiles (decoded by `tools/overworld.py`).
- **Per week:** each week rebuilt the dictionaries, so they differ throughout. Even the Map32
  table addresses differ, for example top-right at `$83:B2FA`/`B330`/`B32A`/`B30C` for weeks
  1–4.
- **Reached by** long addresses in a few routines: the Map32 parser at `$82:EB00` (26–32
  references) and the Map16 users (about 29). Two 160-entry pointer tables (`$82:EDA4`,
  `$82:EF84`) are read by 8 instructions.
- **Decided (2026-12-10): option 2 wherever possible.** All weeks use week 4's overworld data
  and code, plus per-week overrides for the few screens that differ (week 3: 8, week 2: 23,
  week 1: 59), re-encoded against week 4's Map32/Map16 dictionaries, with any missing tile
  combinations appended. An overworld screen sweep checks every screen's final tiles and
  collision against the original week. Week 4's code then fits every week, including its
  hard-coded Map16 numbers (e.g. `$82:E325`).
- **Earlier option:** give each week its own copy of all overworld data (at most about 150 KB per week
  if whole banks are copied, less with only the tables). Give it its own copy of these access
  routines too, built from that week's own code, so the addresses inside are already right
  for that week. They only need moving to where that week's copy lands. Week 4 code calls
  them through a dispatch on the week number. This avoids re-encoding screens against week 4's
  dictionaries (feasibility section 4), which would be harder to verify.

### Dungeons (`$89`, `$8A`, `$9F`)

- **Format:** the room object and door pointer tables (`$9F:8000`, `$9F:83C0`, 24-bit entries)
  point to room tile data in `$9F` and `$8A`. Sprite lists in `$89` use ALttP's format
  (y, x, id; `$FF` ends a list).
- **Per week:** a few KB per week: the pointer tables plus the rooms that were rebuilt.
- **Reached by** long addresses into the pointer tables (about 35 instructions) and the sprite
  table (17).
- **Merge:** per-week pointer tables, with each week's changed room data placed in free space.
  The pointer tables are the only fixed addresses involved, so this is the same dispatch
  approach as the overworld.

### Expansion tile maps (`$AA`–`$AF`): the indoor room layouts

- **Contents:** the room layouts written by the restoration's Indoors patch. The Master Quest
  Indoors patches confirm this (see below): almost everything they change is in these banks.
- **Format:** 16-bit tile words. Several blocks of about 220 bytes sit at offsets
  `$xx20`–`$xxFE` within each `$100`, matching what the feasibility report described as floor
  data moved there from the satellite download memory.
- **Reached by** one routine, the same in all four weeks. The entrance sweep (below) found no
  other code reading these banks.
  - `$80:EAD8` takes the room number (`$A0`) and loads two 24-bit pointers for the room from
    tables at `$80:E778` and `$80:E928` (3 bytes per room).
  - It sets `[$7C]` to `$2A:8000` (the tile dictionary, read through the `$2A` low mirror of
    `$AA`) and `[$B7]` to `$8C:8000`.
  - The tile-map builder at `$80:EB0D` (`$80:EB17`–`EC76`) then reads through those pointers.
- **Merge:** per-week (and per dungeon set) copies of the room data and of the two pointer
  tables. One hook at `$80:EAE4` picks the tables by week and set. The dictionary pointer at
  `$80:EAF8` needs the same choice if the dictionary differs between weeks.

### End-of-week screen (`$B2`–`$B3`)

- **Contents:** in weeks 1–3, a full-screen picture plus its own display code at `$B3:F100`,
  which uploads the picture from `$B3:E100` by DMA. It is entered by `JML $B3F000` from
  `$A6:8F2F`. Week 4 keeps its ending code at the same addresses (the slideshow returns to
  `$B2:8000`), so these banks can't be shared.
- **Also read by** `$82:A01E`, which picks a graphics bank by the value of `$0414`
  (`$B3` by default, else `$32`, `$62` or `$20`).
- **Merge:** a per-week block of about 50 KB, plus a week dispatch at the `JML $B3F000`.

### Graphics (`$91`–`$96`, `$B8`)

- **Format:** compressed sheets, a few KB per week. Most of the bytes counted as "moved" here
  are sheets shifted inside their banks.
- **Reached by** the sheet pointer tables.
- **`$B8`:** a routine at `$B8:8097` uploads graphics by DMA from bank `$B8`, using a table of
  addresses at `$B8:8500` indexed by `$7FFFA0`.
- **Merge:** per-week sheet pointer tables, with changed sheets in free space.

### Text (`$BC`–`$BD`, font at `$8E:8000`)

- **Dialogue:** at `$BC:8000`. At boot, `$9C:C097` scans all of it and builds a pointer to
  every message at `$7F:71C0`. Only a few hundred bytes differ per week after allowing for
  shifts.
- **Merge:** per-week text blocks, selected by changing the start address that `$9C:C09C`
  loads (`LDA #$8000` and `LDA #$00BC`). That one routine is the only reader.

### Intro / ending slideshow (`$C0`–`$FF`)

- **Per week:** each week has its own slideshow, built the same way as week 4's (already
  relocated by `tools/build_exhirom.py`).
- **Merge:** keep each week's whole slideshow and dispatch the two entry jumps (`$9C:D226`,
  `$A8:8138`) by week. Share 32 KB banks that are identical across weeks.

### Smaller items

- **Tile attributes (`$87`):** weeks 1–2 differ from weeks 3–4. These are tables next to the
  tile-detection code, which also differs. They go with that code's per-week port.
- **Title and file select screens:** small tile maps. Per week, or keep week 4's.

## Master Quest dungeons (optional second dungeon set)

Each week's Master Quest Indoors patch (`indoors_wN_MQ.ips` from the site's `mqindoors.zip`)
replaces the Official Indoors patch. Compared with your Official ROMs:

| Week | Bytes the patch writes | Bytes that differ | Where |
|---|---|---|---|
| 1 | 23,365 | 2,904 | `$AA`–`$AF` |
| 2 | 45,102 | 7,796 | `$AA`–`$AF` |
| 3 | 56,865 | 10,187 | `$AA`–`$AF`, plus 2 bytes of code |
| 4 | 61,687 | 11,112 | `$AA`–`$AF`, plus 2 bytes of code |

- **Also changed:** the header title (`$80:FFCD`, cosmetic), and in weeks 3 and 4 one `JSR`
  target at `$A0:8474` (`$86F0` → `$8700`, which skips a special case for room `$7C`).
- **Space:** about 32 KB of differing bytes, under 190 KB even if every written range is
  carried whole.
- **Merge:** a second set of indoor room data per week, chosen by the same pointer-level
  dispatch as the per-week data, plus one branch on a dungeon-set flag at `$A0:8474`.
- **Dungeon-set flag:** belongs in the save file (one bit per file, kept when the file moves
  to the next week), set when the player creates a new file.
- **To check:** whether item placement in dungeons (week 4's Upgrade patch has separate
  Official and MQ versions) needs a per-set variant too.

## Entrance and room sweep (2026-12-10)

`tools/mesen/sweep.py` loads each week's save, then warps to every dungeon entrance, or to
every room number. A room warp enters entrance `$12` and replaces the room number right after
the loader stores it (`$82:D008`). After each warp it records the room, a fingerprint of the
screen, and which code read the expansion banks `$A0`–`$BF`. A watchdog catches warps that
hang the game. Results go to `build/sweeps/` (not committed: they depend on the save used).

- **Entrances:** AST has 92 (`$01`–`$5C`). The entrance table at `$82:C3CE` has 93 entries;
  beyond it, the loader reads other data and hangs. Each entrance leads to the same room in
  all four weeks.
- **Rooms:** AST has 144 (`$00`–`$8F`). The room pointer tables at `$80:E778` and `$80:E928`
  hold 144 entries each. All 144 load in every week without hanging.
- **Readers of the expansion banks** (the same code in all four weeks):

  | Bank | Read by | Contents |
  |---|---|---|
  | `$AA`–`$AF` | `$80:EB17`–`EC76` only | indoor room data |
  | `$BC` | `$9C:C0B1` | dialogue text (message index at boot) |
  | `$B8` | `$B8:80AA`–`814E` | graphics uploads |
  | `$A4`, `$A8`, `$A9`, `$B0` | `$A4:806D`, `$A8:806D` | sound program and music uploads |
  | `$A0` | code in `$A0` itself, partly through the `$20` mirror | the expansion patch's own tables |

- **Testing the merged ROM:** run the same sweep from the same save. Every room's fingerprint
  should match the original week's.

## Open items

1. **Readers of the expansion banks.** Done for dungeons (see the sweep section above).
   Overworld screens still need a sweep of their own. Previously: the tracer only reached
   what its scripted inputs reached (the opening house and title). A harness that warps to every
   dungeon entrance and overworld screen would cover all readers. It would also serve later
   as a per-room comparison test of the merged ROM against each original week.
2. **Graphics and room pointer tables:** confirm their addresses in each week (jpdasm names
   give the Japanese layout; AST may have moved some).
3. **Slideshow:** count identical 32 KB banks across the four weeks to fix the slideshow's
   real size.
