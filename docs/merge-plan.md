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

## 4. Week 4 in the 8 MB layout (test build, 2026-12-10)

`tools/build_exhirom.py` converts week 4 to an 8 MB ExHiROM image (`build/ast_w4_exhirom.sfc`).
It differs from the section 3 draft in one deliberate way: banks `$00`–`$3F` hold a **copy of
the main game** instead of the intro. The main game calls and reads through the `$00`–`$3F`
mirror banks in places (10 `JSL`s and 3 data reads in logged code; possibly more through
pointers that can't be identified statically), and the copy keeps all of them working. The copy
costs 2 MB. It can be reclaimed later by logging mirror-bank accesses during play.

| Change | Count |
|---|---|
| Save RAM long addresses `$70:xxxx` → `$A0:6000 + (xxxx & $1FFF)` (the game relies on 8 KB mirroring, e.g. `$70:2414` = `$0414`) | 155 |
| Save routine at `$80:8996` that sets the data bank to `$70` and uses short addresses | 1 bank load + 5 operands |
| 24-bit pointer tables into save RAM at `$8C:EA12` and `$8C:EA1E` (file select) | 8 entries |
| Intro/ending slideshow moved from `$C0+n:8000` to `$40+n:0000` (`JML` chain, `JSR`s, DMA bank and address) | 28 + 120 + 192 |

`tools/extend.py` follows branches and calls statically from the code/data logs (about 11,000
extra instructions for week 4), which found save accesses the playthroughs never reached.

**Verification:** `tools/mesen/` runs both ROMs headless in Mesen2's test runner with identical
scripted inputs from a cleared, reset console, and compares hashes of WRAM every 16 frames and
of save RAM every 512 frames. Over 27,200 frames (intro, file select, new file, gameplay with
periodic saves) WRAM and save RAM were identical, apart from values that hold remapped
addresses: return addresses from the moved intro on the stack and save pointers in `$00`–`$0F`.
Both are excluded from the hash. The harness is not perfectly repeatable (the emulator runs a
few frames before the script attaches), so rerun a mismatch before trusting it.

**Play-test (2026-12-10):** a week 3 save continued in the converted ROM without issue, through
week 4's first dungeon and the sword upgrade. The original week 4 ROM then loaded the save the
converted ROM wrote, and the two ROMs showed pixel-identical frames 1,500 frames after loading it
(`tools/mesen/shot.sh` with a starting save). The save's checksum at `$0002`/`$0004` did not
match its data, but no week ever reads it back, and saves written by the original week 4 ROM
fail it too, because many routines write save RAM directly without updating it.

The intro slideshow looks and sounds correct in the converted ROM (checked by hand). The
whole of week 4 was then played to the end in the converted ROM from a save begun in week 3:
the results screen showed the week 3 score carried over, and the ending's animations and
pictures were correct. The week 4 conversion is fully verified.

## 5a. Review of the edited code (2026-12-10)

`tools/hunks.py` sorts the edited hunks from `weekmap.py` into kinds. Counts are hunks for
weeks 1/2/3 against week 4:

| Kind | Hunks | What it is | Handling |
|---|---|---|---|
| Constant | 124/128/82 | Addresses and ID numbers in each week's own data: Map16 tile numbers (`$82:E325`, `$8F:F3F0`, `$9B:B84E`), pointers built from two immediates (`ADC #lo / LDA #hi`, bank `$9F`), data that moved by 2 bytes (`$8A`), the end-of-week screen's bank (`$B3` in weeks 1–3, `$B7` in week 4), slideshow DMA banks | Goes with the per-week data: each week's copy of its data-access routines carries its own values |
| Added in week 4 | 35/33/29 (53 routines) | New behaviour and fixes, mostly in player (`$87`) and sprite code (`$85`, `$86`, `$88`, `$89`) | Keep for all weeks unless testing shows otherwise |
| Removed in week 4 | 28/27/20 (50 routines) | Behaviour earlier weeks have, e.g. bottle cycling in the item menu (`$8A:C840`) and an item effect in weeks 2–3 (`$88:B9D3`) | Week 4's version by default; a week gets its own routine back where its content needs it |
| Rewritten | 29/20/14 (37 routines) | Same | Same |
| Hook in week 4 | 6/6/5 (7 routines) | Week 4 calls restoration-patch code (`$A0`–`$BF` or the `$20`–`$3F` mirror) where earlier weeks run inline code, e.g. on overworld screen changes (`$82:E0A5`) | Keep; check that the hooked code doesn't assume week 4's map |
| Hook in weeks 1–3 | 5/0/1 | The reverse | Review with the routine |
| Other | ≤ 10 per week | The week number at `$80:8041`, scratch-register differences, routine-boundary artefacts | Nothing to do |

Reading every structural edit by hand would be slow and error-prone. Testing settles it more
reliably: build one week's data onto the week 4 engine, then compare against the original week
with the room sweep and the lockstep run from the same save. Each divergence points at a
routine that needs that week's own version.

## 5b. Design for adding weeks 1–3 (2026-12-10)

**Mirror census.** `tools/mesen/sweep.py --mirror` traced every instruction run and byte read
through the `$00`–`$3F` mirror while sweeping all 92 entrances and 144 rooms, in all four
weeks. The same 8 banks are used in every week:

| Bank | Used for |
|---|---|
| `$00` | Engine code that runs in bank `$00` (many pages across `$00:8000`–`$FF00`) |
| `$20` | Restoration-patch code (`JSL $2086xx`, `$2089xx`) |
| `$2A`–`$2F` | Room data, read by `$80:EB0D` through the pointer `$80:EAD8` sets to `$2A:8000` |

So the 2 MB copy of the main game can shrink to those 8 banks, which frees 56 of the 64
`$xx:8000`–`FFFF` windows (`$40`–`$7D:8000`, also visible at `$00`–`$3D:8000`). A play-test
build should watch the freed windows and warn on screen if anything touches them, as a check
on gameplay the sweeps don't reach.

**Where code keeps its address.** Share of each week's mapped code that sits at the same
address in week 4: week 1 70%, week 2 70%, week 3 91%. Banks below 95%: `$87` and `$8A`
(weeks 1–2), `$8C`, `$8F`, `$9F`, `$A0`, `$B3`, and partly `$85`, `$9C`, `$9E`. Calls into
any other bank need no change between weeks.

**Plan:**

1. **Windows for heavily changed banks.** For each of weeks 1–3, copy that week's own version
   of each heavily changed bank (code and data together) into a free window at the same
   offsets. Everything inside a copied bank keeps working unchanged: branches, `JSR`s,
   data-bank-relative reads (`PHK : PLB`), in-bank pointer tables. Expected about 17–20
   windows per week:
   - overworld `$83`, `$84`, `$8B`, `$8C`, `$8F`
   - rooms and objects `$9F`
   - expansion code `$A0`
   - end-of-week screen `$B2`, `$B3`
   - player and sprite code `$85`–`$87`, `$9C`, `$9E`
   - weeks 1–2 also `$8A`
2. **Links into and out of the windows.**
   - Long references inside a window copy (`JSL`, `JML`, long operands, bank numbers loaded
     for pointers or the data bank) are retargeted: to the same week's window if that bank
     has one, otherwise to week 4's address for the same routine (from the weekmap address
     map, which is mostly the identical address).
   - Week 4's entry points in a windowed bank get a 4-byte `JML` to a small dispatcher, which
     goes to the active week's copy, or runs week 4's displaced instructions and returns. This
     catches every way of reaching the routine, including jump tables such as the mode table
     at `$80:80EE`.
3. **Room data in the lower halves.** Each dungeon set (4 weeks × Official/MQ) needs 6 banks,
   48 in all, too many for windows. They go in the free lower halves (`$C0`–`$FF:0000`–`7FFF`)
   instead. The room lookup (`$80:EAD8`) and the tile builder (`$80:EB0D`) get a small rewrite:
   pick the set's pointer tables by week and dungeon set, and map its banks to the new
   locations.
4. **Lightly changed banks.** Week-specific code or tables in other banks (for example the
   room tables at `$80:E778`, and the constants in `$82` and `$9B`) are handled by individual
   hooks.
5. **Test** each week's mode against its original week with the room sweep (screen
   fingerprints) and a lockstep run from the same save, then by play.

## 5c. Proof of concept: week 3 and week 4 in one image (2026-12-10)

`tools/build_merged.py --week 3` builds `build/ast_merged_w3.sfc`: week 4 as verified, plus all
of week 3 running from its own copy in the low banks (`$00`–`$3F:8000`, SlowROM speed), with
week 3's slideshow in the lower halves of `$C0`–`$FF`. The vectors point into week 3.

Rewriting week 3 for its new banks needed more than the 24-bit operands in its code. Each
place the game keeps a bank number elsewhere became a general rule in the builder:

- bank numbers loaded as immediates for a pointer's bank byte, the data bank, or DMA; also
  when stored by one routine and used by another (direct-page pointer banks from `$10` up)
- a bank passed in `A` to a routine whose first instruction stores it (`$80:8969`, sound
  uploads), and DMA helpers that take the bank in `A`'s high byte (`$A8:8040`)
- `MVN`/`MVP` block moves
- RAM variables that hold a bank (`$1E7E`, set from `$8C:E375` by the player's gender)
- bank bytes in ROM tables: split tables (low, high and bank parts, sized by the spacing
  between the parts and ended where another table part begins: the two graphics sheet table
  sets in `$8E` overlap), 24-bit tables (followed while entries look like ROM pointers), and
  single tables (the run of bank values)
- slideshow code that the logs missed: every slide bank carries a copy of the same program,
  so code flags are copied from a logged copy where the opcodes match

Testing watched for any access by week 3 to week 4's banks or to the slideshow area (where an
unrewritten save RAM access would land) and traced jumps into RAM.

**Play-test (2026-12-10):** the intro plays through, and week 3 plays correctly: the overworld,
flying to the previous weeks' dungeons and collecting the items outside them, and the first
week 3 dungeon. Earlier builds showed corrupted room graphics, wrong dialogue and a freeze
after the XL bag, all caused by the overlapping graphics tables.

**Still open:**
- **Speed.** Week 3's code runs at SlowROM speed from the low banks, so busy rooms may slow
  down more than in the original. Week 3 reaches gameplay about 300 frames later after the
  same button presses, so frame-exact comparisons don't apply to this build.
- **Space.** A whole copy per week doesn't fit for weeks 1–3 together. Measured
  (2026-12-10): 183 distinct main-game banks and 149 distinct slideshow banks across the four
  weeks (10.6 MB). Only data-only banks can be shared whole with week 4 (13–14 per week; every
  bank with code refers to some bank that differs), leaving about 50 banks per week against 64
  spare windows in total. Sharing slideshow pictures whole brings the slideshows to 3.2 MB
  (101 banks). So adding weeks 1 and 2 needs sharing inside banks: per-week copies only of
  the routines that differ, hooks for small differences, and data relocated item by item
  through the known pointer tables (graphics sheets, overworld screens, rooms, text). Week 3
  now shares its 14 identical data-only banks with week 4.

## 5d. Sharing between week 3 and week 4 (2026-12-11)

- **Shared banks:** week 3 uses week 4's fast copy for 18 banks: 14 identical data banks, plus
  4 code banks through 78 automatically generated week hooks (`tools/hooks.py`). Week 3 now
  needs 46 of the 64 windows. Banks with differing data, including bytes no playthrough
  logged (graphics copied by DMA don't show as reads), aren't shared.
- **Neutral routines:** about 320 routines are identical in both weeks and touch nothing
  week-specific, so week 3 calls week 4's copy (e.g. the jump-table helper `$80:8801`).
- **Bugs that testing found, all fixed:**
  - A split table's bank part ran over the save check's constant `$55AA` (`$8C:E3A9`), so
    every save looked invalid. Tables now end before any other data access.
  - Graphics-sheet entries that the week 3 playthrough never loaded kept week 4's banks, so
    some sprites showed week 4's graphics. Now every bank entry of a split table moves.
  - Week 4's room tables pointed through the low mirror into week 3's rooms.
  - Some "neutral" routines set their own data bank and read week 4's tables.
- **Second round, from play-testing the overworld (2026-12-11):**
  - *Week 4 NPCs in week 3 after a dungeon exit or flute trip.* Routines are split at every
    entry point, so a stub like `LDY #$00 : BRA common` ($8D:B9E6) passed as neutral and ran
    on into week 4's `PHK : PLB` code and sprite tables. Neutral routines now need every
    branch target and fall-through outside them to be neutral too (418 → 236 at the time).
  - *Hang after leaving the forest entrance $20.* Code reached only through jump tables
    wasn't logged, so it was never rewritten and jumped into week 4's banks
    ($86:B5DF `JSL $9F9DE0`). `tools/extend.py` now reads inline tables after
    `JSL $80:8801` / `$80:881C` and RTS dispatch (`LDA tbl,Y : DEC A : PHA : RTS`), which
    added about 13,000 instructions per week.
  - *Cut bushes, lifted rocks and opened doors drawn wrong.* `$82:F169 LDA #$1000 : STA $CC`
    stores a tile attribute; because `[$CB]` is a pointer in bank $81, the $10 was taken for a
    bank and became $90 (vertical flip). Direct-page bytes that are pointers elsewhere now
    only count as banks for values from $80 up.
  - *World map background missing in week 4.* `$8E:9419 LDA #$21 : STA $02` loads the Mode 7
    map through `[$00]` from the low mirror, which in the merged image shows week 3. Week 4's
    low banks $01–$3F now move to $81–$BF wherever they're used as banks.
  - Immediate loads are now followed only through their own register (`LDY #$06` was taken
    as the bank stored by a later `STA $02`).
  - `sweep.py --exit` walks back out of every entrance and records the area, the sprite types
    loaded and a hash of the background tilemaps, to check the full overworld load.
- **Third round, from play-testing dungeon 1 (2026-12-11):**
  - *Room backgrounds missing after a room change in week 3 dungeon 1, and staying missing.*
    Three neutral routines dispatch through `JSR ($xxxx,X)` tables in their own bank
    ($81:B957, $82:8395, $82:859C), whose targets were never checked. Week 3 called them for
    every dungeon room change ($02:8ACE and others), so it ran week 4's transition code with week
    4's room data. One target, reached through $82:859C, calls the sound upload at
    $80:844D, which ends `PHK : PLB : RTL`: harmless in week 4, where the data bank is always
    $80, but it left week 3 with data bank $80. From then on every bank-0 table read came
    from week 4, including the graphics sheet tables (tiles decompressed from week 4's
    $94/$96). Neutral routines may no longer contain indexed or indirect `JMP`/`JSR`, or
    calls to the inline jump-table helpers (279 → 276 routines for week 3).
  - `sweep.lua` now counts frames where the data bank at the mode dispatcher isn't the
    dispatcher's own bank, and `sweep.py` prints a warning with the first entrance or room.
  - *Pit walls drawn as pit, and the pit hurting instead of dropping a floor (room $42).*
    The same data bank $80 again, by another route: game mode $15 ($02:8565) never ran in
    any logged playthrough, so its `JSL $8083D0` was never rewritten and reached week 4's
    `PHK : PLB`. `tools/extend.py` now takes the 24 mode-table entries as entry points,
    follows in-bank `JSR`/`JMP (abs,X)` tables, and continues after a call whose target's
    logged code returns (no pull below its own pushes, no inline-table dispatch) even if no
    logged call returned. About 17,000 more code bytes per week; week 3 now shares 19 banks
    (5 with 270 hooks). `$02:878C` still holds an unrewritten call, but nothing reaches it.
  - *Room graphics changing after opening the dungeon map.* The data bank $80 once more:
    week 3's map and menu code dispatches through `JSL $80:881C` tables of 3-byte addresses
    ($0A:A12D), whose bank bytes were never rewritten, so it ran week 4's $8A routines, one
    of which calls the sound upload's `PHK : PLB`. This was so from the first merged build.
    The builder now rewrites the banks in those inline tables (16 entries in week 3).
  - *Room $02's key chest (week 3, dungeon 1) shown as opened.* An original bug in every
    week: the save routine ($80:8996, also $9C:D28F) copies the game data to $70:2000 and then
    stores a checksum at $70:0002 and $70:0004. With the 8 KB of save RAM all four ROMs
    declare, $70:2000 is $70:0000, so each save overwrote the flags of rooms $01 and $02.
    Nothing reads the checksum; the builder now turns those stores into NOPs (5 per week).
    The user's save was repaired by clearing room $02's chest and key bits (doors kept).
  - *Garbled text box (the mole's hint; later the princess).* An original bug, in every week.
    The broadcast code runs in the NMI handler every frame, lag frames included
    (`JSL $80:F804` at `$80:81C5`). The subtitle step ($B8, from the restoration patch) does
    `STA $00` at `$B8:8074`, and the NMI handler saves A/X/Y/D/B but not the scratch bytes.
    On a lag frame the main code is interrupted, and the dialogue's character drawer
    (`$8E:9E4F`-`$9EB6`) keeps its pass counter in `$00` (set to 1: two passes). A subtitle
    step there leaves one letter half-drawn (writing 0) or smeared, until the box closes.
    That's why it was rare, hit different NPCs, and never came back from a savestate.
    Measured on a new game in the original week 3: 3 of 24 subtitle steps fell on lag
    frames, all in dialogue (at `$8E:A042`, just before the drawer, so harmless that time).
    Writing 0 to `$00` mid-letter reproduces the look: "all ·f your". The builder points
    each week's `$80:F804` stub at a wrapper that saves and restores `$00`
    (`keep_scratch`). The subtitle DMA also ends with `PHB … PLA` instead of `PLB`, which
    leaves the data bank at $B8 for the rest of that NMI. That's harmless, because the rest
    only touches low RAM and registers, which are mirrored there, so it stays as it is.
  - *Week 3 ending: one-frame flash before the witch.* The user saw it in the original ROM
    too, so it isn't from the merge. Possible polish later.
  - *Test harness.* The lockstep used to press Start for one frame every 40 frames. The
    intro takes Start only after a point that moves with CPU timing, so with the
    `keep_scratch` wrapper (a few cycles per NMI) the merged build missed one press and ran
    40 frames behind from then on. A wrapper with two NOPs in place of `STA $00` (1 cycle
    more) didn't miss it. The lockstep now sends a burst of presses (every other frame for 10
    frames). Compared against the originals with the same fix, the module streams match, and
    only 14 of 1,700 samples differ. All 14 are before frame 900: the boot sound upload runs
    1-2 frames earlier in the merged build (same writes, same order), plus the known
    bank-byte stretch. The room sweep's last field (a hash) differs between two runs of the
    *same* ROM (3 of 72 rooms), so single-room differences there are noise; the mode and
    room fields are what count.
  - *Speed.* Idle-loop passes from a clean boot match the original within one pass (dungeon:
    2,237,140 vs 2,237,142): the originals' busy code already runs in slow banks, so week 3
    needs no move into the fast region to match. Week 4's slideshow already plays from the
    slow region, and slideshows are mostly DMA, so all slideshows could live there.
  - *More sharing.* `extend.py` continues past `PLP` when the matching `PHP` is on the same
    path with balanced pushes; the hook finder skips filler bytes after unconditional jumps
    (week 4's restoration JMLs, e.g. $87:AEA7). Week 3 now shares 22 banks ($85, $87, $9E
    added; 874 hooks), 42 windows used. The hooks cost about 1.4% of idle time in the
    overworld (none measurable in the dungeon); most are long calls into unshared banks.
  - The black flash at the top of the screen when opening the menu is the original game's:
    the frames match the original week 3 exactly.
- **Verification (after the second round):** booted into week 4, the merged image runs in
  lockstep with the original for all 1,700 samples; the only WRAM difference is the pointer
  bank at $D2 ($B0 for $30, the same ROM), and save RAM is identical. In week 3, 138 of 144
  rooms give the original's exact fingerprint; the rest differ by animation or enemy timing,
  because week 3 runs slower from the windows. The exit sweep matches the original at 83 of
  84 entrances (the other is an octorok that despawns at a different moment); entrances
  $51 and $54-$57 hang in the original week 3 too. After the third round: the same, except 136
  of 144 rooms match the sweep's fingerprint, and screenshots of the 8 others match the
  original's.
  After the mode-table fix: week 4 unchanged; 142 of 144 week 3 rooms match; the exit sweep
  matches at 87 of 88 entrances (the octorok again); no data bank warnings. Verification now
  runs 4 emulators at once (about 12 minutes).
  After the inline-table fix: all 144 week 3 rooms match the original's fingerprint; week 4
  and the exit sweep unchanged; no data bank warnings.
  After the checksum fix: week 4 WRAM matches for all samples and save RAM matches once
  $0002-$0005 are left out; 142 of 144 rooms match the fingerprint and screenshots of the
  other two match; the exit sweep is unchanged apart from timing in area $1E and how the
  sweep records the hang at entrance $51 (the screen is the same as in the original).
  With 22 shared banks: all 144 rooms match; the exit sweep matches at all 84 entrances
  that ran; week 4 as before.

## 5e. Space budget for all four weeks (2026-12-12)

Measured with today's builder (`build_merged.py --week N`): week 1 needs 50 windows, week 2
49, week 3 42 (with 22 banks shared). Code windows must sit at `$xx:8000-FFFF` in `$00-$3F`
(the only slow-region addresses with the RAM and I/O mirrors), and there are 64 of them for
weeks 1-3 together, so they need about 21 each.

The slideshows are the bigger problem. Non-empty data in banks `$40-$7F` of each original:
week 1 1,792 KB, week 2 1,600 KB, week 3 1,600 KB, week 4 1,728 KB, about 6.7 MB of an
8 MB image. Identical whole banks remove little (weeks 1/2/3 share 5/33/12 banks with week
4). Position-independent chunks remove much more:

| Chunk | Non-empty slide data | Unique |
|---|---|---|
| 8 KB | 4,512 KB | 2,952 KB |
| 2 KB | 4,034 KB | 2,430 KB |
| 512 B | 3,732 KB | 2,187 KB |

So the four slideshows hold 2.2-3 MB of distinct data. The builder already rewrites the
slides' DMA source addresses, so storing each distinct block once and pointing every week's
slide program at it fits the existing approach. With week 4's main game (2 MB), that leaves
roughly 3 MB for weeks 1-3: enough, if data-only banks move out of the code windows into
lower halves and code sharing brings the windows down to about 21 per week.

## 5f. Slideshow packing (2026-12-12)

`tools/slides.py` (run by `build_merged.py` unless `--no-pack-slides`) stores the slideshows
of the weeks in the image once. A slide is two banks: 56 KB of 8bpp tiles (mode 3, BG1 only;
BG2 is unused but shares the 256-colour palette and VRAM is nearly full, so text overlays
are impractical), the tilemap at `$E100` and palette at `$EA00`, and the program at `$F000`.

- Each distinct tilemap block (`$0C00` bytes, which contains the palette at +`$900`) is stored
  once; both uploads point at it.
- Each slide's tiles are stored whole, or only the tiles that differ from an earlier slide
  (slides that differ in their text need only those tiles). The upload writes every tile once,
  in VRAM order, each run from wherever it is stored, and all-zero runs are DMA fills.
- The two tile uploads in each program become calls to a small loader with a per-slide list,
  split at the original's boundary (tiles below VRAM byte `$A000`, then the rest) so each part
  still starts after a vertical blank. The replacements leave A and X as the originals did:
  the fade-in counts up from A (leaving A at `$10` made it instant).
- Programs stay where the builder placed them; the rest of the slide banks becomes free.

Weeks 3 and 4: 52 slides, 14 stored whole, 30 as patches, 8 identical to another; 44
tilemaps; 1,805 KB of the 3.3 MB slide area free. All four weeks would need about 2.5 MB
(tiles 1,901 KB, tilemaps 207 KB, the 4 KB program areas 420 KB, which could shrink).

**Verification:** replaying every slide's uploads reproduces the original tiles and tilemap
(checked at build time). In the emulator, week 4's intro gives the same pictures at the same
frames as the unpacked build; week 3's intro and both end-of-week shows give the same
pictures in the same order, with a few slides one frame early or late (sub-microsecond
differences that occasionally fall on the other side of a vertical blank; they don't add
up). Week 4 lockstep, the room sweep (144/144) and the exit sweep are unchanged.

## 5g. Graphics sheets shared item by item (2026-12-12)

The 223 graphics sheets are reached only through the table at `$8E:8000` (bank part), `$80DF`
(high) and `$81BE` (low); entries `$73`-`$7E` are uncompressed 3bpp sheets of `$600` bytes, the
rest LZ streams (`tools/gfxsheets.py` parses them; each ends where the next begins). Every
logged read in banks `$91`-`$96` falls inside a sheet, in all four weeks.

Weeks 1/2/3 have 210/212/212 sheets byte-identical to one of week 4's; only 13/11/11 differ
(11/10/10 KB). The builder now points week N's table at week 4's copy of each identical sheet,
stores the others in the space the slideshow packing freed, and fills week N's banks
`$91`-`$96` with STP (6 windows per week). Verification: week 4 unchanged; 143 of 144 rooms
match the fingerprint and room `$26`'s screenshot matches the original; the exit sweep matches
except the known `$58`. Entrance `$4F` hangs in the original too.

Also measured: dropping banks a week leaves empty (`$B4`-`$B7` in week 3) and overlaying small
banks with disjoint contents saves 5-7 windows per week (weeks 1/2/3 would need 44/43/37).

## 5h. Indoor rooms: design for sharing (analysis, 2026-12-12)

The room loader (`$80:EAD8`, same in all weeks) reads three levels, all per week:

1. Two `$200`-byte layers per room at `$2B:8000 + room*$400` and `+$200` (rooms 0-143 fill
   `$AB`-`$AF`): 256 words, 16x16 blocks of 32x32 pixels. Pointers come from the 144-entry
   tables at `$80:E778`/`$80:E928`.
2. The dictionary at `$2A:8000` (`[$7C]`, bank `$AA`): block number * 8 gives four 16x16 tile
   numbers.
3. The 16x16 tile table at `$8C:8000` (`[$B7]`): tile number * 8 gives four 8x8 tile words.

Identical room bytes don't mean identical rooms across weeks (the dictionary differs in nearly
every byte), so rooms are compared after decoding to final tile words:

| | Blocks not in week 4 | 16x16 tiles not in week 4 | Layers equal to one of week 4's |
|---|---|---|---|
| Week 1 | 302 | 90 | 255 of 288 |
| Week 2 | 550 | 139 | 234 of 288 |
| Week 3 | 666 | 149 | 221 of 288 |

Week 4 uses 1,751 blocks and 1,089 tiles; with weeks 1-3 added, 3,076 and 1,400. Both tables are
limited to 4,096 entries (16-bit index * 8 within one bank), so one combined set fits.

**Plan ("option 2" for rooms, as for the overworld):** append the missing blocks and tiles to
week 4's dictionary and tile table (in their free space), re-encode every room layer of weeks
1-3 against the combined tables, and point each week's room tables at week 4's layer where the
decoded layer is identical, else at the week's own re-encoded layer stored in free space. Week
N's loader then uses week 4's `$AA` and `$8C:8000` (its two bank immediates set explicitly).
Each week keeps only 33-67 layers (16-33 KB) instead of banks `$AA`-`$AF` and its own tables.
Comparing final tile words keeps the rooms exact (tile attributes come from the tile numbers).
The Master Quest rooms (almost all of their changes are in these banks) would become one more
set of layers on the same tables.

Checked:

- Week 4's dictionary uses block numbers 0-2,385 (ends at `$AA:CA90`); the rest of `$AA` is
  empty and never read, room for 1,710 more blocks (1,325 needed), so the combined dictionary
  can be week 4's own `$AA`, extended in place.
- Week 4's 16x16 table uses numbers 0-1,310 (ends at `$8C:A8F8`) and code follows right after,
  so week N gets its own copy of the combined table (about 13 KB, in free space) and its loader's
  `[$B7]` setup (`LDA #$8000 : STA $B7 : LDA #$008C : STA $B9` at `$80:EB02`) points there.
- The 16x16 table is read only by the room loader itself (`$80:EB0D`-`$EC9x`). Other uses of
  `[$B7]` load different pointers (room objects and doors from `$9F:8021`/`$81D1`, `$80:D0ED`),
  so renumbering its entries affects nothing else. `[$7C]` (the dictionary) is used only there.

**Implemented (`tools/rooms.py`, run by the builder after the slideshow packing):** week 3
adds 650 blocks to week 4's dictionary (in `$AA`, which the hook allocator now leaves alone)
and gets an 11 KB copy of week 4's 16x16 table with 141 more tiles, in the slide area's free
space. 221 of its 288 layers point at week 4's, and its 67 own layers (33 KB) go to free
space. Week 3's windows `$2A`-`$2F` are filled with STP. Week 3 has no logged reads in
`$AA`-`$AF` outside the dictionary and the layers (week 4 neither). At build time, every
room of both weeks is decoded through the image's own pointers, with the loader's address
arithmetic, and compared with the original (`rooms.check`). For emulator runs, the room sweep
takes `--map`, which records a hash of the decoded room map (`$7E:2000`-`$5FFF`) instead of
the screen.

Week 3 now leaves 12 of its 42 windows unused (`$91`-`$96`, `$AA`-`$AF`). Turning those into
space for other weeks needs the windows to be packed rather than placed by bank number.

## 5i. Fitting weeks 1-3: where the windows go (analysis, 2026-12-13)

After the graphics sheets and rooms, week 3 still uses 30 windows. Of those, 7 hold mostly
data (`$83`, `$84`, `$8F`, `$B3`, `$BC`, `$B8`, `$97`: under 1 KB of logged code each, 2.5-28 KB
of differing data), `$9F` (and `$87`/`$8A` in weeks 1-2) hold code that really differs, and the
rest are close to week 4.

Weeks 1 and 2 are nearly the same program: where both differ heavily from week 4, they
differ little from each other (`$87` overworld code: 23,915 bytes from week 4 in both, 9
between them; `$8A`: 22,067 vs 390; `$80`: 333 vs 17). Banks `$A3`, `$A6`, `$B4`-`$B7` and the
text bank `$BC` are identical in weeks 1-3 and differ from week 4.

Upper bound with the current kinds of sharing, plus sharing among weeks 1-3 (identical banks
stored once, banks within 600 bytes of a placed one hooked): week 3 15 windows, week 1 19,
week 2 13; 47 in all, of 64. Today's hook builder gets week 3 to 30, not 15, so the gap is
the hooks that fail. Reasons for week 3:

- *Data differs* (`$81`, `$86`, `$8A`, `$8D`, `$8E`, `$A3`, `$A5`). The differing data is small:
  `$81:9B94` (1 byte), `$86:AD09` (2), `$8D:F015` (7, looks like fill), `$A3:83A0` (16),
  `$A5:FBA5` (25), `$8E:8000`-`82xx` (the graphics sheet table, which `gfxsheets.py` rewrites
  anyway), and `$8A:91FF`-`93xx` (176 bytes, 26 runs `$20` apart: overworld map data where
  week 4's map has extra features; this is overworld option 2). Only the `$A5` and `$8A` runs
  are logged as read; the others have no direct reader (`abs`/`long` operand) in either
  week, so they are read through pointers or not at all. Each needs a look; the general fix
  is a *data hook*: the readers' hook variants read week N's copy, stored in free space in the
  same bank so the addressing mode stays the same.
- *No safe hook range* (`$9C`, `$A4`, `$A6`): a difference next to a branch target.

**Layout:** the builder puts week N's bank n in window n. With three low weeks each needs its
own windows, so the next builder step is a window allocator: each distinct low-week bank gets
the next free window, references are rewritten through the same `address()`/`bank()` mapping,
banks identical across weeks 1-3 are placed once, and hooks dispatch between week 4 and any
set of low weeks. The slideshow programs (now kept at `$C0+n:7000`) need the same treatment.

## 5j. Several low weeks in one image (2026-12-13)

`build_merged.py --weeks 3,1` places more than one low week. Changes:

- **Windows are allocated.** The first low week keeps bank n in window n (its `$80` in window 0
  holds the vectors). Later weeks put their own banks in free windows, keeping n and n+1 in
  consecutive windows wherever the logs show data read at the end of n and the start of n+1
  (a stream may cross: `$8A-$8B`, `$90-$96`, `$99-$9A`, `$B0-$B1`, `$B2-$B3`). `Week.address`
  and `Week.bank` map through the window table, so every rewritten reference follows.
- **Banks moved out by the graphics-sheet and room steps** (`$91-$96`, `$AA-$AF`) get no window.
- **Banks identical to an earlier low week's** use that week's window, if both weeks' rewritten
  copies are the same bytes (checked after rewriting; `$A6` differs and stays apart).
- **Hooks** take every low week that shares the bank: one stub per difference region with a
  variant for week 4 and for each of those weeks. A failure names the week(s) whose difference
  caused it; only those lose the bank.
- **Slideshow programs** of the k-th low week go to `$C0+n`, `$C0+(n^1)` or `$40+(n^1)`
  (programs are only in odd banks, so they never meet). The packer frees every slide lower half
  except all the program areas.
- **Rooms**: one extended dictionary and one 16x16 table for all low weeks.
- `--boot W` points the vectors at week W's handlers.

`--week 3` alone reproduces the previous image byte for byte. Weeks 3 and 1 together use 63 of
the 64 windows (week 3: 30 own; week 1: 33 own, 6 shared with week 3, `$A8` hooked).
Week 1's dispatcher is at `$05:8136`, its room hook at `$13:D00A`. The slideshows of weeks 1,
3 and 4 pack into 80 slides with 1.2 MB of the slide area free.

Two bugs that identity placement had hidden:

- *Bank tables rewrote bytes that only look like slideshow banks* (`$9F:8383` end markers,
  `$8C:D1CF`, the middle byte of a RAM pointer `$7E:F418`, `$80:95AA`, an unused entry). For
  the first low week slideshow bank n maps to itself, so nothing changed; week 1's slideshow
  goes to `$C0+(n^1)`, which corrupted room `$10`'s data (week 1 hung in 112 unused room slots,
  found by comparing instruction traces of the alone and combined builds). Table entries now
  move only if they are main-game banks (`$80-$BF`).
- *A stream crossing into a bank of another copy.* Week 1's music runs from `$99` (identical
  to week 4's, so shared) into `$9A` (its own: 35 bytes differ), so the upload read week 4's
  `$9A`. This was already so in a week-1-only build. Where a stream crosses (all of the last
  16 bytes of n and the first 16 of n+1 logged as read), both banks now come from the same
  copy; week 1 keeps its own `$99`.

- *An inline table read one entry too far.* The table after `JSL $80:881C` at `$8A:A12B`
  (week 1) has 9 entries; the walker took the first bytes of the jump table that follows
  (`JMP ($A14A,X)`: `5C A1 17`) for a 10th, `$17:A15C`, and moved its "bank" `$17` to week
  1's `$97` window. Opening the dungeon map then took the wrong menu routine, left the stack a
  byte off, and returned into data (the user's black screen). A table now ends where any
  instruction's operand points. Found by comparing stack pointers in instruction traces of
  the week-1-alone and combined builds.

All three hid behind identity placement. To look for more, every byte with an original value
`$01-$3F` that week 1's combined build rewrites was listed and sorted (about 500): save RAM
addresses, `JSL $20xxxx` (low mirror of `$A0`), `$21`/`$30` data banks, the room and graphics
sheet tables, the save RAM pointer table. Nothing else wrong.

The sweep's `--press BUTTON:FRAME` presses a button after each warp; `--press x:150` opens the
map in every entrance. With the user's save, week 1's entrances `$00-$57` give the same result
as the original (4 rooms differ in the screen hash, but so do two runs of the original).

Verification (weeks 3 and 1 in one image): week 4 lockstep and week 3 rooms/exits as before;
week 1 rooms 144/144 (map hash). Week 1's exit sweep is weak with this save: the original
hangs on 32 entrances (in the sound driver's wait), which also slows the merged run.
Entrance `$02` differs in the sprites after the exit, in a week-1-only build as well: open.

**Play-test (2026-12-13):** week 1 played through completely in the weeks 3+1 image
(`651d526`), with no problems found. Questions raised along the way, all original behaviour:
only one of the fire statues in two dungeon 1 rooms shoots (each room's sprite list has one
`$C5`; all 144 rooms load the same sprite types as the original, `sweep.py --sprites`); the
chest table (`$9F:8BBE`, 56 entries, read at `$81:DF90`) is identical and holds no small keys;
brief music "hiccups" match sound effects taking a voice (the fire statue's shot every 128
frames; a `$0C` sent by the broadcast code in a house), with no lag frames.

## 5k. All four weeks in one image (2026-12-13)

`build_merged.py --weeks 3,1,2` builds weeks 1-4 into the 8 MB image: 61 of 64 windows, 1,435
hooks. Before this, weeks 3+1 alone used 63. What changed:

- **Fill noise.** The BS dumps carry sparse bit flips in empty fill (`$88:F860`: `08`/`02` in
  week 1, `10`/`04`/`01` in week 4; `$98:F416` `FD` among `FF`). A difference counts as noise
  when the 8 bytes on each side are unlogged in every week and three quarters of the
  unlogged bytes in the 64 around it are `$00` (or `$FF`) in every copy; the shared copy
  keeps week 4's bytes. This is what blocked most of the "data differs" banks of 5i.
- **Unlogged calls.** A `JSL`/`JML` no playthrough ran, identical in every week except its
  target (code into banks whose layout differs), is a 4-byte hook of its own.
- **Hooks on a low week's copy.** A bank within 600 bytes of an earlier low week's own copy
  uses that copy, hooked (`hook_bank` takes any base week: its copy holds the hook, it is the
  stub's default case, stubs that need the bank come from that week's free space). Week 2
  uses week 1's `$85`, `$87`, `$8D`, `$9C`, `$A4`. `$80` is excluded (each week's broadcast
  call and interrupt code are patched in its own copy).
- **Overlays.** A physical bank (a window, or one of week 4's `$80-$BF`) can hold several
  banks whose used bytes don't meet; each keeps its addresses, only its bank number changes.
  Free = an unlogged run of `$00`/`$FF` reaching the bank's end (at least 512 bytes) or at
  least 4 KB long anywhere, minus 16 bytes at each end. Shorter runs inside a bank stay used:
  DMA reads aren't logged (blank tiles), and other weeks point at week 4's empty room
  layers. Week 4's `$91-$96` and `$AA-$AF` are never shared. Week 3's `$80` stays in window
  0 (the vectors); runs a data stream crosses stay in consecutive banks. Banks with nothing
  used (`$B4-$B7` of weeks 1-3: zeros, never read) all point at one empty week 4 bank
  (`$BF`), kept whole. Some low-week banks now run from week 4's fast region (week 3's `$81`
  at `$A2`, `$82` at `$A7`, ...).
- **Hook stubs use only overlay-free space.** `FreeSpace` used to take any 32+ unlogged
  zero bytes, which include week 4's empty room layers in `$AB-$AF`; once overlays took the
  empty banks, stubs landed there and broke rooms of weeks 4 and 3 (the build-time room
  check caught it). Stubs now come only from space `used_mask` calls free, and allocations
  mark it.
- **Static code discovery** (`extend.py`): a routine counts as returning if one path returns
  with pushes and pulls balanced (a path that pulls the return address aborts the caller:
  `PLA : PLA : RTS` in the sprite routines), and the check follows in-bank `JMP (abs,X)`
  tables. Before this, week 2 hung when loading a save: `$9F:E115` (`JSL $9FC39F`, after
  `JSR $C0E0` and `JSR $E14F`) was never logged, never found, so never rewritten, and week 2
  ran week 4's `$9F` (found by recording the last 400 instructions before the CPU reached
  window 0).
- `OVERFLOW=1` lets the allocator use imaginary windows past `$3F` to measure a layout that
  doesn't fit yet.

Verification (`ast_merged_w312*.sfc`): week 4 lockstep identical. Rooms 144/144 for weeks
3, 1 and 2 (map hash). Exit sweeps: week 2 67 of 68 identical (`$41-$58` hang in the original
with this save too); week 1 as before (`$02` open, the original hangs on 24); week 3 80 of
84. The exit differences at `$04` (weeks 2, 3) and `$0B` (week 3) are timing: the merged
images reach play 80-200 frames later (not from ROM speed: see 5l), the broadcast clock runs
on, and the exit screen's sprites follow it. The original agrees with itself, the previous
build and this one each give other sprites there, and the save data loaded is identical
(except `$7E:F415`, a timer).

Next: week switching at run time (one boot for all weeks), then the remaining hook blockers
(`$81:9B94`, `$A3`, `$A5`, `$A6`, `$BE`, `$8A` overworld data, the `$8E` sheet table) to free
windows for the Master Quest rooms and other additions.

## 5l. Week 2 play test: slowdown, FastROM and the ocarina (2026-12-14)

- **Slowdown in the week 2 boss room** (room `$12`, many sprites, worse with bombs). The
  original lags there too. Measured from the tester's savestate, moved over to the original week 2 (load at the
  main loop, set K and DBR to `$80`), CPU time from the mode dispatcher to the main loop's
  wait at `$808A`: the merged build used 6.5% more master clocks per frame (24.8% lag frames
  over 600 frames, original 18.5%).
  - **ROM speed** (measured with the original's slow setting): the game sets FastROM at
    reset, but it is off during play in all four weeks. See FastROM below.
  - **Hook stubs.** About half was the sine table read 16 times a frame by the boss's
    orbiting fireballs (`$9E:898B`/`$899E`, `LDA $84xxxx,X`). The table sits at a different
    offset of `$84` in each week, so the builder hooked both reads. The tables are identical.
    New builder rule (`same_table` in `hook_bank`): a logged long-addressed read that differs
    only in its operand needs no hook if every week's table holds the same bytes over all an
    8-bit index can reach, or for a 16-bit index 512 bytes and all that any week logged.
    Logged extents alone aren't safe: `$8A:B9BD,X` matches for only `$43` bytes. The rule removes the hooks at about 40 read sites, mostly in
    `$85-$88`, `$9D` and `$9E`.
  - **After the change:** 3.4% more clocks than the original, 21.3% lag frames. The rest is
    about 15 stub calls a frame, about 330 master clocks each: shared code calling week 2's own
    copies of routines. Removing it would take week 2's own copies of the sprite banks
    (windows we don't have).
  - Verification as in 5k: week 4 lockstep identical, rooms 144/144 for weeks 1-3, exits
    differ only where the original hangs, and the `$04` timing difference.
- **FastROM.** The game sets `$420D` (FastROM) at reset (`$80:8073`). Every slideshow
  program clears it with the other CPU registers (the run of `STA $4200-$420D` with A = 0,
  e.g. `$C1:F10D`). The game turns it back on when a slideshow returns through `$9C:D21B`
  (`LDA #$01 : STA $420D` just before re-enabling NMI), but the intro's return at `$A8:8676`
  only re-enables NMI. So every week played at 2.68 MHz after the intro. No record of a reason
  was found (restoration team's notes, Satellaview header docs).
  - The slideshows do need the slow setting. With the clear removed, the original week 4's intro
    ignored Start and played the whole show (2000 frames instead of 429). So the slideshows
    stay as they are; `tools/fastrom.py` points the `$A8:8676` return's `JML` at a stub that
    also sets `$420D`. `build_merged.py` does this by default (`--slow-rom` leaves it out).
    `fastrom.py IN OUT` patches an original the same way for comparison runs.
  - Effect, boss room from the savestate: original week 2 83% of its slow CPU time; merged
    week 2 97% (its own banks sit in `$00-$3F`, which are always slow; only shared week 4
    code speeds up); week 4 about the same as the original. Step 2 (moving the low weeks' hot code
    banks into `$80-$BF` and week 4's data out) would give them the full gain; plan it with
    the window rework.
  - Verification against the originals patched the same way: week 4 lockstep identical
    (modules and timing), rooms 144/144 for weeks 1-3, exits as before (one more timing
    difference in week 3, `$1F`). FastROM is on in play in boot 1 and boot 2 from frame 771.
  - A savestate keeps the register: states made with an earlier build stay slow until a reset.
- **Ocarina or flute.** All four weeks call the item OCARINA: in the item menu (tilemap text at
  `$0A:DEDA` in weeks 1-2, `$0A:DED8` in weeks 3-4) and in three dialogue lines (the bird). One line in every
  week's text says "flute": "It seems that playing the flute puts them in a trance. Let's
  play softly for them." (week 1-3 file `0x1E5B23`). Who says it is not yet known; it may be
  a line left over from the original game, unused in AST. Decided with the user (2026-12-22):
  left as it is, in English and the translations.

## 5m. Play test findings checked against the originals (2026-12-14)

The user's savestates from the merged build were replayed in the original ROMs (with the
FastROM patch) with the same inputs, logging sprites each 10 frames. Transplanting a merged
week 1 state: if it was saved in the frame interrupt (pc `$00:FFA1`), the return address on the
stack (sp+4) and DBR hold the merged bank `$12`; both become `$80`. Both findings match the
original exactly, so they are the games' own behavior:

- **Week 1, fairy vanishes on the stairs (room `$53`).** The fairy (sprite `$E3`, from the
  timed "fairies have appeared" event) stays in the room; when Link goes down the stairs to the
  lower layer it's moved to floor 1 and is then hidden behind the upper level.
- **Week 1, fire-shooting trap sound (room `$23`).** A fire statue (sprite `$C5`) sits in the
  same room above the top wall, at `$07C0,$04C0`. Once the camera is close enough it is active
  and fires (sprite `$55`) every ~130 frames, off screen. Same frames in the original.
- **Week 2: the witch's text before the results screen seems to start with a space or
  indent.** Not seen in screenshots; the message was replaced (section 5o).
- Week 2's busy rooms and the boss felt better with the FastROM build; week 2's ending
  slideshow, rooms and minigame looked right; no issues found in week 3.

## 5n. Week switching at run time (2026-12-15)

One image now plays every week in turn (`tools/weekswitch.py`, applied by `build_merged.py`;
`--boot N` still forces week N at every reset, for testing).

- **Reset** (`$00:FFA5`) runs a selector before any week's code. No file in save RAM
  (`$0412/$0413` not `$55 $55`, or `$0414` not 1-4): week 1. Otherwise the save's week
  (`$0414`), or the next one when the finish marker says that week is done. It writes
  `$7FFFF9` and jumps to that week's own reset code.
- **NMI and IRQ** (`$00:FFA1`, `$00:FFA9`) go to the running week's handler by `$7FFFF9`.
- **End of weeks 1-3.** The week ends at minute `$38` of the clock (`$7FFFFF`, one minute
  per 3600 frames, `$80:F930`); the game saves the file then, before the ending. After the
  results (which wait for a button from the pad's high byte: B, Y, Select, Start or the
  D-pad) the still picture loops at `$B3:F1BB` with NMI off and the music playing. At
  `$B3:F1B7` the game now jumps to new code that writes the finish marker, waits for all
  buttons up and then any press, fades the picture (4 frames a step) and the music (`$F1` to
  `$2140`, the game's own fade command), sends `$FF` so the sound driver returns to the IPL
  loader (a soft reset leaves it running; the reset code's upload waits for `$BBAA`) and
  jumps to the selector.
- **Finish marker:** `'W' 'K' week ~week` at save RAM `$1FF0`. `$0000-$04FF` is the file,
  `$0500-$09FF` its backup, `$0A00-$0EFF` a scratch copy (used when swapping the two;
  empty in every save, so it first looked free); `$0F00-$1FFF` is never used by any week and
  holds whatever the RAM powered up with.
- **The next week's file screen** treats the file as a save from another week, as it did when
  a save was copied between the original ROMs: `$9F:800C` (0, 2, 4, 6 by week) differs from
  the file's `$040E`, so it backs the file up to `$0500`, clears it and restores it with
  progress kept (`$8C:E13F` in week 3).

Verification: from the user's savestates, the clock set to minute `$37`, each end of week ran
into the next week, and the file loaded there was compared with the original next week booted
with the same save RAM (the switch's): week 1 to 2 and 2 to 3 match except the save checksum
(`$0002-$0005`), the timer `$0415` and two bytes the file screen fills from a table read with
an out-of-range index (the file's `$0416`, e.g. `$CCEA`): the original reads open bus or
unrelated ROM there, the merged image other bytes (`$041A/B` in week 2, `$041C/D` in week 3).
Week 3 to 4: identical except the checksum. Power-on picks week 1 with no file, the save's
week without a marker or with a stale one, and the next week with one (week 4 stays 4).
Regression (sweep saves: the user's original week 1 and 2 saves, `user3.srm` for week 3):
rooms 144/144 identical in weeks 1, 2 and 3; exits differ only at the known timing cases
(`$04`, `$1F`) and at entrances where the original hangs as well. Week 4 lockstep: modules
identical; 10 of 1700 samples differ, at frame 48 and 672-800 (the intro and title, as
before). Frame 48: the sound upload's port writes are the same values in the same order
(about 65,000 by then) but the merged image is 2 writes ahead when the sample is taken. WRAM
is identical there except `$7FFFF9`: the original sets the week at `$80:8041` only when
`$7FFFEC` is nonzero, which a test that clears RAM never has (real power-on RAM is random),
while the selector always sets it.

**Test build for play testing week changes:** `build_merged.py --weeks 3,1,2 --quick-end`
writes `ast_merged_w312_quick.sfc`, where every week ends about a minute into play. The
clock's tick (`$80:F8E5`: `LDA $7FFFFA : DEC`, the minute going up when the count reaches 0;
one copy per week, one of them calling a relocated `$80:F930`) calls a stub that first raises
the minute to `$37`. The tick runs only while the clock runs, so the intro, slides and file
screens are unchanged. From power-on with the user's saves (copies) and Start pressed on the
title, file and ending screens: weeks 1 to 2 to 3, 2 to 3 to 4, and 3 to 4 to week 4's
time-out ending each ran through. Timed events set for earlier minutes are skipped in this
build.

## 5o. Week change follow-ups from play testing (2026-12-15)

The user found the automatic week change working well and asked for five changes.

- **The witch's line** (weeks 1-3, before the results) now reads "There's still a long way to
  go. / Come back soon! Heeheehee." It was "...Don't forget to migrate your sram file.
  Heeheehee." and, after a button, a second page with a translators' note giving the original
  line ("Don't forget to tune in to our next broadcast"). It is message 235 of 364 in the
  dialogue text (`$BC:CC61`, one copy shared by weeks 1-3). The text is indexed at boot by
  `$9C:C097`, which stops when a message ends exactly at `$BC:FE5F`, so the later messages move
  up and one message of spaces fills the end (`tools/text.py`; its index entry at `$7F:749A`
  is touched by nothing else). The font: `$42` is a comma, `$3E` an exclamation mark.
  The week 2 "leading space" the user saw was not visible in screenshots of the old or new
  text.
- **The finish marker is written at the week-end save** (`$80:F930`: minute `$38` stores
  minute 6 for the next week), on the first frame of the ending, in every week. A reset during
  the ending, the results or the end picture now leads to the next week (tested: week 2, reset
  300 frames into the ending, came back in week 3).
- **Empty hearts after a reset.** The autosave (`$80:F760`) copies health and other values to
  save RAM at the start of each minute from minute 7. The reset code starts a minute
  (`$7FFFFA` = `$0E10`); the minute itself is set to 6 there only when `$7FFFEC` is nonzero.
  When the minute was 7 or more at a reset, the autosave ran on the title screen after the
  game had cleared its RAM and stored 0 health over the file. The quick-end build always did
  it (its stub raised the minute during the reset code), which is what the user saw; normal
  play could hit it too. Now the autosave's read of the minute (`$80:F771`) gives 0 while no
  file is loaded (max health `$7EF36E` = 0), and the selector clears the minute at reset.
  Tested: health kept across resets in week 2 (quick build) and week 3.
- **File menus move with Up or Down** instead of Select (`$A4:8577` new file: BOY / GIRL,
  shown only when save RAM holds no file at all; `$A4:89AC` saved file: START / ERASE). With
  two entries either key toggles. Select is free for the week select.
- **A new game starts in week 1.** ERASE (`$A4:8A40`) clears save RAM `$0002-$1001` and returns
  to the file screen. It now also clears the finish marker, and outside week 1 it fades out
  and restarts (the end picture's restart code, `restart` in `tools/weekswitch.py`); with no
  file the selector picks week 1. A loaded file already runs its own week. Tested: ERASE in
  week 3 restarted into week 1, where START began a new game saved as week 1. After ERASE the
  file screen offers START on the empty file and starts the game directly (no BOY / GIRL
  menu), as in the originals.

## 5p. Day select (2026-12-15)

The user's choices: hold Select while pressing START on the file menu; a list in the menu box;
any week for any file (an empty file starts a new game in that week); when a replayed earlier
week ends, the file returns to the furthest week it had reached. Automatic progression stays
the intended way to play.

**Words.** The game never says "week". The dialogue and the broadcast subtitles treat each
broadcast as one day ("will you continue collecting the remaining tablets today?", "another day
of bad weather", "only one a day", "there's no time left for today"); the witch's announcement
of the next broadcast says "Chapter 2 / April 6 (Monday) 7 PM"; the results screen says
"RESULTS 2" and the HUD clock "02:55", numbers only. So the list says **DAY 1-4** (`LABEL` in `tools/weekswitch.py`; WEEK would also fit,
CHAPTER would not: there is no H). Font tiles: digits `$01-$0A`; A B C E G I K L M N O P R S T
U W Y at `$18-$29`; V D F X at `$33-$36`; `:` `$2A`; the cursor `$14-$17`. The subtitles are
tile words in bank `$B8` (letter, attribute `$24`).

**How it works** (`tools/weekswitch.py`):

- **Save RAM records** (in `$0F00-$1FFF`, unused by the game): `$1FF4` week request
  `'R' 'Q' week ~week`, used once by the selector; `$1FF8` furthest week `'F' 'W' week ~week`;
  `$1C00-$1E05` the list's scratch (saved menu rows, cursor, pad). ERASE clears the marker, the
  request and the furthest week.
- **Selector:** a valid request wins (and is cleared). Otherwise: no file, week 1; the save's
  week; if the marker says that week is finished, the next week, or the furthest week if that
  is later. Then the furthest week is raised to the week chosen.
- **Menus:** the saved-file menu's START (`$A4:8A43`, 7 NOPs after its sound) and the new-file
  menu's START (`$A4:8610`, 8 NOPs) jump to a stub per menu copy: with Select held (`$23`
  bit 5, the held pad) and, on the saved-file menu, the cursor on START, it calls the list.
- **The list** saves menu rows 15-22 of the tilemap at `$7F:0000`, draws DAY 1-4 on rows 15,
  17, 19, 21 with the cursor on the running week, and runs its own frame loop as the menu's
  `$A4:8800`/`$F000` do (upload the tilemap by DMA in vblank, read the pad). Up/Down move
  (with the menu's cursor sound), START or A confirm: the request is stored and the game
  restarts (the end picture's fade and reset). B restores the rows and returns to the menu.

**Drawback (documented for the player in README.md):** going back to the furthest week goes
through the game's own "save from another week" path, so that week starts again from its
beginning: its clock and per-week state reset; items, hearts and rupees are kept. Time already
spent in it is lost. Picking the week the file is on reloads it where it was.

Tested (Mesen, copies of the user's saves): the week 3 file opened the list (screenshot), Up
moved the cursor, B restored START/ERASE, DAY 1 restarted into week 1, which loaded the file
with its progress (12 hearts, rupees) and saved it as week 1. In the quick-end build, that
replay of week 1 ended and the game went back to week 3, which loaded the file (progress kept).
An empty save on the BOY/GIRL menu: DAY 3 started a new game in week 3. The `--boot N` test
builds ignore requests (they always start week N).

## 5q. Straight into play (2026-12-15)

The user wants the weeks to feel like one game: picking a day, or starting a new game after
ERASE, should go straight into play, with no second title screen and menu. Also: the day
select only with a save; ERASE erases at once (no restart); the START sound on every opening
of the list.

- **Restart into play.** Choosing another week than the running one (day select, or a new
  game outside week 1) stores a request and restarts as before; the selector, using the
  request, writes `'A' 'S' week ~week` at save RAM `$1E08` (cleared on every other boot).
  With it, the intro slideshow is skipped: `$82:816A` (`JML $A8:8000`, after `JSL $8EA7B0`;
  one copy per week, the JSL relocated in the low weeks) goes where the intro ends (`LDA #$81 :
  STA $4200 : JML` to the message index, as `$A8:8676` does). The title module then runs its
  remaining steps and the file screen (which checks the save and, for a save from another
  week, restores it with progress kept); its jump to the menu (`$A4:8000`, per copy) runs the
  menu's START action (`$A4:8B00`) at once, with the file's boy/girl byte (`$001C`, kept at
  `$1E0D` across the restart) and `$04FA` = 1. About 7 seconds of black screen (the reset,
  the sound driver and graphics loads, the file load), then the game's own circle wipe.
- **The running week** (day select on the current day, or a new game on week 1) starts at
  once through the game's own START.
- **A save** is the file's identifiers (`$0412/$0413` = `$55`, written when a game starts), or
  a file just made on the BOY / GIRL menu (`$1E0C` = 1, set by that menu's START, cleared at
  reset and by ERASE). The day select opens only then.
- **ERASE** erases and returns to the menu as in the originals (plus clearing the marker,
  request, furthest week and these flags). The menu shows BOY / GIRL again; START there makes
  the file and shows START / ERASE; START then begins the new game (on week 1, through the
  restart if needed).
- **START sound.** The menu's START writes `$2C` to sound port 2, and the driver reacts only
  to a change: after B the port kept `$2C`, so the second START was silent. B now writes `$00`.
- `--boot N` builds never restart (they start the running week as the originals do).

Tested (Mesen): the user's original week 3 save: list, B, list again (`$2C` both times), DAY 2:
black, then week 2 in play with the file's progress (12 hearts), saved as week 2. A blank save:
GIRL, START, Select+START, DAY 2: a new game in week 2 as the girl. The week 3 save: ERASE,
BOY/GIRL START, START: a new game in week 1 in play. A normal START in the merged week 3 and
the original week 3 shows the same frames.

## 5r. Save fixes from play testing (2026-12-16)

The user replayed day 1 from a day 4 file with the day select, reset during the replay, and
found the day select gone and the file back to a new day 1. Their savestates showed three
faults, two of them older than the day select:

- **A stale finish marker.** The marker (`'W' 'K' week`) said day 1 was finished, left from an
  earlier ending of day 1. During the replay the save's week was 1, so the reset took the
  end-of-week path: on to the furthest week (4), whose file screen carried the file over.
  Fix: game start (`LDA $7FFFF9 : STA $A06414 : STA $7EF414`, after `$8C:E85F`, one copy per
  week) now clears the marker through a JSL; from then on the file belongs to that week's play.
- **The menu looked at the wrong copy** (from 5q). A week's file screen, given a file from
  another week, copies the main copy (`$0000-$04FF`) to the backup (`$0500-$09FF`), clears the
  main copy and loads the file from the backup into RAM (`$7EF000`); the main copy is written
  again when play starts (`$04:E135` in week 3; each week has its own version). The menu's save
  check read save RAM `$0412`, empty at that point, so the normal progression (START on the
  next day's menu) became a new game on week 1. It reads the loaded file (`$7EF412`) now, and
  the day select takes the boy/girl byte from it (`$7EF01C`), or from save RAM for a file just
  made on BOY / GIRL.
- **A reset on the next day's menu lost the file** (since 5n). The main copy was empty, so the
  selector found no file and booted the default week; that week's file screen then copied the
  empty main copy over the backup. The selector now falls back to the backup: when the main
  copy has no file and the backup has one, it copies the backup to the main copy (the state the
  file screen saw on the first boot) and uses its week.

Tested (Mesen): a day 4 file with a stale day 1 marker: DAY 1, play, reset: day 1 again,
continuing with the file's items (the previous build: day 4, file cleared, new day 1). A day 2
file just finished: day 3's START plays day 3; reset during play: day 3 with the items; reset
on day 3's menu: day 3 with the file (both previous builds: day 1 and the file lost). The 5q
scenarios (B and the START sound, DAY 2 from week 3, GIRL + DAY 2 on a blank save, ERASE and
new game) give the same results as before.

Entering places a day doesn't use (possible with later days' items in an earlier day) is not
guarded: leftover A Link to the Past code and entities are reachable there.

## 5s. Hook blockers (2026-12-16)

From 61 to **48 of 64 windows** (940 hooks, down from 1,388: with more banks shared, fewer
bank references differ after rewriting). Now shared by weeks 1-3: `$81`, `$85`, `$86`, `$A3`
(identical), `$A4`, `$A6`. A blocked bank only costs a window if it doesn't fit as an overlay:
`$A5` (the title tiles, 8 KB used) and `$BE` already sit in week 4's free space, so sharing
them gains nothing. What it took:

- **Seeded code** (`SEEDS`): `$81:9B7D`, a routine no playthrough ran and the static walk
  doesn't reach (entered through a pointer), checked by hand in all weeks. Its `LDA #ptr`
  (into `$84`, laid out differently per week) was taken for data.
- **Hook ranges**: prefer a range without an in-bank `JSR`/`JMP` (`$81:9B91` `STA : LDA #ptr`
  rather than `LDA #ptr : JSR`; `$81` has no free space for a same-bank stub); merge
  overlapping neighbours (the rewritten `LDA #$84` bank just before).
- **Moved messages** (`MESSAGES`): the item text "POWER GLOVE." (weeks 1-3) vs "TITAN'S MITT."
  (week 4) at `$A3:83A0`, read only through the pointer table at `$8D:E02E`. The low weeks'
  message goes to free space at `$A3:8DA0` (written in every week, so `$A3` stays identical),
  their table entry points there, and `$83A0` gets week 4's text.
- **Moved DMA blocks** (`BLOCKS`): the file menu tiles (`$A6:9000`, 4 KB, DMA at `$A6:8328`;
  the box frame differs in weeks 1-3) move to free space in each low week's own `$A5`
  (`$D000`), and their DMA setup points there. VRAM on the file menu matches the originals.
- **Exit ranges** (`exit_region`): where the weeks part ways with no common instruction
  boundary after (`$A6:8F2F`: week 4 `SEP`/`LDA`/..., weeks 1-3 `JML $B3F000`; `$A4:8CBB`: 28
  bytes inserted in week 4, the routine's rest shifted), hook the identical instructions just
  before; the base week returns to the split point, the others run their own code from there
  to every exit of that piece (following its branches; nothing outside may branch, jump or
  call into it). Tried first at the start of a run of differences when the normal ranges fail
  (shifted code can line up boundaries by chance). Stubs: branches between moved
  instructions become `BRL` (stay in the stub); the compare chain uses `CMP : BNE : BRL` when
  the tails are out of `BEQ` reach; sizes come from a trial relocation.
- **`RTS` and `PHK` need a same-bank stub**, like in-bank `JSR`/`JMP` (they use K). Found when
  day 3's START crashed: week 3's tail of `$A4:8CBB` ended in `RTS` and its stub was in `$A3`.
  `MVN`/`MVP` may move (banks in the operands, addresses in X/Y).
- **Base code in another week's fill**: week 4's added routine at `$A4:F100` sits in empty,
  never-run space in weeks 1-2; those weeks take the base's bytes there (needs 32 bytes of
  unlogged `$00`/`$FF` on each side).
- **Fill stretches as noise**: an unlogged stretch of at least 512 bytes that is 85% `$00`/`$FF`
  in every copy (`$86:F254-FFFF`), or a bank's tail after an unconditional exit, 70% fill
  (`$85:FFC2`); the noise window stays inside the bank (`$81:FFF4`). Unlogged `JSL`/`JML`s
  there are still hooked.

Tested (Mesen): VRAM on the file menu of weeks 1-3 identical to the originals; glove text as
each week sees it (decoded from the image); the 5q scenarios; day 1 to 2 and day 2 to 3 with
START and resets (5r); the save after day 3's carry-over is the same as the previous build's
(the original differs from both only in timer bytes `$0415`, `$041C-$041D` and `$0002-$0005`).
Regression: rooms 144/144 identical in weeks 1, 2 and 3; exits differ only at the known
timing cases (`$04`, `$0B`, `$1F`) and at entrances that hang in the original as well; week 4
lockstep as before.

**Regression tooling.** The first run of this regression failed everywhere: the sweep patches
each week's mode dispatcher (`$80:8136`) and room hook (`$82:D00A`) at their window
addresses, which moved when the windows were reassigned (week 3's room hook went from
`$A7` to `$A2`). Now:

- `build_merged.py` writes `<image>.sweep` next to each image: per week, the dispatcher and
  room hook in that image.
- `tools/mesen/verify.sh [BUILD]` runs the whole regression from those files (inputs:
  `ORIGS`, `SAVES`, `WORK` in the environment); `verifyweek.sh` runs one week.
- `preflight.py` checks that both addresses hold the original's code before any emulator
  starts (stale addresses fail in under a second).
- `earlycheck.py` compares each finished pair of chunks (original vs merged) while the sweep
  runs and stops the week at the first broken pair. Rooms are queued first, so a broken
  image stops in about 4 minutes instead of an hour (tested with a mismatched week:
  `room chunk 0: 30 of 72 rooms differ`). An exit chunk without merged results doesn't count:
  entrances that hang take longer in the merged image and can use up a chunk's time (week 3's
  `$4D`/`$4F`; `$49-$4C`, `$4E` and `$50` match when run on their own).

Still blocked, week 3 only: `$8A` (overworld option 2 data at `$8A:91FF`), `$8D` (the item
text table entry, and `$8D:F015`), `$8E` (the graphics sheet table), `$9C` (data at
`$9C:D201`).

## 5t. Day change fixes from play testing (2026-12-16)

The user found two ways to lose a day or a file:

1. **A reset during day 1 moved on to day 2.** `$80:F930` runs at every minute: it stores the
   minute, and from minute `$38` stores 6 for the next week (`LDA #6 : STA $7024FF`, then
   `STA $7EF4FF`). In week 1 its `BCC` for minutes below `$38` lands on that last
   `STA $7EF4FF`, which was the one hooked to write the finish marker, so the marker said
   "day 1 finished" from minute 7 on (weeks 2 and 3 branch past it, week 4 past everything).
   Earlier reset tests all reset before minute 7. The hook now replaces the save RAM store
   right after `LDA #6`, which only the minute-`$38` path runs.
2. **A day select from the menu right after a day change lost the file.** That menu's file
   screen has moved the file to the backup and cleared the main copy (5r). The selector
   restored it only on a plain reset; a request (day select) went straight to the requested
   week, whose file screen copied the empty main copy over the backup. The restore now runs
   first, for every boot. In the user's case (day 4 for the gloves, then day 1, reset), bug 1
   sent the reset to day 4, and choosing day 2 on its menu hit bug 2.

Tested (Mesen, a step script driving the menus, day select, play and resets, from a copy of
`user3.srm`): day 1 replayed past minute 7 and reset comes back to day 1, with no marker
written; day 4, then day 1 (past minute 7), reset, then day 2: items as in the starting save;
quick-end build: day 3 ends, day select to day 2 on day 4's menu (main copy cleared at that
point) keeps the items; day 1 still ends into day 2, with the marker written at minute `$38`;
a reset on the menu after a day change comes back to that day with the items; a blank save
starts a new game on day 1. The sweeps don't reach this code; their images (`--boot`) use a
fixed selector.

## 5u. Intro sound effects in weeks 2-4 (2026-12-17)

The user noticed that week 1's intro plays sound effects on the two slides after the beam of
light that weeks 2-4 don't (the originals too). Logging every sound port write through the
intro of the four original ROMs: the same requests in all weeks up to the beam (slide bank
`$D3`, effect `$33`); then week 1 sends `$35` and `$39` (port 2, slide bank `$D5`) and `$27`
(port 3) and `$2E` (port 2, bank `$D7`, on the loop's 9th pass: `CPX #$0027`), weeks 2-4
nothing. Their `$D5` and `$D7` are identical to each other and differ from week 1's only in
the slide program at `$F126-$F28A`: exactly those writes removed and the code reassembled.
So the removal was deliberate (a bug would leave them unreached), reason unknown.

With week 1's two programs put into a copy of week 2, each of the four effects keys the same
notes as in week 1 (sample data checksum, pitch, ADSR, gain, volume) with one frame of jitter,
so they sound the same with the later weeks' sound data. The builder (`intro_sounds`) now gives
weeks 2-4 week 1's `$F000-$FFFF` of both banks, with week 1's code flags there (asserting the
rest of each bank is identical). Tested: the intro of each merged week sends all four, spaced
as in week 1, and runs on to the opening scene.

## 5v. Data tables moved out of shared banks (2026-12-17)

From **48 to 43 of 64 windows** (1,014 hooks). Banks that differ from the copy they would
share only in a data table, plus code that hooks can handle, were still kept apart: the
hook planner refuses any difference in data. `move_tables` (table `TABLE_MOVES` in
`build_merged.py`) now runs after the weeks are loaded and before sharing is worked out:
1. The week's table goes to a new place.
2. The old place gets the reference week's bytes.
3. The table's readers point at the new place.

The reference week is week 4, or an earlier-placed low week. A changed reader operand is just
another code difference, so the hooks take care of it. When the new place is in the shared
bank, the table is written into every week whose bytes there are unlogged fill, so the bank
stays identical.

| Table | Readers | Week (reference) | New place |
|---|---|---|---|
| World map tilemap, `$8A:9026` (`$9028` in weeks 1-2), 4 KB | DMA set up in the week's own `$80` (`$80:907F` bank, `$80:90AC` address) | 3 (4), 2 (1) | `$A5:C000`, in the week's own `$A5` |
| Graphics sheet table, `$8E:8000`, 669 bytes | 21 abs,Y loads in `$8E` (DB = `$8E`), found automatically; no long reads anywhere | 3 (4), 2 (1) | `$8E:F420` / `$F720`, in the unlogged tail (`$F3F9`-`$FFFF`: `$FF` fill with bit flips in every week) |
| Item text pointers, `$8D:E02E`, 33 entries | `$8A:C4A3` `LDA $8DE02E,X` | 3 (4) | `$8D:E090` |

`gfxsheets.py` rewrites a week's sheet table wherever it now lies (`W.tables`, and
`Week.image_offset` for a table in a bank the week shares).

Now shared:

| Bank | Week 3 on week 4's copy | Week 2 on week 1's copy |
|---|---|---|
| `$8A` | 24 hooks | 23 hooks |
| `$8D` | 12 hooks | already shared |
| `$8E` | 27 hooks | 25 hooks |

`$9C` (week 3) stays apart. Its difference isn't just a table: week 4 rewrote the routine after
the RAM copy at `$9C:D1C1`, so week 3's code from `$D210` on is shifted. It is entered from the
slideshow banks (`JML $9CD21B`) and by a `JSR`, which is too much for one window.

Checks on the built image:
- Each week's world map DMA points at a 4 KB copy that is the original tilemap byte for byte.
- Week 3's item text pointers at `$8D:E090` are its table, with the moved glove message; week
  4's table is unchanged.
- Each week's sheet table gives the same sheet addresses as before the move.

Regression (`tools/mesen/verify.sh`): rooms 144/144 in weeks 1-3. Exits differ only in:
- `004`, `00B`, `01F`: a value that flips between two states from run to run (week 2's run
  shows the same pairs swapped);
- week 3's `04D` and `04F`, which hang in the original too.

Week 4 lockstep is unchanged. Week 3's run printed one "wrong data bank at the dispatcher"
warning at `$54`. It came from the original ROM's exit chunk (it hangs there); the merged chunk
timed out at `$51`, which hangs in the original too.

World map, original vs merged, for weeks 1-3: load the save, walk out of the house, and press
X. In each week the mode 7 tilemap and character data in VRAM match the original's.

## 5w. FastROM step 2, part 1: hot banks into fast space (2026-12-18)

CPU banks `$80`-`$FF` run at FastROM speed. In this layout that means week 4's banks and the
slideshow area; the windows (`$00`-`$3F`) are always slow. A profile of each merged low week
counts instructions per CPU bank while walking the overworld (about 2,400 frames from the
sweep saves). It leaves out the frame wait loop (`$80:8088`-`$808B`, 55-59% of all
instructions).

Before, most of weeks 1-2's code ran from slow banks. The biggest:

| Week | Slow share | Biggest slow banks |
|---|---|---|
| 1 | 84% | `$80` 27%, `$87` 19%, `$8A` 10%, `$8D` 8% |
| 2 | 83% | `$80` 24%, `$87` 19% (week 1's copy), `$8A` 10%, `$8D` 9% |
| 3 | 30% | `$80` 23%, `$9B` 4% |

Changes:
- **Week 4's graphics sheets move to the slideshow area.** `gfxsheets.move_week4` moves every
  compressed sheet with a byte in `$91`-`$96` (208 sheets, 178 KB) and rewrites week 4's
  sheet table. Nothing else reads those banks. The uncompressed sheets at `$90:F000`-`$91:B7FF`
  stay where they are. This frees `$92`-`$96` and `$91:B800`-`$FFFF` (table `SHEETS_FREED`)
  for other weeks' banks. It applies only with slide packing, the default.
- **The allocator places hot banks first.** `allocate` now plans every week's banks, then
  places them in one order: the banks in `FAST_FIRST` (hottest first, from the profile),
  then the rest as before (each week in placement order, largest first). Aliases and
  low-week hooks are pointed at their source copies after placement.

After the change:

| Week | Slow share | Now fast | Still slow |
|---|---|---|---|
| 1 | 34% | `$82`, `$87`, `$8A`, `$8D`, `$8E`, `$9B` | `$80` 27%, `$89` 3%, `$8C` 2%, `$8F` 1% |
| 2 | 28% | `$82`, `$89`, `$9B`, plus week 1's copies | `$80` 24%, `$8C` 2%, `$8F` 1% |
| 3 | 29% | `$82`, `$9B` | `$80` 23%, `$89` 2% |

The image now uses **38 of 64 windows** (from 43). The low weeks' banks that moved out of
windows count for more than the space the sheets took.

Checks:
- Every sheet in every week, read through its table in the new image, is the same stream
  of bytes as in the previous image.
- Regression (`tools/mesen/verify.sh`): rooms 144/144 in weeks 1-3; week 4 lockstep unchanged.
  Exits differ only where they did before: `00B` (the value that flips between runs), and
  entrances that hang in the original (week 3 `04D` and `04F`, week 1 `038`). The week 3
  "wrong data bank" warning (`$51`) comes again from the original ROM's chunk, which hangs
  there.

## 5x. Dungeon map crash (2026-12-18)

The user found that opening the map in a dungeon jumped into an intro slide, in weeks 1 and 2.
Every week was affected, week 4 included. The dungeon map's submodules are reached by
`JSL $80881C` at `$8A:A129` (weeks 3-4) and `$8A:A12B` (weeks 1-2). That helper reads a table
of long addresses right after the caller's `JSL`. Since 5v, `$8A` is shared (week 3 on week 4's
copy, week 2 on week 1's), and that `JSL` had become a hook: each week called its own `$80`.
Called from a hook stub, the helper read the stub's bytes as the table, jumped to `$A1:2F5C`
and ran on into the slideshow banks. No test opened the dungeon map.

The helper is the same code in every week, so any week can call week 4's copy ("neutral",
as `$80:8801` already was). It wasn't counted as neutral because of `AND #$00FF : STA $03`:
the check took an immediate `$80`-`$FF` followed by a store for a bank number being loaded.
An `AND` mask doesn't load one, so the check now skips `AND`. That makes about 20 more
routines per week neutral; the image has 1,012 hooks.

The build now fails if any call to the jump-table helpers (`E.JUMP_TABLES`, 173 per week)
is not a `JSL` where each week runs it.

Checks:
- Replaying the user's savestate, the Level 1 map opens.
- An entrance sweep that presses X 150 frames after each warp, in originals and merged
  weeks 1-4: the map opens at the same 14 entrances (`$02`-`$1D`) in every week. Screen
  hashes aren't comparable (blink timing), so the sweep compares room and mode.
- Regression (`tools/mesen/verify.sh`): rooms 144/144 in weeks 1-3; week 4 lockstep unchanged.
  Exits as in 5w: `00B` (flips between runs), and hung entrances (week 3 `04D`/`04F`, week 1
  `038`).

## 5y. FastROM step 2, part 2: the `$80` copies into fast space (2026-12-19)

Each low week's `$80` (main loop, interrupt handlers, 23-27% of its instructions) ran from a
window. The first low week's sat in window 0 because that window holds the vectors.

- **Window 0 keeps only `$FFA0`-`$FFFF`.** That is the `RTI` at `$FFA0`, the three `JML` stubs
  the vectors point at (`tools/weekswitch.py` aims them at the selector and the NMI/IRQ
  dispatchers), the header and the vectors. These bytes are the same in all four weeks apart
  from the unused BRK vector. `build` copies them from week 4's `$80` (`VECTORS`). Below
  `$FFA0` window 0 is an ordinary slot.
- **The three `$80` copies head `FAST_FIRST`.** They land in the banks the graphics sheets
  freed: week 3's in `$92`, week 1's in `$93`, week 2's in `$94`. They must go to week 4's
  banks (`$80`-`$BF`), which mirror the I/O registers and low RAM, and never to the slideshow
  area. The allocator only offers those banks and the windows, so this holds.

Profile (overworld walking, as in 5w):

| Week | Slow share before | After | Still slow |
|---|---|---|---|
| 1 | 34% | 11% | `$9B` 4%, `$89` 3%, `$8C` 2%, `$8F` 1% |
| 2 | 28% | 8% | `$9B` 4%, `$8C` 2%, `$8F` 1% |
| 3 | 29% | 10% | `$9B` 4%, `$89` 2%, `$8C` 2%, `$8F` 1% |

Windows: still 38 of 64 (window 0 now holds week 3's `$B8`); 1,012 hooks.

Savestates from earlier builds don't carry over: the CPU in them may be running in the old
`$80` window.

Checks:
- Every jump-table call is still a `JSL` (173 per week).
- Regression (`tools/mesen/verify.sh`): rooms 144/144 in weeks 1-3; week 4 lockstep unchanged.
  Exits differ only in the value that flips between runs (`01F`, `004`, `003`). Four exit
  chunks that contain entrances hanging in the original (week 1 `038`, week 3 `04D`/`04F`)
  timed out. Rerun in smaller pieces, every other entrance in them matches the original.
- The X-press sweep (5x) on entrances `$00`-`$1F`: the same results as the originals in weeks
  1-3; the dungeon map opens at the same 14 entrances.

## 5z. A stray finish marker moved a week 1 file to week 2 (2026-12-19)

The user played week 1's first dungeon on the 5y build, got the tablet and reset: week 2
loaded. Save RAM held a valid finish marker (`W K 01 FE`) while the file's minute was `$10`.
Mesen's exit savestate from the same run (in the dungeon, minute `$0F`) already had the
marker, with the furthest week still 1. So it was written during that play, after a reset
into week 1 with no marker. It wasn't left over from the dungeon map crash, which would have
raised the furthest week to 2.

Only two pieces of code write the marker: the week-end stub (from the minute routine, at
minute `$38`) and the end-screen stub. The hook site is right in all three new `$80` copies,
and the minute routine has no other entry. Both stubs follow zero fill. A stray jump into
zeros runs `BRK`s; the BRK vector is the `RTI` at `$00:FFA0`, which resumes two bytes on. So
the CPU slides into the next code, which here is the week-end stub. That stub stores 6 as the
file's minute, writes the marker and returns, so play goes on. This fits what was found, but
the stray jump itself wasn't found:
- Week 1 room and exit sweeps with a `BRK` watcher: `BRK`s only in chunks with entrances that
  hang in the original too; no marker.
- The user's savestates (outdoors at minute 7, the dungeon at minute `$0F`) run with the clock
  to minute `$37`, pressing A now and then: no `BRK`, no marker.
- The previous build's savestate loaded on this build freezes at once in a `BRK` loop in the
  old `$80` window; no marker.

Guards against it, wherever it comes from:
- **The week-end stub checks the minute.** It writes the marker and does the replaced store
  only when `$7FFFFF` is `$38` or more (the game stores the minute there before its own
  `CMP #$38`). Below that it returns without doing either.
- **The selector checks the marker against the file.** It accepts a marker only if the file's
  minute (save RAM `$04FF`) is the 6 that the week-end save stores. Otherwise the save's own
  week runs.

Tested (Mesen, step driver):
- A week 1 save with the marker and minute `$10` boots to week 1.
- Quick-end build: week 1 ends into week 2 (marker at minute `$38`), and a reset on week 2's
  menu stays on week 2. Week 3 ends into week 4.
- Regression (`tools/mesen/verify.sh`): the same results as 5y.

## 5aa. Mascots: eight player characters (2026-12-19)

The new-game menu now offers eight characters in place of BOY / GIRL: BOY, GIRL, LINK, IMPA,
MALON, SARIA, TERRA, TERRA 2. The choice is locked to the file, as BOY / GIRL was (`$001C`, now
0-7). `tools/mascots.py` builds it from the community mascot patches in `patches/mascots/`
(`ast_link_impa`, `_malon`, `_saria`, `_terra`, `_terra2`). These are user-supplied like the
ROMs and gitignored; without them the build leaves the mascots out and says so.

- **The patches.** Each turns the boy into the same Link and the girl into one other
  character. Their offsets assume a ROM with a 512-byte copier header, so all are `$200` too
  high. The two Terra patches differ only in her colors. The names are the ones each
  patch puts on its menu; both Terra patches say TERRA. The image keeps every sheet, so
  all eight can be chosen.
- **Sprite sheets.** At file load each week looks up the sheet bank by `$001C` (week 4
  `$8C:E9DE`, also `$8C:D1A3`/`E047`/`E35D` in weeks 1-3). That table is now 8 entries in
  fast space. The six new sheets each fill a free window (`$3A`-`$3F`), six more of the 64
  windows in use.
- **Body palettes** (5 armor rows of 15 colors). The two lookups (`$82:F495` at file load,
  `$9B:E60B` later) read an 8-entry pointer table. It points into copies of the boy, girl,
  Saria, Terra and Terra 2 palettes in fast space; Link uses the boy's colors, Impa and Malon
  the girl's, as in the patches. The two copy calls (`$82:F4C0`, `$9B:E799`) read from bank
  `$02` (`$9B` forced in the second), so both are replaced by a stub that reads from the
  copies' bank. The first puts `$02` back; the second leaves `$009B`, as before.
- **Menu icons.** The file menu (`$A4`) and the continue screen after death (`$A6`) draw the
  file's head as a 2x2 block of BG tiles. At each screen's setup (screen off, the 6 and 11
  NOPs at `$A4:8336` / `$A6:833D`), a stub uploads all eight heads and two arrow tiles to
  tiles `$5E`-`$7F`, blank in both banks. The `$A4` screen gets front views, `$A6` side views.
  The same stub puts the five patches' icon colors in palettes 3-7 (both screens' tilemaps
  use palette 0 only). The three icon draws (`$A4:8714`, `$A6:8516`, `$A6:8ED0`) now draw the
  file's head from those tiles.
- **New-game menu.** One row, `◄ head NAME ►`, on the BOY row. The GIRL row and the fairy
  cursor are gone. Up/Left and Down/Right cycle through the eight and wrap, with the menu's
  cursor sound. The key test at `$A4:8577` now takes all four directions (`$0F`). START
  stores the choice as before.

Tested (Mesen, step driver, new game from an empty save):
- Cycling forward and back draws each head and name.
- Each of the eight starts the game with its own sheet and body colors.
- A week 1 save set to TERRA shows her head on the file menu, and her sprite in play.
- Quick-end build: SARIA chosen in week 1 is still SARIA on week 2's file menu and in week 2.
- The continue screen (`$A6`) was not reached in testing: dying is hard to cause from the
  driver. It loads tiles, tilemap and palettes the same way as `$A4` and uses the same
  stubs.
- Regression (`tools/mesen/verify.sh`): rooms 144/144 in weeks 1-3; week 4 lockstep 1700/1700;
  exits as in 5y (`01F`, `003` flip between runs). This run also finished week 1's entrances
  `$49`-`$50`, which earlier runs never reached (their chunk timed out). They hang in the
  original, in the merged image and in the 5z build (`$4B`/`$4C` with the same values).
- `tools/mesen/mascotcheck.py IMAGE` starts a new game as each of the eight characters and
  checks, in play, the file's `$001C`, the sheet bank (and the sheet in it) and the player's
  palette row against the patches. All eight pass. A copy with one of Saria's palette
  bytes changed fails on SARIA only.

## 5ab. Master Quest and the options pages: groundwork (2026-12-19)

**Decided.** Options go on two pages:
- **New-game options.** A page after the character choice, for the options locked once a file
  starts: Master Quest, stronger bosses, and later item fix, timeless, 1/4 magic and the
  translation.
- **Options page.** The file menu's third item, after START and ERASE. It holds the options
  that can change any time (sublines, Maple, Aginah, pots, sword grab, lamp). It also lists
  the locked ones dimmed.

Each page fits about 9-10 options at the menu's spacing (28 x 22 tiles inside the frame).
Master Quest comes first, with stronger bosses as the second option to test the list.

**What Master Quest is.** Duke Serkol and Euclid's indoor patch (`mqindoors.zip`, "Master
Quest Indoor patch"): their dungeons, caves and houses from before the broadcast recordings
surfaced, some harder. It replaces the official indoors patch. The site's prebuilt MQ ROMs
(`mq1`-`mq4.zip`) also add a mascot, new intro graphics, a title screen, timeless, item fix and
stronger bosses, so the patch itself is the source. Every patch on the site assumes a headered
ROM: offsets are `$200` too high. Our four ROMs contain the official indoors patch exactly,
apart from 8 bytes of week 4's room `$7C` that a later patch changed.

**What the MQ patch changes** (applied to our ROMs; the patches are in `patches/mq/`, gitignored):
- **Room layers, rewritten in place.** The layer pointer tables are unchanged. Rooms that
  change, of 144: 29 (week 1), 48 (week 2), 63 (week 3), 68 (week 4).
- **Block dictionary entries** in `$AA`. Nothing else in `$AA`-`$AF` changes.
- **Weeks 3 and 4:** `$A0:8474` calls `$8700` instead of `$86F0`. That skips a special tile
  group drawn in room `$7C`, which MQ lays out differently. Both routines are already in the
  ROMs.
- The ROM title (`MQ W1`-`MQ W4`).

**Fit** (`rooms.plan` on our ROMs and the MQ versions):
- Adding MQ to the one shared dictionary would need 4566 blocks, over the 4096 limit (8 bytes
  per block, one bank).
- **MQ files get their own dictionary bank:** week 4's 2386 blocks, with the same numbers, plus
  1697 for the four MQ weeks: 4083 blocks.
- MQ layers of their own: 220 (110 KB). The other layers are week 4's.
- The 16x16 tile tables grow by about 290 tiles, well under the limit.
- In all: about 4-5 windows (20 are free).

**Plan:**
1. **Per-file option bits.** Find an unused byte in the file (`$7EF000`-`$7EF4FF`, saved with
   it), read by all four weeks.
2. **Rooms.** In `rooms.py`, a second plan for the MQ versions gives the MQ dictionary bank, an
   MQ pair of layer pointer tables per week (week 4 included), and the MQ-only layers. Each
   week's room loader (`$80:EAD8`) picks its layer tables and dictionary bank (`$80:EAFD`) by
   the MQ bit.
3. **`$A0:86F0` in weeks 3 and 4:** skip the room `$7C` case on MQ files.
4. **The new-game options page and the file menu's OPTIONS item** (`$A4`). The menu font lacks
   H, J, Q and Z; `$A4` has 39 free tiles (`$37`-`$5D`).
5. **Stronger bosses** (`patches/strong_bosses/`, by Con: bosses take twice the hits). It
   changes boss HP bytes in `$8D:B0xx`-`B1xx`, `$85:9E11` and `$9D:8F58`/`8FD1`, plus small
   code changes in week 2 (`$A0:8805`) and week 4 (`$86:DF61`, a stub at `$86:F260`). Each
   site checks the file's bit.
6. **Tests.** "Our ROM + the MQ patch" is the reference. The room sweep with the MQ bit set
   compares a merged week against it, just as the regression compares against the original.

**Done (2026-12-19):**
- **Options** (`tools/options.py`): save RAM `$1E10` = `'O' 'P' bits ~bits`. That's next to
  the week switch's bytes, in a range no week uses (`$0F00`-`$1FFF`). Bits: 1 Master Quest,
  2 stronger bosses. Save RAM there is random until written, so the check makes old saves
  read as all off. A JSL routine returns the bits. START on the new-game menu writes them,
  from `$7EFFF4` (used by no week), in `weekswitch.new_stub`. The test flag
  `build_merged.py --options mq,bosses` sets the menu's starting value.
- **Master Quest rooms** (`tools/rooms.py`). `relocate` plans the MQ versions too:
  - MQ files get their own dictionary (4072 blocks), in a free window (`$39`).
  - The MQ tiles (+292) go at the end of the low weeks' 16x16 table.
  - The 217 MQ layers and the MQ pointer tables go in the slide area.
  - Each week's room setup (`$80:EAD8`, week 4's too) is `JSL` to a stub that loads the
    normal or the MQ tables, dictionary and 16x16 table by the file's bit.
  - Weeks 3 and 4: `$A0:86F0` goes to `$8700` on MQ files (16 bytes rewritten in place; the
    routine's `CMP #$7C` is dead code, and what it tests is X >= `$3300`).
  - Checks: `check_mq` decodes all 1152 MQ layers at build time. The room sweep (`--map`,
    144 rooms per week, a save with the MQ bit) matches "our ROM + MQ patch" in all four
    weeks. Against the official originals the same sweep differs in exactly the 63 / 29 /
    48 rooms the patch changes (weeks 3 / 1 / 2).
  - **Fix (play testing, 2026-12-19):** week 1 room `$53` showed two wall blocks (with
    collision) that the site's prebuilt MQ ROM doesn't have. The MQ patch replaces the official
    indoors patch: both are made for a ROM without indoor rooms, and our ROMs have the official
    one. Where only the official patch writes, the MQ rooms kept its bytes. `mq_rom` now first
    sets those bytes back to the pre-indoors value. In the room banks that value is 0 in all
    885/1264/1860 such bytes of weeks 1-3 in the prebuilt ROMs. This needs
    `patches/indoors/AST_indoors_w1-4.ips`.
    - Weeks 1-3 now decode the same as the prebuilt MQ ROMs in every room. The week 1 room
      sweep against the prebuilt matches 144/144.
    - Week 4 went from 8 differing rooms to 6: `$1A`-`$1D`, `$56`, `$8F`. Layer 2 of `$1B` and
      `$1C` differs entirely. The prebuilt also differs in bytes the MQ patch itself writes,
      so it seems to include other patches. **Resolved:** the prebuilt includes Item Fix (`mq_w4_itemfix_compl`). With it
      applied, week 4 matches the prebuilt in every room as well.
  - **Reference ROMs** (`tools/refroms.py` -> `build/ref/`): for each week, `official` (our ROM)
    and `mq` (the whole MQ patch on the pre-indoors ROM). Weeks 3 and 4 also get `_itemfix`
    versions of both (`patches/itemfix/`). The MQ references match the prebuilt MQ ROMs'
    rooms: weeks 1-3 `mq`, week 4 `mq_itemfix`. Use these, not the prebuilts (which add
    timeless, stronger bosses, a mascot ...), for room sweeps.
- **New-game options page** (`tools/newgame.py`). START on the character row opens MASTER
  QUEST / STRONGER BOSSES / START on the same screen:
  - Up/Down move the fairy; Left/Right or A switch; START (or A on START) makes the file;
    B goes back.
  - A hook on the menu loop (`$A4:856C`) runs the page.
  - The menu's new presses are `$20` (A X L R) and `$21` (B Y Select START, d-pad), from
    `$A4:F000`.
  - H, J, Q and Z are added as tiles `$37`-`$3A`.
  - Tested: each key's effect, B and back, and the file gets `'O' 'P' 03 FC`.
- **Regression:** rooms 144/144 in weeks 1-3 and the week 4 lockstep, as before. Week 1's
  exit chunk `$49`-`$50` hangs in the original too. After the hang, the merged run reported
  stale values for the rest of the chunk; `$4E` alone matches the original.
- **Menu fix:** START on the page clears rows 10-21 before the game makes the file. The game
  then draws only the file row, START and ERASE, so the page (and before it, the mascot name
  and arrows) stayed on screen. The user found the leftover name and arrows in play testing.

## 5ac. Stronger bosses per file (2026-12-19)

Con's patches (`patches/strong_bosses/w{N}_str_boss.ips`, "bosses need twice as many hits")
are installed by `tools/bosses.py`. They are gated by the file's option bit and the week in
`$7FFFF9`. The week check matters because these places are shared between weeks in the image.

| Week | Patch change | In the image |
|---|---|---|
| all | boss HP in the sprite HP table `$8D:B0D1` (the same table in every week; each patch raises its own week's bosses) | the only reader, `$8D:B787 LDA $B0D1,Y : STA $0E50,X`, becomes `JSL` to a stub with one stronger table per week. It has two copies: `$8DB787` (weeks 4 and 3) and `$A2B787` (weeks 1 and 2) |
| 1 | `$85:9E10 LDA #$30 : STA $0E50,Y` → `#$60` | in week 4's bank `$85`, which all four weeks run |
| 2 | the boss music routine `$A0:8800`: one more `LSR`, `CMP #$60` | `JML` to a stub that runs the patched copy or the original start |
| 4 | `$86:DF61 LDA $8DB84F,X` → `JSL` to the patch's stub (damage class) | the patch's stub runs inside ours |
| 4 | `$9D:8F54`, `$9D:8FCD` `CMP #$02` → `#$04` | stubs |

HP changes by week (sprite type: normal → stronger):

- Week 1: `$09` 6 → 12, `$53` 32 → 64.
- Week 2: `$8C` 16 → 32, `$8D` 4 → 8, `$92` 48 → 96.
- Week 3: `$54` 16 → 32, `$88` 48 → 96.
- Week 4: `$A2` 64 → 128, `$A3` 24 → 54, `$CB` 40 → 80, `$CC` 8 → 16, `$CD` 8 → 16.

The build stops if a patch changes anything else, or if a site's bytes are not where the week
runs them.

**Tests.** The emulator test catches the sprite setup in each week, switches the sprite to a
boss type, and reads the HP stored:

- Option on: the week's own bosses get the stronger HP (all four weeks).
- Option off: the original HP.
- Option on, another week's boss or an ordinary sprite: unchanged.

The other stubs only run in boss fights, so they were checked by disassembly from the image.
**Regression** (option off):
- Rooms 144/144 in weeks 1-3, and the week 4 lockstep 1700/1700.
- Exits: a few differ in weeks 1-3, only in the third value; mode, room and position match.
  That value isn't stable in the original either: week 2's `004` and week 3's `004` and `01F`
  show the same two numbers swapped between original and merged from run to run.
- Week 1 compared 52 of its exits. Four sweep chunks timed out, around the entrances that also
  hang in the original.

## 5ad. Timeless per file (2026-12-20)

Conn and JamesBond007's Timeless patch (`patches/timeless/timeless_w{N}.ips`, the "clockhide"
version, which the site's prebuilt Master Quest ROMs use). The last minute loops until the
week's goal is done. Option bit `TIMELESS` (`$04`), the third item on the new-game page.

**What the patch does** (all four weeks, from the IPS files):
1. **The week-end loop** (`$80:F930`, one copy per week). The routine runs at every minute tick
   with the new minute; from `$38` it ends the week. The patch stores `$37` instead, unless the
   goal is done: `$7EF37C` = 3 / `$0F` / `$3F` in weeks 1 / 2 / 3 (a bit mask of what is found),
   Ganon's defeat (`$7EF0B5` = 8) in week 4.
2. **Week 4's time-out ending** (`$A0:8B97`, 60 bytes). Only after Ganon; it sets `$7EF3CE` = 1
   instead of calling the ending (`$A0:8BF3`).
3. **The hidden clock**: bank `$8A` HUD code (about 14 places: the clock's tile writes become
   NOPs or blank tiles, the magic meter's buffer cells move up into the clock's place, and its
   tile rows) and the minute chime (`$80:8AB3`: `LDA #$06` becomes `#$00`).
4. **A `$B8:86B7` table change** (7 / 4 / 3 bytes in weeks 1 / 2 / 4). `$B8:8500` is the
   broadcast's subtitle schedule (one word per minute and quarter minute, index minute*4 +
   quarter, `$9000` = none, read at `$B8:8097`). The change takes out minute `$37`'s subtitles
   (the "one minute left" lines); week 1 moves the first of them to the end of minute `$36`.
   Week 3 has none at minute `$37`. (I first took it for a tile table and left it out, and the
   warning replayed in every looped minute.)

**Done: 1 and 2** (`tools/timeless.py`). The first instruction of each week's `$80:F930`
becomes a JML to a stub. With the file's option on, minute `$38` or later and the goal not done,
the stub stores `$37` (to `$7FFFFF`, `$7EF4FF` and save RAM `$24FF`, as the patch does) and
returns. Otherwise it runs the original instruction and jumps back into the original routine,
so the week-end save and the finish-marker hook see the end of the week unchanged. Week 4's
`$A0:8B97` block is copied (long addresses moved) and runs for files with the option; its first
instruction is a JML to a stub that picks it or the original.
- **Tested** (an injected call to each week's `$80:F930` in the emulator, four weeks, option on
  and off): with the option on and the goal not done, minute `$38` and later give `$37` in all
  weeks; goal done, option off or minute below `$38` run the original (save RAM `$24FF` = 6 at
  the end, the minute kept below `$38`). Week 4's `$A0:8B90` the same, with `$7EF3CE` = 1 only
  after Ganon.
- **Not tested:** the loop at the real minute tick in a played week (the test driver's clock
  does not run in the first few thousand frames), the new-game flow into a week's end.

**Hidden clock (`tools/hud.py`), all three changes of the patch's clockhide version, gated by
the Timeless bit.** The play HUD strip is a WRAM buffer (`$7E:C780`-`$C90D`) uploaded by one NMI
DMA at `$80:8D29` (same bytes in every week).
- *Play screen:* the DMA is replaced by a JSL stub. With Timeless on it copies the meter block
  (6x3 cells at `$C882`) over the clock block (`$C78A`: clock digits and the "-TIME-" label),
  blanks the old meter cells with `$207F` for the upload, then puts them back, so the game's own
  buffer is never changed. With the option off it does the original upload.
- *Pause screen:* the tail of `$8A:D6BA` (`STA $174E; SEP #$30; RTS`) becomes a JSL stub that
  blanks the TIME label and digits (`$16CA`, `$170A`, `$174A` rows) when the option is on.
  Shared bank `$8A` copies are hooked once.
- *Chime:* the minute chime (`LDA #$06 : STA $012E` at `$80:8AB2`) is skipped when on.
Checked with screenshots in weeks 1 and 4, option on and off.

**Subtitles (4, `tools/timeless.py`).** The reader's `LDA $7FFFA0` (the byte index) becomes a
JSL to a stub: with the option on it maps each index the patch changed (by week, `$7FFFF9`) to
an index of the original table with the patched value. Checked in week 1 from minute `$37`
(poked) through the loop tick and about 3800 frames: option on, no subtitles in the looped minute,
as in the prebuilt Timeless ROM (before the fix the minute's three subtitles played again each
loop); option off (minute `$30`), the same subtitles at the same times as the original.
**Regression** (option off): the same as before Timeless. Rooms 144/144 in weeks 1-3, week 4
lockstep 1700/1700, and the exit differences are the same unstable third value as in 5ac.

## 5ae. Item Fix per file (2026-12-20)

Con and Duke Serkol's Item Fix (`patches/itemfix/`, the `_compl` patches): the shovel is kept,
week 4 adds the magic cape and the mighty boomerang, and weeks 3 and 4 add the Book of Mudora
(it gates D8 and the Master Sword stone, with some dialogue changes). The objective screen
lists the items. Option bit `ITEMFIX` (`$08`), the fourth item on the new-game page, labelled
**EXTRA ITEMS** (decided with the user: no week names, though only weeks 3 and 4 change). Week 3
uses `w3_itemfix_compl`; week 4 uses `official_w4_itemfix_compl` or `mq_w4_itemfix_compl`,
chosen by the file's Master Quest bit. The option is locked per file, so weeks 3 and 4 always
agree (the readme warns that patching only one can leave week 4 unwinnable).

Everything is in `tools/itemfix.py`, called from `build_merged.py` after the HUD. Every site
checks that the image still holds the original week's bytes before it writes, so a clash with
another feature's hook fails the build. `IF_INVENTORY=1` prints the patch's sites by place.

**Text** (weeks 3 and 4). Messages 42, 51, 190, 324, 325, 326 and 343 change in week 4, and 190
in week 3. 324 and 325 change length, so the index built at boot (`$9C:C097`) could not be
reused. The text renderer's `LDA #$7F7F : STA $7F1200` at `$8E:993C` (shared, right after the
per-week text-bank stub) becomes a JSL: on Item Fix files the stub looks the message number
(`$1CF0`) up in the week's list and points `$04`/`$06` at the Item Fix copy. The official and
MQ patches have the same text.

**Rooms** (week 4). The patches change rooms `$1A-$1D $36 $3D $7C $8F` (official) and
`$1A-$1D $56 $8F` (MQ). `rooms.install_variants` adds a dictionary in a spare window (week 4's
blocks plus 530 new ones; no new tiles) and 88 own layers (44 KB), and puts a stub in front of
week 4's room setup that picks the Item Fix tables by the Item Fix and MQ bits, else falls
through to the MQ stub. The patch's other room-bank bytes are all dictionary entries of blocks
no room uses. `check_variants` decodes all 576 Item Fix layers against the patched ROMs at
build time (0 differences).

**Code sites.** The patch's new routines in week 4's banks go where the patch puts them (the
image still holds the original filler there, never read in the logs), except `$8A:F000`
(the original reads `$8A:F000-F01D` as data) and the MQ version of `$89:F010`, which move to
allocated space. Each changed instruction becomes a JSL or JML to a gate that keeps A and P,
reads the options and runs the patched or the original code; gates in shared banks also check
the week (`$7FFFF9`).
- Week 3 and shared: `$8A:CC71` (each week's routine; week 3's moves to `$8A:F600`), the item
  address table (`$89:8541`, item `$1D` at `$7EF357`: readers `$87:B597` and each week's
  `$89:8643`), and the chest contents (a gate before the existing hook at `$81:DF9F`).
- Week 4: the stores the patch drops or moves (`$80:8B14`, `$8C:E9B6`, `$82:A8D9`, `$82:D008`,
  `$82:D99F`, `$89:A897`), calls sent elsewhere (`$82:E0FA`, `$89:830D`), the book check
  (`$9B:B7F7`), `$9E:DEB8`, the branch edits (`$87:B0A4`, `$88:9183`, `$9F:A284`, `$9F:A05D`),
  `$89:867A` (official or MQ), `$A0:9000` (the patch's `$9040` logic inlined, since builder stubs
  now use `$A0:9040`) and the room list at `$87:94EB` (a gate before the existing hook, with an
  Item Fix copy of the `$9F:96D2` list).

**Data sites** (week 4).
- Tables read with an index (`$88:9350`, `$88:C170`, `$89:84C3`, `$8A:D23B`, `$8A:E259-E25F`):
  each reader (`$88:940F`, `$88:C43D`, `$88:C4D3`, `$88:C504`, `$8A:D37F`, `$8A:DA9C`, and the
  four palette loads at `$8A:D8E3-D91F`) gets a gate that, on Item Fix files in week 4, compares
  the index with those the patch changes and loads the patched value. The flags after are the
  load's.
- Room lists in `$9F`: the door lists (`$9F:81D1` + 3 x room; the patch edits the shared empty
  list `$9F:8388`, used by 63 rooms, and room `$1D`'s at `$9F:840B`) and the item lists
  (`$9F:9303` + 2 x room; room `$1D`'s at `$9F:9439`). Their readers in shared `$81` are already
  per-week hooks (`$81:B76E`, `$81:B8A0`, `$81:DC4C`), so gates go in front of them and swap
  the list pointer for an Item Fix copy. The build asserts that these lists cover every changed
  byte in `$9F`.

**Checks.**
- Build time: the byte checks at every site, `check_variants` (0 differences), the text
  compared with the patched ROMs' messages.
- Jump tests (each site entered directly in the emulator with registers and memory set, option
  on and off, and week 3 for the shared ones): text (messages 324, 42, 190 in week 4, 190 in
  week 3), chests, `$8A:CC71`, the item address, all week 4 code sites, the data gates (each
  changed index, a neighbouring index, and week 3) and the list pointers. All as expected.
- New-game page: four items, START at row 20, EXTRA ITEMS toggles (screenshot).
- Week 4 lockstep with the option on (new file, `--boot 4 --options itemfix` and
  `mq,itemfix`) against the original week 4 with the official and MQ Item Fix patches (prepared
  as `zt_orig4k_f.smc`): 1700/1700 samples each.
- Regression with the option off: rooms 144/144 in weeks 1-3, week 4 lockstep 1700/1700. The
  exit differences are the known unstable third value; this run also reached some exits that hang
  in both the original and the merged image (week 2 `$051-$057`, week 3 `$051`, week 1 `$038`),
  which show as differences only because the values after a hang are noise.
- Not checked: a week 4 room sweep with the option on. Both the patched original and the merged
  image stay in mode `03` from the sweep's save and never reach a room (the same happens with the
  earlier MQ week 4 sweep), so it says nothing; the build-time layer check stands in for it.
  Play testing (book chests, shovel, cape cave, boomerang, objective screen, the week 4 ending
  with Timeless) is left to the user.

## 5af. Translations, switchable at will (2026-12-20, in progress)

**Decided with the user.** Dialogue, menus, fonts and in-game text graphics of every available
translation, with the language switchable at will (it touches no save data). The slideshow
pictures (intro and sublines, `$C0+`) and the end-of-week screens (`$B2-$B7`) stay English: the
French and German pictures alone need about 2.9 MB and the image has about 2.1 MB free.
Translated slideshows, end screens and title screens (Japanese: Conn's or Darkshade's) are for
later, as **build options** (one language's pictures per image; done for French and German and both
Japanese title screens, section 5an).

**Patches** (in `patches/`, read in memory from the zips, never extracted; `tools/lang.py`):
Spanish (`ast_trans_esp.zip`), French (`ast_trans_fr.zip`, "Version originale"; its MQ set
differs only outside the dialogue, so it adds no lines), German v2 (`ger_translation_v2.zip`,
not `old_v1`) and the Japanese kanji restore (`ast_restore_japa.zip`). All are IPS files for
headered copies of the official ROMs. Our ROMs are a slightly newer base (probably the site's
bugfix patch: a routine at `$BC:FF00` and one at `$83:F000` with hooks at `$80:D4BA`,
`$82:F4BB`, `$87:AEA7`, `$8D:AA63`). French, German and Japanese overwrite or revert these;
those writes are dropped and ours kept. German's room-bank writes (`$AA-$AF`) are an older
indoors version, not translation, and are dropped too. `python3 tools/lang.py` prints the
inventory: every changed byte, grouped into runs and classed (text, font, sheet, code, ...).

**The setting.** `$1E14-$1E17` in save RAM: `'L' 'G' n ~n`, outside the file records, so
ERASE keeps it. A fresh cartridge reads as 0 (English). `optionspage.read_stub` returns it in
A (0 unless the record checks out and n is below the number of built languages). It is changed
on the OPTIONS page, the third item of the saved-file menu (START / ERASE / OPTIONS):
(the page also holds the other cartridge settings since 2026-12-22, section 5ah).
LANGUAGE cycles with Left/Right/A through the built languages (ENGLISH, ESPAÑOL, FRANÇAIS,
DEUTSCH, NIHONGO, in the menu font with a tilde and a cedilla tile added), BACK or START/B
closes it. `tools/optionspage.py`; the page saves and restores rows 10-22 of the menu
(`$1800-$1B3F` in save RAM as scratch). The page lists only the languages `lang.SUPPORTED`
handles so far.

**Spanish** (done). No code changes in the patch; four kinds of data, each switched by a gate
that reads the language:
- Text (`$BC`, 364 messages, the same format and count as English, the same in all four
  weeks): every message is placed in the slide area and a pointer table (364 x 3 bytes) built
  per language and week (deduplicated: one table). Both copies of the renderer's message setup
  (`$8E:993C` for weeks 3-4, `$A7:993C` for weeks 1-2) JSL a stub that runs the original
  instructions (or Item Fix's stub, where that sits) and then, for a language other than
  English, points `[$04]` at the language's message `$1CF0`.
- Dialogue font (`$BE:8000`, glyphs of chars `$00-$5F`, widths at `$BE:8C00`): one copy of
  `$BE:8000-8CFF` per language. Gates at `$8E:9E1C` (glyph pointer; chars `$60+`, such as the
  space `$FF` at `$BE:9FE0`, keep `$BE`'s glyphs, as `$BE:8D00+` holds other data that differs
  per week) and `$8E:9E2B` (width), in both copies.
- Graphics sheets `$71/$72/$DC/$DD/$DE` (three streams: the HUD and menu labels VIDA, OBJE,
  TABLAS and the item names such as ARCO Y FLECHAS). The sheet loaders read the table at
  `$8E:8000` at two entries, `$8E:97F1` (Y = sheet) and `$8E:97D4` (Y + `$73` = sheet); both
  are already JML hooks to per-week stubs in both copies, and a gate goes in front of each: for
  a changed sheet it sets `[$C8]` to the language's stream and goes on to the decompressor at
  `$9800`.
- `$A3:8000` (week 1 only, read at `$8A:C4A5` through the table at `$8D:E02E`): a gate swaps in
  the language's table and strings. Not seen read in play so far; kept so every changed byte
  is handled.
- The build asserts that every byte the patch changes (below the slide area) is covered by one
  of these.

**Checks (Spanish).**
- Jump test of the text stub (both copies): in each week, Spanish gives the patched original's
  message bytes; English, and a message number past the end, leave `[$04]` alone; registers,
  stack and `$7F1200` as before.
- In play (`--boot 1/2/3/4`, a save with LANG = Spanish, messages shown by setting `$1CF0` and
  mode `$0A`): messages 42, 190 and 324 are pixel-identical to the Spanish-patched original in
  weeks 1 and 4 (text box area); weeks 2 and 3 show the same Spanish text. The pause menu and HUD
  match the Spanish original (OBJE, TABLAS, ARCO Y FLECHAS, VIDA).
- English: the boxes match the English original; the regression below.

**Spanish, filling the gaps** (2026-12-21). What the Spanish patch leaves English, in our own
wording (unofficial; ASCII letters only, as the tiles have no accents), with the mechanisms the
French work built:
- File screens: JUGAR, BORRAR, CHICO and CHICA (`lang.MENU_WORDS`), the footer "- GUARDADO
  AUTOMATICO -" and the continue screen's RESULTADOS, SEMANA 1-4 and PUNTUACION
  (`lang.TILEMAP_TEXT`, drawn into copies of the tilemaps). The continue screen's font has no
  D: the menu font's D goes into its first blank tile (`$47`).
- Pause menu: the item names and the action words (ALZA, LEE, HABLA, TIRA, CORRE, NADA) in the
  `$8A` tables (`lang.MENU_ITEMS`, `lang.MENU_ACTIONS`, built by `lang.menu_text`), in a twin of
  each `$8A` copy (windows `$37` and `$33` today), chosen by the same data-bank gates as French.
- Pause menu and HUD labels (2026-12-22): HORA (for TIME: TIEMPO does not fit its two tiles),
  PUNTOS and EQUIPO, drawn into Spanish copies of the menu sheets (`$71`/`$DD`, `$72`/`$DE`,
  `$DC`: the BG3 tiles `$00-$17F`) by `lang.LABELS`, in two small fonts that redraw the
  originals' SCORE, EQUIPMENT and VIDA exactly (checked at build time, as is each English
  word's CRC in every week and sheet). The copies are stored as short literal runs: the
  decompressor's long-header path (`$8E:9829`) is hooked by our base and breaks on long ones.
  DO, over the action box (tiles `$82-$83`), became HAZ (2026-12-22, "do!") in a third font
  of 4-pixel box letters that redraws DO exactly. Checks: weeks 1 and 4, HUD and pause menu
  show the new words; English BG3 tiles and tilemaps in the pause menu byte-identical to
  before; English still shows DO.
- Broadcast subtitles: all 406 cards translated (`tools/subs_es.txt`, keyed by the English
  card's text, speaker portraits kept where they were). The build decodes each week's English
  pictures, encodes the Spanish ones with the same tiles, and the subtitle gates take a Spanish
  variant (the English tile block, so no block gate for Spanish).
- Checks (week 4): the saved-file menu shows JUGAR, BORRAR, OPTIONS and the Spanish footer; the
  new-game menu CHICO; the pause menu ARCO Y FLECHAS and ALZA, LEE, HABLA, TIRA, CORRE, NADA.
  Subtitles from minute 6 for 70 seconds: each of the six rows in VRAM `$6340` is the Spanish
  card for the English original's row at the same point, and on screen. French and English
  subtitles unchanged (the same six rows as their originals). At build time every English card
  decodes and re-encodes to the same bytes, and all 406 translations are used. The file-menu
  checks under French below were rerun on this build.
- English regression (language unset, with the French file screens): rooms 144/144 in weeks
  1-3, the week 4 and Item Fix locksteps 1700/1700. The exit sweeps differ only at the known
  unstable values, week 1's `038`, and entries where the original hangs as well (week 1
  `041-048`, week 3 `04F`, `051`; rerun alone: the same hangs, and `050`, `052` identical).

**French** (done; the intro is a build option).
- Done: text (364 messages; the patch's text ends at `$FE9F`, so the walk counts messages),
  font, `$A3` item names, sheets `$53` and `$78`, and the patch's glyph fix-up: our base's
  routine at `$97:9000` (fix-ups after a decompression) gets a gate that, in French, goes on to
  a copy of the patch's `$BD:9000`. The sheet gate is now general: every hooked read of the sheet
  table (bank, high and low parts; `$8E:85BB`, `9358`, `94E2`, `973A`, `97A8`, `97D4`, `97F1`,
  both copies: 42 reads) loads the language's stream for a sheet it changes, RAW sheets
  included.
- Dropped (`lang.DROPPED`): the header checksum; the message index builder's end check
  (`$9C:C0F1`, `$BD:FF00`: our pointer tables don't use the builder); our base's `$BC:FF00`
  routine, which the patch moves to `$BD:FFC0` (asserted identical) with its call at
  `$8E:9E54`; `$97:900C` (a branch into NOPs either way).
- Pause menu, dungeon map and HUD (TEMPS, VIES, TABLETTES, EQUIPEMENT, the action words,
  PALAIS 1, the floor labels). The patch changes tables in `$8A` (read with the data bank set
  to `$8A`), straight-line tile writes in `$8A` code, and adds `$1800` bytes of tiles that its
  `$AF:A000` uploads to VRAM `$7000` at `$8E:93A2`, before the RAW sheets go up behind them.
  - Each copy of `$8A` (week 4's, shared by week 3; week 1's in window `$96`, shared by week 2)
    gets a twin in a spare window (`$36`, `$32` today): the image's bank with the patch's bytes. Every
    `PHB : PHK : PLB` in `$8A` (16 per copy) becomes a gate that sets the data bank to the twin
    in French (`PEA : PLB : PLB`); the instruction after it goes along (a final `JSR` as
    `PEA return-1 : JML`, so its RTS comes back to `$8A`). At `$8A:E63F` a branch lands on the
    `JSR`, so that gate takes the `REP #$30` before the `PHB` instead. A window keeps WRAM
    (`$0000-$1FFF`) and the registers in reach of the data bank.
  - The HUD's tilemap is copied by `MVN $7E,$8A` (`$8A:E636`): a gate swaps the source bank.
  - Seven runs of `LDA #tile : STA` (`lang.MENU_CODE`) get gates with both versions.
  - The tiles: a gate at `$8E:93A2` (both copies) calls a copy of the patch's routine. That
    routine's 16-bit `STA $4301` also clears `$4302`, the source address's low byte (harmless
    at the patch's `$AF:C000`), so the copy of the tiles is page-aligned.
- Dropped as well: the patch's overworld map tweaks (`lang.MAP_CODE`, routines in `$86`).
  They show no text and the patch's map is pixel-identical to the English original's: closing
  the map with B alone skips `$82:E0A5`, a blank tile goes to VRAM `$47E0` when it opens, and
  something is drawn 4 pixels further while it blinks. (They turned out to be the cancel flute
  transport patch, now always on in every language: section 5ag.)
- Broadcast subtitles. A subtitle is a `$80`-byte tilemap row at `$B8:9000 + k x $80`, chosen
  each quarter minute from the schedule at `$B8:8500` and sent by DMA to VRAM `$6340`
  (`$B8:80C0`); a `$150`-byte tile block at `$B8:8200` goes to VRAM `$70F0` (`$B8:8134`). The
  patch redraws both in place and leaves the schedule alone. Each week's French pictures
  (`$9000` to the last one the schedule names; 53 KB for the four weeks) and the block (one
  for all weeks) are copied to the slide area. Two gates per week's `$B8`:
  - The picture's `STA $4302 : LDA #$0080` (A = the address): in French, an address among the
    pictures moves to the copy, and the rest of the DMA's setup (to `$80F5`) runs from a copy
    that writes the bank from the stack (`$4302` reads back as open bus in Mesen, so a later
    gate can't tell). Other addresses (`$E000`, the blank row in some modes) keep the week's
    bank.
  - The block's `LDA #$B8 : STA $4304`: in French, the copy's address and bank, then `A = 0`
    as the original leaves it: the routine after it shifts A in 16 bits to make the subtitle
    index, so a stray high byte there sends the wrong rows.
- File screens (`lang.Install.files`). The patch's file menu: START, ERASE and the new-game
  names (BOY, GIRL) drawn in code, the footer ("YOUR PROGRESS IS AUTOSAVED") in the `$A4`
  tilemap, J and Q added to the menu font; and the continue screen's RESULTS 1 and 2 (after a
  game over: `$9C:D2A8` saves and goes to `$A6:8000`) in the two `$A6` tilemaps.
  - The three tilemaps are copied to `$7F0000` by alike loops (`$A4:8500`, `$A6:8500`,
    `$A6:87BE`); a gate after each loop's `REP #$30` (A's width before it is unknown: a gate
    that assumed it broke START) copies the language's tilemap: the image's with the patch's
    bytes, its Q (tile `$37`, with a tail tile `$38` below) turned into ours (`$39`).
  - START (`$A4:8920`) and ERASE (`$A4:8950`, our row 19), 8 x `LDA #tile : STA`: gates with
    each language's words (`lang.MENU_WORDS`: JOUER, EFFACER).
  - The new-game names: our mascot menu's name loop gets a gate that draws the language's
    names (GARÇON with a cedilla, which the patch leaves out, and FILLE; the others as they
    are) and a row of marks under them.
  - A language change on the OPTIONS page runs our routine in its change slot: the footer rows
    from the new language's tilemap, and START and ERASE written into the page's saved rows,
    so the menu comes back in the new language when the page closes.
- Not used (`lang.DEFERRED`, decided with the user 2026-12-21: a build option with the
  slideshows): the intro (`$A8`), where the screen at `$A8:855C` takes its tiles from
  `$A5:E000` (the patch's small "SEMAINE" letters at `$A5:FB45` and `$FD65`) and its tilemap
  from `$B1:F000` (`$B1:F568`).
- Checks: messages 42, 190, 324 pixel-identical to the French-patched original in weeks 1 and 4
  (text box). Week 4: play screen (HUD) pixel-identical to the French original, pause menu too
  except a few background pixels (the room behind it, as in Spanish), the Palace 1 dungeon map
  the same (PALAIS 1, 1e, -1; the top rows differ in English as well: timing). Week 1: pause
  menu pixel-identical. Spanish unchanged; English play screen, menu and maps pixel-identical
  to the English originals. Subtitles (weeks 4 and 1, from minute 6 for 70 seconds): the row in
  VRAM `$6340` goes through the same six contents as in the French original, and as in the
  English original with the language unset; the screenshots show the same French lines.
  Weeks 2 and 3: the data checked at build time (every schedule entry's French picture).
  File menu (week 4): the saved-file menu as in the French original (JOUER, EFFACER, the footer)
  with our OPTIONS under them; French to English on the OPTIONS page and back shows START,
  ERASE and the English footer, English to French JOUER and EFFACER; the new-game menu shows
  GARÇON, FILLE, LINK. The continue screen was not reached in the emulator (a forced game over
  went back to play); its two French tilemaps in the image equal the patched ROM's.

**German** (2026-12-21; the intro and end screens are build options). `ger_translation_v2.zip`.
The inventory counts 1.4 KB of changed code in about 85 runs, but most of it is the patch's
older base, not translation: the patch was made on the release before ours and writes back the
older code wherever our base differs.
- **Dropped as base differences** (`lang.DROPPED['de']`, read side by side, week 4 and week 1
  where it differs): `$80:8049/8181/81C9/899E/8B65/8B7C` (our base's hooks such as
  `JSL $80F9C0`, `JSR $F760`, `JSR $F6E0`, and the BS-X check's `BRA` turned back into `BNE`);
  the routines our base keeps in `$80:F6E0-F9C0` and their callers (`$81:D03D`, `$85:E10B`,
  `$86:C6E1`, `$89:877C`); `$82:906D`, `$83:F000-F0E8`, `$87:AEA7`, `$8D:AA63` (the hooks the
  other patches also undo); `$89:E5F3` (weeks 1-2); `$8C:CFB4` and `$8C:DE00` (week 1);
  `$9C:CBC2`, `$9C:D1D3`; `$A0:8044-806C`, `$A0:8080-80BB` (week 1), `$A0:810D`,
  `$A0:88B0-8A28`, `$A0:9000` (our base's broadcast hooks); `$A4:87BC`, `$87CC`, `$8C28`,
  `$8C78` (our base keeps the file's week byte at `$7FFFB8`); `$A6:879D-87D1`, `$8890`,
  `$8F0E-8F22` (the continue screen's older joypad reading); `$B8:8000`, `$80F6`, `$8180`,
  `$8800-88ED` (the subtitle driver: German's `$B8:8800` is our base's `$B8:882B`, shifted);
  week 1's `$E000` card written `$80` bytes later, and a copy of it at `$BA:E000` (weeks 3-4)
  that nothing reads; the header. Also `$A4:F021` (a joypad routine for the patch's own menu
  code). Not text, and dropped as probably base differences as well: `$8C:8161` (and its place
  in the other weeks: map16 entries given the priority bit), `$8C:ECD7`, `$9F:90F9` (two
  values `$23` to `$17`), `$96:B618` (weeks 1-2, unlogged).
- **Also dropped:** the room banks (`$AA-$AF` outside the half that holds the tiles below,
  `lang.DROPPED_ROOMS`: an older indoors version); the intro (`$A8`, `$A5`, `$B1`, as French:
  the slideshow build option); the end-of-week screens (`$B2-$B7`).
- **Text:** 364 messages per week in two banks. The patch's index builder walks `$BC:8000`
  until the start pointer equals `$FF08` (weeks 1-2) or `$FF09` (weeks 3-4): messages 0-340.
  Then it goes on at `$9C:D210`, walking `$BD:8000` until `$8A79` (`$8A7A` in week 3); the
  first `$BD` message (1-2 filler bytes) gets no number, so 341-363 follow. The renderer picks
  the bank by message number (`$8E:F430`, `CPX #$02AA`). Our pointer tables hold 24-bit
  pointers, so `lang.messages_two_banks` replays the two walks and none of that code is needed
  (dropped: `$8E:9937`, `$8E:F430`, `$9C:C0F1`, `$9C:D210-D2AC`). `$9C:8247` (English
  "TEMPLE" to "PALACE", a string English shows) is dropped too. `$8E:9E56` (`JSL $BDFF00`) is
  our base's `$BC:FF00` routine moved, as in French (`lang.Install.drops` asserts the bytes).
- **Font:** glyphs and widths of the umlauts, in `lang.FONT`; the week 1 item names (`$A3`),
  as French.
- **Pause menu, HUD, dungeon map:** as French (`$8A` twins, the data-bank gates, the HUD's MVN,
  `MENU_CODE` gates), with one difference: German changes `$8A` differently in weeks that
  share a copy (weeks 1 and 2: the item names' centring at `$8A:DE5A`, `$8A:E000`; weeks 3
  and 4: `$8A:E132`, `$E208`, the action words at `$E4EA`, `$E513`, a HUD byte at `$ED98`).
  So each copy gets one twin per group of weeks with the same bytes (German: four, windows
  `$35`, `$34`, `$31`, `$30`), and the gates pick the twin by the running week
  (`lang.Install.by_week`: `$7FFFF9`, registers kept). The patch translates the LIFT action
  word (entry 0) only in week 3 and entry 2 only in weeks 3 and 4, so week 1 and 2 files
  showed LIFT; `lang.Install.fill_actions` copies those entries from the weeks that have them.
  - The BG3 tiles: `$1800` bytes uploaded to VRAM `$7000` by `$AF:A000` (weeks 1-2) or
    `$BA:A000` (weeks 3-4), the same routine as French's (the copies are identical: one copy,
    one upload routine), called at `$8E:93A2` (the `TILES` gate, now with a variant per patch
    language) and at `$A0:80D9`, before the broadcast's `JML $808971`: a gate in each week's
    `$A0` runs the upload and then the week's own JML (week 3's goes to `$928971`).
- **File screens:** the patch redraws the menu font's tiles `$33-$38` as Ä, Ö, D, H, J, Ü and
  the continue screen font's `$47` as H. `lang.TILEMAP_TILES` maps those tiles in the patch's
  tilemaps to our letters; letters our fonts lack (Ä, Ö, Ü in the menu font, from `$3D`; H in
  the continue screen's, after Spanish's D) are copied from the patch into blank tiles.
  LÖSCHE (ERASE), JUNGE and MÄDCHEN through `lang.MENU_WORDS` and the mascot-name gate (Ä is
  one tile, so no marks row). The title's Ü and RESULTS (`$A6`) come from the patch's
  tilemaps. The patch's footer takes two rows (GESPEICHERT WIRD / AUTOMATISCH) and our OPTIONS
  item needs the upper one, so ours says AUTOMATISCHE SPEICHERUNG in one row
  (`lang.TILEMAP_TEXT`, which now goes over a patch's bytes).
- **Subtitles:** the patch re-times them: its own schedule (`$B8:8500`, 224 words) and more
  cards (`$9000-$CCFF`). Per week, a copy of both (12 picture sets and 4 schedules for the
  three languages, 163 KB). The schedule is read twice, `$B8:80A7` (`LDA $8500,X :
  CMP #$9000`) and `$B8:80C9` (in the picture DMA's gate): in German both read the copy. The
  patch NOPs the tile block's DMA trigger (`$B8:814A`): its letters come with the BG3 tiles
  above, and the block would overwrite them; the block gate's German variant leaves the routine
  before the DMA. Timeless: its stub (`$B8:8097`) turns the English schedule's last-minute
  indexes into blank ones, but German has its cards elsewhere (week 4: `$DD`, `$DE`), so with
  Timeless in the build (`read_opts` passed to `lang.install`) German's read also gives `$9000`
  for German's own last-minute entries when the file has the option.
- **Checks** (week 4 and week 1 unless stated):
  - Messages 1, 42, 190, 324, 341, 352, 363 shown by message number in play: the same German
    text as the German-patched original (both banks; 363 is "Wenn du Grabsteine nicht
    verschieben kannst..."). HUD (ZEIT, ENERGIE) as in the original.
  - Pause menu, all four weeks: PFEILE & BOGEN, TAFELN, AUSRÜSTUNG, HEBEN, LESEN, SPRECHEN,
    ZIEHEN, LAUFEN, SCHWIMMEN, ZEIT, PUNKTE (the original with its save shows the same labels;
    weeks 1 and 2 showed LIFT before `fill_actions`).
  - Subtitles from minute 6 for 70 seconds: the row in VRAM `$6340` goes through the same six
    contents at the same minutes as in the German original, and VRAM `$70F0` (the letters) is
    the same. Week 4 from minute `$37`: without the Timeless option the same two cards as the
    original; with it none, and the minute loops.
  - File menu: LÖSCHE, OPTIONS and the one-row footer; the new-game menu JUNGE and MÄDCHEN;
    OPTIONS from German to English (Right) and French to Spanish (Left). The three German
    tilemaps checked cell by cell against the patched ROM through both fonts: the title and
    RESULTS screens draw the same glyphs, the footer rows differ as intended.
  - Spanish and French tilemaps byte-identical to the previous build's.

**Japanese (built and checked, 2026-12-22).** `ast_restore_japa.zip` restores the original
Japanese script and text engine, which the English ROMs still carry, so most of the patch points
back at what is there and clears what English added.
- **Text:** the original script is still at `$9C:8000-C072` in every week (the same in all four
  after the patch, which edits 484 bytes). It is read in place: the walk to `$C073` gives 365
  messages, numbered as English through 363; 364 is extra and never shown. The pointer table
  for Japanese points into `$9C`, through the same index and renderer stubs as the others.
- **Renderer:** the patch puts the original fixed-width renderer back (kana and kanji, `FD xx`
  two-byte codes; font `$8E:B1D7`, table `$8E:E9F8`, both still in the image). Six sites in
  each `$8E` copy (week 4's and `$A7`), 12 gates: `$9829`, `$9B6F`, `$9D78`, `$9E0A-9ED5`,
  `$A4E6-A509`, `$A530`. The Japanese variant is the patch's code moved to the slide area:
  `JSR` becomes `PHK : PEA ret-1 : PEA rtl-1 : JML` through the copy's own `RTL` at `$833D`,
  and branches out of the run become the opposite branch over a `JML`. The other languages
  run the original bytes moved the same way. `$9829` is our hook (`JML`/`JSL`), kept for them.
  The `$BE` font is never read in Japanese (checked on the patched original with a read
  callback), so it gets no copy.
- **Pause menu:** label pictures in the sheet streams (`$71 $72 $78 $DC $DD $DE` in every week),
  switched by the sheet gates. The `$8A` data in a twin per copy (weeks 1-2 window `$33`,
  weeks 3-4 `$2E`), and the code runs that move the action words (`JA_MENU_CODE`), merged
  with the other languages' runs into one set of gates. Week 1's item names: the patch's
  routine (`$8A:C4A5`) with its tables `$8D:E02E` (pointers and the kana-to-tile table,
  0x17C bytes), moved and gated like the other languages'. The HUD stays TIME/LIFE, as in the
  original Japanese broadcast.
- **Subtitles:** none. The original broadcast had none, and the patch's kana take the letters'
  tiles (the patched ROM shows kana garbage on the subtitle line), so Japanese gets a
  schedule of blanks.
- **File screens:** English (the patch leaves them alone). A kana file menu would be ours: 26
  free tiles left in the menu font, 21 in the continue screen's font.
- **Dropped:** our base's routines and hooks (`$80:D4BA`, `$80:D51D`, `$82:F4BB`, `$83:F000`,
  `$87:AEA7`, `$8D:AA63`, `$97:9000`, `$9C:CB51`, `$9C:CC22`, `$A4:8A84`, `$B8:8182`, `$86:D9B3`,
  `$8C:E656`, `$8C:ECD7`), what the stubs do (`$9C:C0A5`, `$9C:C0F1`, `$8E:9937`), the zeroed
  or restored banks (`$BC`, `$A3:8000`, `$BE:8000`), and four small runs that change nothing
  visible (`$82:85C4`, `$8D:E1AA`, `$91:9219`, `$91:939A`).
- **Checks** (emulator, against the Japanese-patched originals):
  - Messages 42 and 363 (week 4) and 190 and 341 (week 1): the text box pixel for pixel.
  - Pause menu in all four weeks, with week 1's item names: identical.
  - Subtitles: the line stays blank through minute 6 (the others show their 6 cards).
  - OPTIONS: NIHONGO between DEUTSCH and ENGLISH both ways; the file menu stays English.
  - Spanish, French and German subtitles, and the French and German pause menus, unchanged.

**Item Fix's messages** (2026-12-22). On an Item Fix file, the eight messages Item Fix changes
(week 4: 42, 51, 190, 324, 325, 326, 343; week 3: 190) show our wording in each language
(unofficial; `lang.ITEMFIX_TEXT`, in each translation's own terms: Libro de Mudora, livre de
Mudora, Buch von Mudora, ムドラの書). Each language and week gets a second pointer table with them,
chosen in the language's text stub when the file has Item Fix on (`read_opts`, the options
reader); without Item Fix, the translation's own messages as before. Pages the translations
already had (the sword hint in 325) are kept as they wrote them.
- Encoding: `lang.encode_text`. Spanish, French and German use their fonts' accent codes; the
  build checks each line's width against the font's width table, at most 154 pixels (a line
  past about 158 wraps over the box's first tile: a French line of 159 drew its "!" over the M
  of the first line). Japanese uses the original renderer's characters (`JA_SINGLE`,
  `JA_KANJI`: the codes and the 254 kanji of `FD xx`, read off the screen by drawing every code
  in the Japanese-patched week 4), at most 14 a line.
- Checks (emulator, Item Fix on): all seven week-4 messages in each language (first pages; the
  later pages and the shovel's choice in French), week 3's 190 in each, English unchanged
  (Item Fix's own text), and French with Item Fix off still the translation's.

**The witch's line** (2026-12-22). At the end of weeks 1-3 (message 235) the translations
said the original "Still a long way to go. Don't forget to tune in to our next broadcast"
(Japanese: まだまだ先は長いぞよ / 次回の放送も楽しみにしておれ / 忘れるでないぞえ　ヒッヒッヒ).
They now say what our English edit says (`lang.WITCH_TEXT`, swapped into each language's
pointer tables for weeks 1-3, after checking each translation's first line): "Aun hay un largo
camino que recorrer. ¡Vuelve pronto! Hehehe.", "Il reste encore beaucoup de chemin à
parcourir. Reviens vite! Hihihi!", "Du hast noch einen langen Weg vor dir. Komm bald wieder!
Hehehe." and まだまだ先は長いぞよ / またすぐに　来るのじゃぞえ / ヒッヒッヒ. Checked in week 1 in
each language; English unchanged. Week 4's message 235 is the original line, left alone in every
language (no broadcast follows week 4, so it is very likely unused; the Spanish patch's copy
there runs past the box's edge).

## 5ag. Cancel flute transport, always on (2026-12-22)

The user's choice: always on, no menu item (the wishlist: "I would consider permanently
enabling this in all builds"). `patches/ast_cancel_flute.zip` (the site's
`ast_cancel_flute_w{1-4}.ips`, headered; read in memory), installed by `tools/flute.py` after
Item Fix; left out when the zip is missing. On the bird's map, B alone closes the map without
flying (the other buttons fly as before), and a round B button icon blinks in turn with the
location marker.

- **The patch:** routines at `$86:F2C0-$F43E`, the same bytes in all four weeks, and five hooks
  in the overworld map module (`$8A`; weeks 3-4 two bytes earlier from `$8A:813A` on):
  `$8023` (the map opens: the icon's tile to VRAM `$47E0`), `$80D0` (the buttons: B alone sets
  a flag at `$7F5006`, which only the boot-time RAM clear touches in the originals), `$813C`
  (the marker's blink test, now in the draw routine), `$8159` (the draw: the icon on alternate
  blink phases) and `$8232` (`JSL $82:E0A5`, the flight: skipped when the flag is set).
- **Here:** the routines in allocated space, the tile's address moved into the DMA routine;
  the two that return into `$8A` once per `$8A` copy. Weeks 3 and 4 share week 4's copy, and
  its `$8230` already holds the bank sharing's jump to each week's variant of the flight call:
  the leave stub runs those 4 bytes (a `JSL` comes back to the stub, the jump returns to
  `$8234` by itself). Weeks 1 and 2 share week 1's copy. Build checks: every patch byte
  accounted for, the original bytes at every site, a site shared by two weeks given the same
  hook.
- **Checks:** the map opened as the bird does (`$11 = $0A`, `$010C`, `$10 = $0A`) outdoors in
  weeks 1 and 3: B returns to the overworld with Link where he was, A flies (week 3 to another
  area); in the build without the patch B flies like A. The icon shows in the blink phase.
  Week 4 not run (its file starts in the sanctuary; it uses week 3's copy and path).

## 5ah. Cartridge settings: the sword grabs items and smashes pots (2026-12-22)

The user's choices: both on the OPTIONS page (the "change anywhere" settings), and every setting
on that page stored outside the file, as the language is. Both default to on (the wishlist).

**The page** (`tools/optionspage.py`):

        OPTIONS
        LANGUAGE    ENGLISH
        GRAB ITEMS  ON
        SMASH POTS  ON
        BACK

Up/Down move the fairy over the four lines and wrap; Left/Right or A change the line under it
(A on BACK, B or START close the page). The names are ours; the wishlist calls them "grab items
with sword" and "pot smashing".

**The record.** `'C' 'S' bits ~bits` at `$1E18-$1E1B` in save RAM, next to the language
(`$1E14`) and outside the file records, so ERASE keeps it. Bits: `GRAB` 1, `POTS` 2. Anything
else reads as `DEFAULT` (both on), so a fresh cartridge and old saves have both on.
`optionspage.settings_stub` (installed by `build_merged.build` even without the page) returns
the bits in A, P kept. The game reads them where the settings act, so a change takes effect at
once.

**The patches** (`tools/sword.py`; one IPS for all weeks each, headered, read from
`patches/ast_grab_items.zip` and `patches/potsast.zip`; each left out when its zip is missing):
- *Grab items* (`ast_grab_items.ips`): Link's hitbox routine ends at `$86:E95B` (`ADC #0 : STA
  $09`, then RTS); the patch calls its code there (`$86:F300-$F37F`), which for the item drops
  (sprites `$D8-$E6`), with no spin charge (`$79`) and on the sword's swing frames (`$3C`),
  makes Link's hitbox the sword's. Here: the code in allocated space (its two `JMP`s moved), and
  a gate at the site: the two instructions, then the setting (off: RTL). Its tables are read with
  the data bank, the week's `$86`, as in the original.
- *Pots* (`ast_pot_v2.ips`): two hooks in `$81`'s tile interaction, `$81:DB91` (`LDA $0301 : AND
  #$0002 : BEQ $DB8A`, the hammer test) and `$81:DBD0` (`CMP #$4040 : BNE $DBEA`), jump to its
  code (`$9D:F790-$F7F8`), which lets the sword break pots from the second sword on. Here: the
  code in allocated space with its jumps back into `$81` per `$81` copy, and gates that run the
  original instructions when the setting is off.
- All four weeks share week 4's `$81` and `$86`, so each hook is written once.

**Checks** (week 1, Link's house, after the opening):
- The page: the four lines; Right on GRAB ITEMS stores `02`, A on SMASH POTS `00`, Right again
  `02`; Down from BACK wraps to LANGUAGE; START closes it.
- Pots (Link given the second sword, below the right-hand pot, facing up, one swing): breaks
  with the default; stays with both off, and with GRAB ITEMS alone.
- Grab (a green rupee spawned 28 pixels below Link with the game's sprite properties, as
  `$8D:B776` loads them; one tap of B): taken with the default, as with the patched original
  ROM; left with both off and with SMASH POTS alone, as with the unpatched original. (A rupee
  without its properties, or a held B that starts a spin charge, is never taken: the patch's own
  limits, the same in the patched original.)

## 5ai. Cartridge settings: hurricane spin and lamp burns enemies (2026-12-22)

The user's choices: both on the OPTIONS page, changeable at will (nothing in the file depends on
them: the hurricane spin needs only the Master Sword, no item or flag), both off by default (the
wishlist). The names HURRICANE and LAMP BURNS are ours; the readme will explain them.

**The page** now has six lines; the four settings sit on consecutive rows (15-18), BACK on 20:

        OPTIONS
        LANGUAGE    ENGLISH
        GRAB ITEMS  ON
        SMASH POTS  ON
        HURRICANE   OFF
        LAMP BURNS  OFF

        BACK

Room for more lines (the user's idea, 2026-12-22): draw OPTIONS in place of the box's MENU
title, which frees row 11 and lets the lines move up.

**The record** gains `HURRICANE` 4 and `LAMP` 8. `DEFAULT` (an invalid record) stays GRAB+POTS,
and a record saved before these existed has them 0, so they start off everywhere.

**The patches** (`tools/sword.py`):
- *Hurricane spin* (`patches/ast_hurricane.zip`, `w4_hurricane.ips`, week 4 only, by Conn):
  holding B alone through a spin attack, with the Master Sword (`$7EF359` = 4) and enough magic
  (`$7EF370`, cost from the magic table by `$7EF37D`), keeps Link spinning; not while swimming
  or in recoil. Its sites: `$87:A839` (where a spin starts: `JSR $F7D0` and `JSL $A4F0C0` in
  place of `STZ $67 : JSL $87E257` and `LDA #3 : STA $5D`) and `$87:A88A` (where it ends:
  `JSL $A4F030` for `LDA #0 : STA $5D`), with a flag at `$7F5008`. Here: the `$87` routine at
  its own address in week 4's `$87` (still `$FF` in the image and never read in the logs of
  weeks 3 and 4, which share that copy: the build's free-space pool counts short `$FF` runs as
  used), the `$A4` code in allocated space (its three `JMP`s moved), and gates at both sites
  that need the setting and week 4; otherwise the end clears the flag and both run the original
  instructions. Week 3 uses the same `$87` copy, so the week test keeps it out there; weeks 1-2
  have their own copy, unchanged.
- *Its message:* the patch rewrites message 311 (the Master Sword: "...All of its power is
  flowing through you." becomes "...Hold B while spinning for the hurricane."). Here it is a
  copy, chosen at the text hook `$8E:993C` (chained after Item Fix's, before the languages')
  when the setting is on, in week 4. Other languages show their own (original) line.
- *Lamp burns enemies* (`patches/ast_lamp_burnsEnemies.zip`, one file for all weeks, by Conn):
  the lamp's second ancilla (`$2F`, spawned by the lamp with `$1A`) has its handler entry
  (`$88:83E7`, `$E638`) pointed at a routine that runs the fire rod's flame handler (`$88:86EC`)
  with `$0C54,X` = 1, so the flame burns enemies. Here: the entry points to a gate at the
  patch's own `$88:F516` (one `$88` copy for all weeks; same checks as above for all four
  weeks), which runs the original handler (`JMP $E638`) when the setting is off.

**Checks:**
- The page: the six lines; Right on HURRICANE stores `07` (from the default), A on LAMP BURNS
  `0F`, Left on it `07`; Down from BACK wraps to LANGUAGE; START closes it.
- Lamp (Link given the lamp and magic, Y, a blue soldier spawned on the flame and kept there):
  week 1 burns with the setting on, as with the patched original; unharmed with it off, as
  with the unpatched original; week 4 the same against week 4's originals. (A soldier spawned
  before the flame can attack Link and stop the lamp: timing, the same with any setting.)
- Hurricane (week 4 sanctuary, Master Sword and magic `$80` given, B held 80 frames, released,
  then held again): on, frame for frame the patched original (the spin goes on, `$10` magic a
  turn); off, frame for frame the unpatched original (one spin). Week 3 with the setting on:
  one spin.
- Message 311 injected: week 4 with the setting on shows the hurricane line; off, and in week 3
  with it on, the original.

## 5aj. Maple, green Aginah, subtitles, overworld music, and the 1/4 magic meter (2026-12-23)

The user's choices: Maple, green Aginah, subtitles and the overworld music go on the OPTIONS
page (changeable at will, saved outside the file); the 1/4 magic meter is a new-game option.
The names (FIELD MUSIC, since MUSIC: 5al; GREEN AGINAH, QUARTER MAGIC, since renamed MAGIC UPGRADE: 5ak) are ours;
the readme will explain them.

**The OPTIONS page** now has ten lines. OPTIONS takes the box's MENU title (row 8, the user's
idea from 5ai), which the page saves and puts back with the rows below it (8-22, `$3C0` bytes
at save RAM `$1800`). Labels move one column left (column 7, the fairy at 4) so GREEN AGINAH
fits:

        OPTIONS              row 8
        LANGUAGE     ENGLISH row 10
        SUBTITLES    ON      rows 12-19
        FIELD MUSIC  ON
        GRAB ITEMS   ON
        SMASH POTS   ON
        HURRICANE    OFF
        LAMP BURNS   OFF
        MAPLE        OFF
        GREEN AGINAH OFF

        BACK                 row 21

**The record** gains `MAPLE` `$10`, `AGINAH` `$20`, `NOSUBS` `$40` and `NOMUSIC` `$80`. The last
two mean "off" (the page shows ON when the bit is 0), so an invalid or older record keeps the
subtitles and the music on. Every bit of the byte is now used.

**The new-game page** gains QUARTER MAGIC (`options.MAGIC` `$10`) under EXTRA ITEMS; START
moves to row 21 (the clear covers row 22, the fairy's lower half there).

**The patches** (`tools/looks.py`, `tools/magic.py`):
- *Maple* (`patches/ast_maple.zip`, one file per week): in the underworld's loading
  (`$82:9BFC`, a `JSL` to the week's routine in `$A0`) the patch calls its routine first, which
  in the witch's hut (entrance `$20`, `$7EF3C8` = 1) sends 192 bytes of sprite tiles to VRAM
  `$5400`/`$5500`/`$5600`. Here each week's call goes to a gate (four `$82` copies, four gates)
  that, with the setting on, runs a copy of the patch's routine with its DMA source moved to
  one copy of the tiles (also the low byte its `LDA #$xx18 : STA $4301` writes into `$4302`).
- *Green Aginah* (`patches/aginah.zip`, `aginah.ips`, one byte): sprite `$16`'s OAM properties
  (`$8D:B2CD`, palette 6 to 5). A gate at `$8D:B7C1` (`LDA $B2B7,Y : STA $0E60,X`, where a sprite
  is set up) gives sprite `$16` the patch's `$4B` with the setting on. The patch's cutscene
  files (`aginah_cut1..4.ips`: the slideshows' palettes, and in week 3 19 KB of pictures) are not
  in: the slides are packed (5f), so they would need gates in the slide programs. Later, if
  wanted.
- *Subtitles* (ours): the two reads of the subtitle schedule (`$B8:80A7`, `$B8:80C9`,
  `LDA $8500,X : CMP #$9000`) get gates that give `$9000` (none) with the setting off; the first
  wraps the languages' gate there (German, Japanese), and `lang.py`'s copies of the second
  (French, Spanish, German, Japanese) check the setting themselves (`subs`).
- *No overworld music* (`patches/ast_nomus11.zip`, Real Hotdog): the overworld songs' upload
  (`$80:895F LDA #$FC : STA $00`, the low byte of its source `$9A:9EFC`) starts a byte later, so
  they don't play. A gate picks `$FD` with FIELD MUSIC off. (Replaced in 5al: MUSIC.)
- *1/4 magic meter* (`patches/ast_l3meter.zip`, weeks 2-4): the bat's "given yet?" reads the
  patch's flag `$7EF33E` for the level `$7EF37D` (`$85:DF87`), its gift raises the level by one
  and sets the flag (`$85:E059`), both also written to the file in save RAM; in week 3 the
  rescued follower (9) leaving (`$85:FCF2`) raises it too, and message 265 says so; at quarter
  the HUD's "1/2" tile (VRAM `$77B8`) becomes "1/4", also on loading in weeks 3-4 (`$82:81B0`).
  Here: gates at each site that read the file's options (the follower's also the week: weeks
  3 and 4 share that `$85` copy), copies of the patch's routines with their save RAM addresses
  (`$70:237D`, `$70:233E`) moved to ours and the tile copied, and message 265 through the text
  hook (`sword.chain_text`, now shared with the hurricane's message 311). English only: other
  languages show their own line.

**Checks:**
- Maple, Aginah and music, by warping from play (the sweep's way) to the hut (entrance `$20`)
  with `$7EF3C8` = 1 and to an entrance with sprite `$16` (`$19` in week 4, `$1F` week 1, `$00`
  week 3), then walking out: VRAM `$5400-$56FF`, sprite `$16`'s `$0E60` and `$00` at the
  overworld upload. In weeks 1, 3 and 4, setting off: the same as the unpatched original
  (`$4D`, `$FC`, the original tiles); all on: the same as the original with the three patches
  (`$4B`, `$FD`, Maple's tiles).
- Subtitles (week 4 from minute 6, 70 seconds): off, the line stays blank in all five
  languages; on, English, French and German show their six cards as before.
- 1/4 magic, the gates called from play (week 4 image, the week set as needed): option on, the
  bat's test returns the flag, its gift takes the level 0 to 1 and 1 to 2 (flag and save RAM
  written, the patch's "1/4" tile in VRAM at 2), the follower 9 in week 3 takes 1 to 2 (not in
  week 4, not another follower), the HUD gate sends the tile at 2 only; option off, the
  original instructions in every case. Message 265 injected: the patch's line in week 3 with
  the option on; otherwise the original.
- The pages: OPTIONS shows the ten lines; Right on SUBTITLES stores `43`, A on FIELD MUSIC `C3`,
  then MAPLE and GREEN AGINAH `F3`; START closes it and MENU is back. The new-game page shows
  QUARTER MAGIC and START on row 21; B goes back to the character row.
- English regression: rooms 144/144 in weeks 1-3; the week 4 lockstep and both Item Fix
  locksteps 1700/1700 as before. The exit sweeps differ only where the original hangs too
  (week 1: 038) or in the usual entries (week 3: 004, 01F, 051).

## 5ak. Our menu words and lines in every language; MAGIC UPGRADE (2026-12-23)

The user asked for the strings still in English in the other languages, and for QUARTER MAGIC
to be called MAGIC UPGRADE.

**The pages** (`tools/uitext.py`, our wording, unofficial): the file menu's OPTIONS item, the
OPTIONS page and the new-game page are drawn from per-language tables (one block per distinct
content; `newgame.lang_x` picks it with the language read routine, now made before the
new-game page by `optionspage.make_read`). The OPTIONS page draws its title, labels and ON/OFF
with the values, so a language change on the page redraws them at once; closing it redraws the
menu's OPTIONS item in the language (START and ERASE were already updated in the saved rows).
Japanese keeps the English words, like its file menu (the menu font has no kana). The menu font
gains the German patch's Ä, Ö and Ü in tiles `$3D-$3F` for every build (`lang.py` then finds
them in the font and doesn't place the patch's copies), and `-` (`$2C`, already there). Labels
take up to 14 cells now (column 6, the fairy at 3, values at 21):

| English | Spanish | French | German |
|---|---|---|---|
| OPTIONS | OPCIONES | OPTIONS | OPTIONEN |
| LANGUAGE | IDIOMA | LANGUE | SPRACHE |
| SUBTITLES | SUBTITULOS | SOUS-TITRES | UNTERTITEL |
| MUSIC (5al) | MUSICA | MUSIQUE | MUSIK |
| GRAB ITEMS | TOMAR OBJETOS | SAISIR OBJETS | ITEMS GREIFEN |
| SMASH POTS | ROMPER JARRAS | BRISER JARRES | KRÜGE BRECHEN |
| HURRICANE | GIRO HURACAN | OURAGAN | WIRBELSTURM |
| LAMP BURNS | LAMPARA QUEMA | LAMPE BRULE | LAMPE BRENNT |
| MAPLE | MAPLE | MAPLE | MAPLE |
| GREEN AGINAH | AGINAH VERDE | AGINAH VERT | GRÜNER AGINAH |
| BACK | VOLVER | RETOUR | ZURÜCK |
| MASTER QUEST | MASTER QUEST | MASTER QUEST | MASTER QUEST |
| STRONGER BOSSES | JEFES DIFICILES | BOSS PLUS FORTS | STÄRKERE BOSSE |
| TIMELESS | SIN LIMITE | SANS LIMITE | ZEITLOS |
| EXTRA ITEMS | OBJETOS EXTRA | OBJETS EXTRA | EXTRA-ITEMS |
| MAGIC UPGRADE | MEJORA DE MAGIA | MAGIE AMELIOREE | MAGIE-UPGRADE |
| START (new game) | JUGAR | JOUER | START |
| ON / OFF | SI / NO | OUI / NON | AN / AUS |

**The lines** (`lang.CHAINED_TEXT`, our wording): the hurricane spin's hint (week 4, message 311)
and the magic upgrade's reward (week 3, message 265) in Spanish, French, German and Japanese.
`sword.chain_text` records each English replacement with its check (`sword.CHAINED`, cleared by
`build_merged`); `lang.py`'s text stub runs the same check for the language's week and, when it
passes, points at our line instead of the translation's. The official Spanish 265 overflows its
first line (183 pixels), so ours breaks differently.

**Checks:**
- Messages 265 and 311 injected through the text stub in each language with the option or
  setting on and off: on gives our line (English: the patch's), off the translation's own
  (English: untouched), 20 of 20.
- Screenshots, each language: the OPTIONS page, the menu after closing it, the page after Right
  on LANGUAGE (Spanish to French: redrawn in French) and the menu after closing (JOUER, EFFACER,
  OPTIONS); the new-game page in English, Spanish, French and German.

## 5al. MUSIC: no music in play (2026-12-23)

The user asked for the music setting to turn off all music, not only the overworld's, guessing
that Real Hotdog's patch (2006) predates the restoration's indoor music; then narrowed it to the
music in play. The patch only moves the overworld songs' upload (`$80:895F`) a byte on, so the
indoor songs (the underworld bank, `$9B:8000`, loaded at the broadcast's start) still play. It
is no longer used.

**How:** every song in play is a request in `$012C`, which the NMI sends to the sound chip
(`$80:8174 STA $2140 : STA $0133`, the same in every week). That pair becomes a `JSL` to one
gate (`looks.MUSIC_NMI`, hooks in the four `$80` copies): with MUSIC off, a song (`$01-$EF`) is
stored in `$0133` as if sent but not written to the port; commands `$F0` and up (fade, volume,
bank loads) go as before, and sound effects use the other ports. The only code outside play
that writes `$012C` (`$A4:8B3E`, `$A8:8673`) writes `$00` and `$F0`. The file menu, the
results and the slideshows send their songs to the port themselves (`$A4:8378` song `$0B`,
`$A8:82A6` `$0F`, the slide programs), so they keep their music. The label is MUSIC
(MUSICA, MUSIQUE, MUSIK).

**Checks:** a saved file loaded into play in weeks 1-4 (the user's saves' copies and a week 4
save), 25 seconds each: MUSIC on, the week's song is sent (`$12`, `$07`, `$07`, `$14`) and DSP
voices 0-5 play; off, no song reaches the port, voices 0-5 stay silent, and the sound effect
voices (6, 7) still play.

## 5am. Green Aginah in the slideshows (2026-12-24)

The user asked for the rest of the Aginah patch: `aginah_cut1..4.ips`, one per week, for the
intro and ending slideshows. They change only slides: 2-3 colours of the palette in 11 slides a
week (`$D9`-`$E1`, five intro slides, and `$ED`-`$F7`, six ending slides; 44 in all, 25
distinct palettes), and in week 3 the ending slide `$ED` is redrawn (457 of its 896 tiles and
its tilemap).

**Packing** (`slides.pack`, `variants`): `looks.aginah_slides` gives the patched slides (tiles
and tilemap block) before packing. Each gets a second version: its palette stored apart
(24 palettes of `$200` bytes; the 25th is inside week 3's own tilemap block), the tilemap block
if more than the palette differs (week 3's `$ED`), and the tiles as a patch over the slide's own
uploads with their own upload lists (week 3's `$ED`: only the first half of VRAM differs). The
build-time replay checks each second version against the patched slide too. About 45 KB of the
store.

**Gates** (`looks.aginah_gates`, after packing): over each changed upload in the slide program
(`LDX #source : STX $4302 : LDA #bank`, 8 bytes; `LDX #list : JSL loader`, 7 bytes) a `JSL`
to a gate that reads GREEN AGINAH and loads the second version's source or upload list. A and
X leave as the original's. 44 slides, 46 uploads, 34 gates. With the setting off the slides
upload exactly what they did.

**Checks** (each week's image, setting off and on; at every fade-in, CGRAM, VRAM's tiles and
its tilemap compared with the original slide, or with the setting on the patched one):
- The intros, played through with no input: every slide (19-23 a week, the five changed ones
  among them) exactly as expected, in all four weeks, off and on.
- The endings, started by jumping into the slide programs (`$6D` and the others, from play or
  from a running slideshow): every slide seen has the expected palette and tilemap, off and
  on, including week 3's redrawn `$ED` (its tiles too). Tile hashes taken right after a jump
  are sometimes wrong, as often with the setting off as on and in slides whose tile uploads
  aren't gated, so they come from the jump (the hardware state it lands in), not the build;
  slides reached through the programs' own chaining after it (week 4: `$EF`, `$F5`, `$F7`)
  match completely.
- Regression (`tools/mesen/verify.sh`, the Item Fix locksteps): rooms 144/144 in weeks 1-3;
  week 4 lockstep and both Item Fix locksteps 1700/1700. The exit sweeps differ only in the usual
  entries (week 3: 004, 01F, 051; week 1: 038, where the original hangs). Some exit chunks
  ended with "the run did not finish" even with nothing else running (week 2: 3, week 3: 1,
  week 1: 4), so their entries weren't compared (merged exits compared: 68, 79, 60 of 92).

## 5an. Picture builds: one language's pictures (2026-12-24)

`build_merged.py --pictures fr|de` builds an image with French or German pictures in place of
the English ones (`tools/pictures.py`; the image is `..._fr.sfc` / `..._de.sfc`). Everything
else is as in the English image: the dialogue, menus and in-game text of every language stay
switchable on the OPTIONS page, but a fresh cartridge starts in the picture language
(`optionspage.read_stub`'s default). Spanish and Japanese change no slideshow pictures; the
Japanese title screens are `--pictures ja-conn` and `--pictures ja-darkshade` (below).

**What a picture build takes** (`pictures.Overlay.picks`, from the language's patch, per week):
- the intro and ending slideshows (every changed byte in banks `$40-$7F` except the slide
  programs: German's only change there is `JML $9CD21B` to `$9CD27B`, its move of our base's
  routine, which `lang.py` leaves out with the rest of its `$9C` changes);
- the end-of-week screens (`$B2-$B7`: the week 1-3 witch scene's text, week 4's credits and
  game-over screens), with German's change to week 4's loading code there (`$B2:810C`,
  `$B2:813B`: one upload from `$B3:8000`, `$5000` bytes, instead of two);
- the title screen's week card (`lang.DEFERRED`: `$A5`, `$A8`, `$B1`; SEMAINE 4, KAPITEL 4; French
  also translates the opening "Nintendo and St.GIGA present"); German rewrites part of the
  intro's code in `$A8` for it, taken whole.

The builder lays these bytes over each original as it reads it (`Week`), so the slide packing,
sharing and placement treat them as the week's own. At the end it checks that every byte
outside the slideshows is where its week reads it (282 KB French, 259 KB German; the
slideshows have `slides.check`).

**Japanese title screens** (`--pictures ja-conn`, `ja-darkshade`; files `..._ja-conn.sfc`,
`..._ja-darkshade.sfc`). From the kanji restore's zip (`japaTitleScreen_Conn/japa_w{N}_title.ips`,
`japaTitleScreen_Darkshade/JP_bszelda_ast{N}.ips`): every byte they change in `$A5`, `$A8`,
`$A9`, `$B0`, `$B1` (`pictures.TITLE_BANKS`), except those equal to the kanji restore itself
(the text, which `lang.py` already has). The English slideshows stay; a fresh cartridge starts
in Japanese. Two builder changes came with them:
- Conn's title is a new routine at `$A8:8690` (`0x247` bytes, `source/intro_japa.asm` in the
  zip) over the original's 9 bytes there. The code logs describe the original, and `extend`
  stops at its first `JSR` (to a subroutine with no logged return), leaving the rest decoded
  with the wrong register sizes (the `LDY #$FFFF` delay loops read as `LDY #$FF : SBC long`,
  whose "address" the builder then moved). `pictures.Overlay.mark_code` marks it as code afresh,
  walking it in a line with its own `REP`/`SEP` (`RETRACE`); the walk must end exactly at its
  end. The builder hooks and relocates it like any code (its `LDA #$00 : PHA : PLB` gets the
  per-week data bank, its closing `JML $9CC097` the moved message builder), so the byte check
  leaves those bytes out. Week 2's `$A8` has its own window, so `weekswitch` now places an intro
  stub per copy of the intro jump (`$8166`) instead of assuming 3 copies.
- Darkshade's title data runs from `$B0` into `$B1`. Week 1's `$B0` equals week 3's own copy but
  its `$B1` is its own, and the allocator put them in unrelated windows. Banks a stream crosses
  are now kept together: where one side would use an earlier week's copy and the other its own
  (or another week's), the week keeps its own of both (`allocate`). The English image is
  unchanged by this. Darkshade's data takes 5 more windows: 3 free at the end.

Checked: intros played with no input, weeks 1-4, both titles (8 runs): the title screen
(screenshots: Conn's red lightning title, Darkshade's with its © line), then every slide as in
English (22 in week 1, 19 in weeks 2-4), no mismatches.

**Green Aginah in translated slides** (`slideimg.compose`, `looks.aginah_slides(pictures=True)`).
The Aginah patch's slides are English slides recoloured (week 3's `$ED` also redrawn with new
English text). The translations recolour and redraw their slides, so the patch's palette
entries don't carry over. Instead, per slide: the patch's recolours (an English colour that
nearly always becomes one other colour; redrawn parts, such as `$ED`'s text, are not
recolours) are grouped into clusters; each cluster is found in the translated picture (the
offset, within 2 pixels or for a small cluster 24, where English and translated colours
correspond best both ways: purity 0.8 near, 0.9 far), and at least 70% of its pixels must find
their counterpart; there the counterpart colour takes the new colour (a free palette entry if
needed; a tile shared with unchanged places is copied to a free tile). German: all 44 slides
(its pictures sit one row lower than the English ones). French: 27 of 44; the other 17 (most of
the intro's Aginah scenes, which French frames differently, and week 1's later ending slides)
keep the French colours with the setting on rather than risk a misplaced recolour. Checked by
eye on side-by-side crops of all of them (English, green, translated, result).

**Space.** French and German slides share less between weeks than the English ones. The packer
now also reuses any stretch of 8 or more tiles already stored in that order by another slide
(`slides.SHARE_MIN`): fewer, longer uploads than per-tile sharing, and no slide needs more
uploads than the most an English slide needed before. The English image gains about 170 KB (219 KB
left in the slide area at the end, 8 free windows). When the slide area is full, the store goes
on in the lowest free window (`$00-$3F:8000`; the modules that take a whole window look from
the top). French: 122 KB left, 8 free windows; German: the store takes windows `$26` and `$27`,
6 left.

**Checks.**
- Intros played through with no input, weeks 1-4, English, French and German, GREEN AGINAH
  off and on (24 runs): every slide's palette, tiles and tilemap at its fade-in as expected (the
  packed slide, or its green version), no mismatches. Fade-in frames within one frame of last
  run's English ones (the same spread as between runs before).
- Title screen and week card: screenshots (CHAPTER 4, SEMAINE 4, KAPITEL 4).
- End-of-week screens: quick-end weeks played to their end, weeks 1 and 4, French and German:
  the witch scene with the translated text, week 4's credits and game-over screen (FIN DE
  PARTIE, GANON KEHRT ZURÜCK) in the screenshots.
- Found on the way, a bug of 5af: the results screen's font in weeks 1-3 (their own copy at
  `$A5:D000`) lacked the letters `lang.py` adds (German's H: "WOC E 1"; Spanish's D). They now go
  into every week's copy; German WOCHE and Spanish RESULTADOS checked on screen in week 1.
- English regression (`tools/mesen/verify.sh`, the Item Fix locksteps): rooms 144/144 in weeks
  1-3; week 4 lockstep and both Item Fix locksteps 1700/1700. Exits: week 2 no differences (68
  compared), week 1 only `038` (60 compared), week 3 `004`, `01F` and `04D`, `04F` (84 compared).
  `04D` and `04F` differ again when swept alone; the image of the previous commit also differs
  at `04D` (with yet another value) and hangs at `04F`, so they are unstable entries like `051`
  before, not from this change. Unfinished chunks as before (weeks 1 and 2).

## 5ao. MSU-1 build: Conn's SPC replacement (2026-12-24)

`build_merged.py --msu spc` (image `..._msuspc.sfc`; `tools/msu.py`) adds Conn's MSU-1 SPC
replacement (`patches/ast_msu_spc_rep.zip`; the Master Quest zip's patches are the same bytes):
where the emulator or cartridge has MSU-1, each song plays as an MSU-1 track instead of the
sound chip's (sound effects stay the sound chip's); without MSU-1 the image plays as the
English one. The MSU-1 files are named after the image (`ast_merged_w312_msuspc.msu`,
`ast_merged_w312_msuspc-N.pcm`); the track number is the game's song number, the same in every
week, so one set of tracks serves all four weeks (Conn's download names them
`bszelda_ast#-N.pcm`, per week; I couldn't check whether the weeks' sets differ).

**How.** The patch's routines sit at `$FB:F300` of each week, a slide program bank only in week 4,
so the builder writes them once in free space (from the patch's source in the zip, with long
addressing for the MSU-1 registers and RAM, since the callers' data banks differ in the merged
image) and hooks the patch's sites in every week's copy:
- the NMI's song request (`$80:8174`) through the MUSIC setting's gate (`looks.music`, its
  send path jumps to newTrack); the NMI's start (`$80:8158`) for the track start and fades;
- the songs the title and file menu send themselves (`$A8:82A6`, `$A4:8378`) and the slide
  programs' song starts the patch lists per week (7 a week, 28 in all; found in each placed
  program near the original's offset, as the packer's upload rewrite can move code a little);
- the title's two waits (`$A8:86D9`, `$A8:88F8`) as the patch has them.

`--msu` with a Japanese title screen is refused (both change `$A8`'s title code). Conn's English
dub is `--msu dub` (5ap). `tools/msu_pack.py spc IMAGE DIR...` names Conn's tracks for the image.

**Checks.** Each week booted, 45,000 frames (the intro played through, then into play by
pressing through the menus), the image against the original week with Conn's patch, both with
the same test tracks: the same tracks started in the same order (intro slide songs `$10`,
`$11`, `$05`, ..., title `$0F`, file menu `$0B`, the first song in play `$06`), within two
frames through the intro (later, the menus differ: our new-game page). Without input the
image and the patched original change between slides and title on the same frames. Without
MSU-1 files the image sends the songs to the sound chip (slide song `$10` at the same frame).
The English image is unchanged. Found on the way: a hook written as 4 bytes over a 5-byte slice
shortened the whole image; the builder now checks the image size before writing.

## 5ap. MSU-1 build: Conn's English dub (2026-12-24)

`build_merged.py --msu dub` (image `..._msudub.sfc`) lays Conn's English dub
(`patches/ast_msu.zip`, `ast_w{N}_msu1.ips`) over each week before the merge, as the picture
builds do with their pictures. On MSU-1 the broadcast's voices, the title and menu tracks and the
intro video play. Without MSU-1 files it behaves as Conn's patched weeks do.

**Files.** `tools/msu_pack.py dub IMAGE DIR...` makes the image's files from Conn's download
(any of the four weeks found in DIR): week N's track t becomes `IMAGE-{N*10+t}.pcm` (hard links,
no copy), and `IMAGE.msu` holds `ASTV`, each week's offset, then the four videos.

**How** (`tools/msu.py`, `Dub`):
- **Union.** Where the weeks' patches write into bytes that are zero in every week (and no other
  week's patch writes there), every week gets those bytes, so banks stay shareable (1,424
  bytes); in `$BE` also where the weeks' data is identical and not code.
- **Code.** The patch's code (and the logged instructions it changes) is traced afresh from its
  entries (each change, the intro's JML at `$C1:F015`, the reset at `$A4:84F0`, the IRQ at
  `$C1:F640`), so the merge relocates it like the game's own code. Each week's reset and IRQ
  handlers are set to the dub's.
- **Track numbers.** `LDA #t : STA $2004` sites become a JSL to a stub in `$A4` that adds the
  running week's base (week*10); in `$A0` and the video player the number is written in place.
- **Video.** The player's seek (`$C1:F41A`) calls a routine at `$C1:F780` that reads the `.msu`
  header and seeks to the running week's video (to 0 without the header).
- **Left out:** the patch's vector stubs (`$80:FFA6`, done by the builder) and its subtitles
  switch (`$B8:8184`): our SUBTITLES setting does that, off by default in this build. The ending
  stays the dub's (no slides with text; Conn's `enable_sublines` patch also changes `$9C` and
  `$82`, not taken).
- **Options.** MUSIC (no music in play) is hidden on the OPTIONS page and its gate isn't
  installed: the broadcast's voice track has its own music. Languages stay: other languages
  show their own text over the English voices. Timeless is built as usual (not tested with the
  dub's voice track). Conn's disable_video patch isn't offered.
- The dub's file menu code differs per week in `$A4`, so the low weeks keep their own `$A4`;
  the menu modules (new-game page, OPTIONS page, mascots, menu font) now patch every copy of
  the menu.

**Found on the way.** The video player keeps a DMA source bank in `$000A`; the builder took
`$0A` as a bank variable for the whole program and rewrote the HUD's `LDA #$C2 : STA $0A` (the
heart row's table, `$8A:E80B`) to `$42`: week 4 had no hearts. Scratch bytes `$00`-`$0F` now count
as bank variables only in the ROM bank where they were seen holding one. The intro's return to
the game (`fastrom.RETURN`) allows the dub's `STZ $2006` before its JML.

**Checks.** Each week booted, against the original week with Conn's patch, both with test
tracks and an 8 MB `.msu`:
- Without input: reset writes, the video seek (frame 301), the first track (557), the skip
  (813), the title track (903) and the attract loop the same frame for frame.
- Pressing through to play (42,000 frames): the same tracks in the same order (2, 0, 1, 2, 0,
  1, 2, 3, 4) within 4 frames, except track 4, 200 frames later (our new-game page); the hearts
  drawn in all four weeks.
- Without MSU-1 files, without input: both run the same video/title loop with the same writes.
- The `.msu` header: the seek goes to the week's offset (tested at `$00100000`).
The English and SPC replacement images are unchanged. 40 of 64 windows used.

## 5aq. Prerelease 1 (2026-12-24)

The state of 5ap is **Prerelease 1**, the first public version (`build_merged.py --version`).
For users who start from the site's downloads:
- `python3 tools/build_merged.py` with no options builds the release layout (weeks 3, 1, 2) and
  says which ROM is missing if one is.
- `tools/patchfiles.py`: the six patches read from folders (`indoors`, `mq`, `itemfix`,
  `mascots`, `timeless` (the clockhide version), `strong_bosses`) are unpacked from the site's
  zips (`indoorsf.zip`, `mqindoors.zip`, `itemfix.zip`, `ast_mascot.zip` with Terra's zip inside,
  `ast_timeless.zip`, `ast_str_boss.zip`) when the folder lacks them. Their files are the same
  bytes as the ones used so far.
- README rewritten for players (downloads, building, options, MSU-1 files); `CREDITS.md` lists
  everyone who made a patch on the site.

**Checks.** A fresh copy of the repository (tracked files only) with only the site's zips in
`patches/` builds an image byte-identical to `build/ast_merged_w312.sfc`. With an empty
`patches/` the build completes, leaving every patch out (not played).

**Name and release (same day).** The project is now **AST Combined**, like the repository, and
the images are `build/ast-combined.sfc` (`_fr`, `_de`, `_ja-conn`, `_ja-darkshade`, `_msuspc`,
`_msudub`; other week orders add `_wNNN`). The `.sweep` sidecar for `tools/mesen/verify.sh` is
written only with `--sweep`. For players, instead of four ROMs to unzip and twenty patches to
fetch one by one:
- **Release zips** (`tools/make_release.py bundle`): per system the standalone program, the 20
  patch zips the builder uses, exactly as the site has them (checked by MD5; the French and
  German readmes allow passing the archives on unchanged, not applied to a ROM), README,
  CREDITS and LICENSE; and a `-python` zip with the source instead of a program. Players add the
  site's four ROM zips as downloaded. Nothing is downloaded automatically.
- **The program** (`tools/ast_combined.py`; PyInstaller, built for Windows, macOS and Linux by
  `.github/workflows/release.yml`): finds the ROMs, also inside the site's `ast1.zip` ...
  `ast4.zip`, checks them against the Official version's MD5s (`tools/paths.py`), reports which
  patches are there, offers a menu of the seven images, builds each in a fresh process (output
  to `build/<image>.log`), and names Conn's MSU-1 files for an MSU-1 image.
- `tools/paths.py`: the bundled data (`cdl/`) and the player's folder (ROMs, `patches/`,
  `build/`) are separate, as the standalone program needs; paths no longer split on `/`
  (Windows).

**Checks.** The macOS program, unzipped from its release zip with the four ROM zips added (week
1's as downloaded from the site), built the standard and English dub images byte-identical to
the references, and reports missing ROMs clearly. The repository's English build is unchanged.
The Windows and Linux programs are only built and started in CI (no ROMs there).

## 5ar. Green Aginah in the intro slides (2026-12-25)

The user found the intro's Aginah slides wrong with GREEN AGINAH on, in all four weeks (the
endings right). The image showed exactly what `aginah_cut1..4.ips` give (the user's savestates
of week 1's `$D9`-`$DF`: CGRAM, VRAM tiles and tilemap equal to the patched slides), so the fault
is the patch's: its readme says the cutscene files are for ROMs with the intro/end patch, and
they date from 2010, before DarkShade's 2020 clean-up of the intro screens, which our ROMs have.
In the intro their palette changes land on other colours: flowers and a cliff edge (`$D9`), the
path (`$DB`), Zelda, the boy and the grass edge (`$DF`), with Aginah unchanged. Only `$E1` still
recolours just Aginah. The endings weren't redrawn and are right.

**Fix** (`looks.robe`, `AGINAH_ROBE`): `$E1`'s recolours are three colours (`36F4` to `332F`,
`2A90` to `32A7`, `29D3` to `3736`), and in every week those colours appear in five slides
(`$D9`-`$E1`, the intro's Aginah slides), only on Aginah (51 to 54 pixels each). So each slide
with them gets those three palette entries recoloured instead of the patch's palette; the
build checks that this equals the patch's own `$E1`. The ending slides keep the patch's
versions. Picture builds: the French intro slides use the same three colours, only on Aginah,
so they get the same recolour (French: green in 38 of 44 slides, was 27; still left out: week
1's endings `$EF`-`$F7` and week 4's `$EF`); German's `$D9` lacks them and goes through
`slideimg.compose` as before, now from the corrected English slide (German: all 44).

**Checks.**
- Intros played through with no input and GREEN AGINAH on, weeks 1-4, English, French and
  German (12 runs): at every fade-in, CGRAM, VRAM tiles and tilemap equal the expected slide;
  the five Aginah slides show his robe green. English with the setting off (4 runs): the
  original slides.
- Side-by-side crops of the five slides, all weeks, English, French and German, checked by eye.
- Regression (`tools/mesen/verify.sh`): rooms 144/144 in weeks 1-3, week 4 lockstep 1700/1700;
  exits differ only in the known unstable entries (week 3: `004`, `01F`, `04D`; week 1: `038`).
  The Item Fix locksteps weren't run (nothing they cover changed).

## 5as. Web patcher (2026-12-25)

The user asked for a web patcher as another way to build. Running the builder in a browser
(Pyodide) would mean a large download and minutes of building, so the page applies a patch made
in advance instead: `tools/make_release.py web` builds the seven menu images from the checkout
(4 at a time, into `build/web-images`), and for each writes a BPS patch whose source is the four
Official ROMs one after the other (weeks 1-4, each 4 MB + its 512-byte header) and whose target is
the image (`tools/bps.py`: source matches at any offset found through a 16-byte index every 8
bytes, same-offset reads, fills as target copies, the rest stored; 3 s an image). The patches
take 690 KB (standard) to 2.2 MB (French), 7.6 MB in all; `bps.apply` rebuilds each image exactly
before it's written. `web/index.html` and `web/patcher.js` (no libraries, no build step) read
the player's files (zips through `DecompressionStream`, or ROMs; any order; a ROM without its
header gets the Official header, `$80` and zeros), know the weeks by size and CRC32
(`manifest.json`), concatenate them, fetch the chosen image's patch and apply it, checking the
source, target and patch CRC32s, and offer the image as a download. Nothing is uploaded. The
MSU-1 images need Conn's files named by the program or `msu_pack.py` (a page can't rename files).

The patches hold what the builder adds (our code, the patches' data, moved bytes it couldn't
match); the ROMs' own bytes come from the player's copies. Publishing: any static host serving
`build/web` as it is (GitHub Pages once the repo is public); the patches can't be made in CI, as
CI has no ROMs.

Checked: headless Chrome against a local server, with the site's `ast1.zip`, a zip made here,
a bare `.smc`, a headerless ROM and a damaged zip: the four weeks found, the damaged file
reported, all seven images built with the right size and CRC32 (about 80 ms each). The page
itself (layout, image list) checked in a screenshot.

**Deployed** (2026-12-25) to GitHub Pages, https://cralex.github.io/ast-combined/, from the
`gh-pages` branch (`build/web` as it is, plus `.nojekyll`; one commit per deployment). Every
served file equals `build/web`'s. Checked on the live page in headless Chrome, driven over the
DevTools protocol: the file input given the site's `ast1.zip`, a zip made here, a bare `.smc`, a
headerless ROM and a damaged zip (the four weeks found, the damaged file reported), then real
mouse clicks on an image and *Build and download* for the standard, French and dub images: each
downloaded file identical to `build/`'s. Firefox (with updates off in its test profile) ran the
local harness: all seven images exact, about 0.4 s each. Not tried: Safari, Edge, drag and drop.

## 5at. Web patcher: MSU-1 files (2026-12-26)

For players without the program (asked for by an Android user with Conn's dub files), the page
has a step 4, shown when an MSU-1 image is chosen. It takes Conn's files as he names them and
does what `tools/msu_pack.py` does (`msuFiles` in `web/patcher.js`, the same rules):
- dub: the joined `.msu` (`ASTV`, the four offsets, the videos) is a Blob of the header and the
  chosen File objects, so the browser streams it from disk without loading it; the tracks get the
  `N*10+t` names in a table, each with a link that saves a renamed copy (a File Blob, not read).
- spc: week 4's tracks (else the lowest week's) keep their numbers; the `.msu` is empty.
- Files with other names are listed as not used (with Conn's `4-5a` bad-ending hint for the dub).
- A week without its video gets a warning: the seek routine (5ap) finds offset 0 and plays from
  the start of the file (header and week 1), not the slideshow. `msu_pack.py` writes 0 the same
  way; all four videos are needed.
- The file input has no `accept` filter (phones may grey out unknown types like `.pcm`).
`manifest.json`'s `msu` is now `'spc'`/`'dub'` (was true).

**Checks** (headless Chrome, the page served locally): stand-in files for all 17 dub tracks, the
`4-5a` track, four videos and a stray file; the dub's `.msu` and all 17 renamed copies, and the
SPC's 5 tracks and empty `.msu`, byte-identical to `msu_pack.py`'s. Three 300 MB videos
(week 3's missing): the 900 MB `.msu` in 1.5 s, identical, with the warning shown. The step is
hidden for the other images; the layout checked at phone width (412 px). Clicking all 17 links
at once let Chrome save only the first 9 (its burst limit); one at a time, all were saved. Not
tried: a real phone, Conn's real files.

## 5au. MSU-1 dub: the intro video fixed (2026-12-26)

A player reported the dub's video didn't display properly. Tested with Conn's real files (his
Drive's "Original SPC" set, `w1_orig.7z`-`w4_orig.7z`: per week a 358 MB `.msu` video and the
`.pcm` tracks), joined by `msu_pack.py` (a 1.43 GB `.msu`): the Prerelease 1 image showed a grid
of coloured squares where the video should be (the colours followed the video's palette),
while Conn's patched week 1 showed the St.GIGA logo and the BS-X town scenes.

**Cause.** The player (Conn's, at `$C1:F000`, placed in the image's lower half of a bank, so its
addresses move down by `$8000`) uploads its tilemap and tables with `LDX #$F286 : LDA #$C1 :
STX $0B : STA $0A : JSR $F6D8`, a routine that copies `$0A`-`$0C` to the DMA source. The builder
rewrote the bank (`$0A` is a bank variable in that bank) but not the address: the uploads read
`$C0:F286` instead of `$C0:7286`, so every 8x8 cell of the screen showed the same few tiles. The
video stream itself, the seek, the HDMA tables (`LDY #$F288 : STY $4312`, already moved by the
"slideshow DMA address" rule) and the palette were right. The earlier checks (5ap) used a
`.msu` of zeros, which can't show a picture.

**Fix** (`build_merged.patch`, "slideshow pointer"): in slideshow code, a 16-bit immediate of
`$8000` or more stored next to a bank variable (at the variable's address + 1) is moved down by
`$8000` when a slideshow bank (`$C0`+) is stored to that variable within a few instructions.
It fires 4 times a week in the dub builds (`$F0D3`, `$F0F7`, `$F11B`, `$F13F`) and nowhere else:
the standard and SPC replacement images are byte-identical; the dub image differs in those 16
bytes and the checksum.

**Checks** (Mesen, no input, Conn's real files): each week (the release image for week 1,
`--boot 2/3/4` for the others) against Conn's patched original week with the same week's files,
every frame from 600 to 900: our frames are his, one frame later (our seek is one frame later);
in weeks 3 and 4 the one-frame offset varies by a frame in places, but every frame of ours is
one of his. Contact sheets of frames 250-2500: the logo, the town scenes, the file menu, the
title, as in his.

## 5av. Prerelease 2 (2026-12-26)

The state of 5au is **Prerelease 2** (`build_merged.py --version`; tag `prerelease-2`). Changes
from Prerelease 1: the MSU-1 dub's intro video (5au) and the web patcher's MSU-1 files step
(5at). The images other than the dub are byte-identical to Prerelease 1's.

## 5aw. NPC graphics cut short in weeks 1-3 (2026-12-27)

The user found an NPC drawn wrongly in week 1 (room `$41`, reached from entrance `$02`: sprite
`$D3` in the octagonal room with four torches). Its sheet (`$8D`, 141) was right in the image
(week 1's copy at `$49:6E40`, through week 1's table at `$A7:8000`) and was read to the end,
but decompressed short: from tile 22 on, the buffer (`$7E:8400`) still held the previous room's
sheet.

**Cause.** The stream's long headers (`111ccc LL LLLLLLLL`: a length over `$FF`) lost their high
bits. The base's decompressor calls its fix-ups (`$8E:9829` `JSL $97:9000`), which run
`LDA $CD : AND #3 : XBA`, so the length's high bits wait in B (the high byte of A, 8-bit A).
The French glyph fix-up (5af, `glyph_fix`) put a language gate in that routine after the
`XBA`: `PHP : PHA : SEP #$20 : JSL read ... PLA : PLP`. The language reader started with
`REP #$20 : LDA #$0000`, and the gate's 8-bit `PHA`/`PLA` saved only the low byte, so B came back
`0`. Week 4's sheets and the sheets shared with it are stored by `gfxsheets.store` (no long
headers), so only a low week's own sheets with long runs were cut short: 12 sheets
(week 1: `$19`, `$8D`, `$C7`, `$D5`; week 2: `$8F`, `$91`, `$C7`, `$D5`; week 3: `$8B`, `$9F`,
`$C7`, `$D6`). It was in both prereleases.

**Fix** (`options.reader`): the three read routines (`options.read_stub`,
`optionspage.read_stub` for the language, `optionspage.settings_stub`) keep the caller's B when
called with 8-bit A. With 16-bit A, the high byte is still `0`, as their callers expect. So
every gate that saves only A's low byte (lang, Item Fix, Maple, the sword grab, magic, the sheet
gates) now puts back all of A, as the code after it expects. The callers that use A in 16-bit
after a read mask it first (`newgame`, `optionspage`) or load it again.

**Checks.**
- Week 1, entrance `$02` into room `$41` from the user's save: the OBJ tiles `$100-$1FF` and the
  decompressed sheet are the original's, byte for byte. The rest of VRAM differs only in Link's
  tiles (the file plays LINK) and the HUD.
**Also found: no heads in the MSU-1 dub's menus.** Checking the eight characters in every image
of the menu showed the dub's new-game menu and file menu without the heads and the `◄ ►`
arrows. `mascots.install` put the tile upload (`JSL` at the `$A4:8336` screen setup) in the one
copy whose `LDA #$18A4` names bank `$A4`; the dub's weeks 1-3 run their own copies of `$A4`
(windows `$15` and `$26`), whose `LDA` names their window, so in those weeks the tiles were
never uploaded. The pattern now takes any bank and every copy (also for `$A6`'s setup, one
copy in every image). Only the dub changes (4 bytes in each of the two copies, and the
checksum); the other six images are byte-identical with and without this change.

- All seven images of the menu: `mascotcheck`'s checks (each of the eight characters: the file's
  `$001C`, the sheet bank and its sheet, the body palette in play), plus screenshots of the
  new-game menu and the file menu after a reset (the head icon): all 56 pass, and every head
  and both arrows show in every image (the dub after the fix above; its test run presses START
  through the intro video, mode `$08`). The continue screen (`$A6`) was again not reached.
- Full regression after Prerelease 3 (`tools/mesen/verify.sh`, the release build): week 4
  lockstep 1700/1700; rooms 144/144 in weeks 1, 2 and 3. Exits: every entrance that finishes
  in both matches except the known unstable third value (week 1 `003`; week 2 `004`, `00B`;
  week 3 `004`, `00B`, `01F`). Week 3 `$4D`/`$4F` hang in both, as before. Week 1 from `$38` and
  week 2 from `$41` hang in the original with these saves, so the merged image ran out of time
  on those chunks (no comparison there). The sweep saves are copies of the user's saves of the
  original weeks (the earlier copies in the scratchpad were lost to a cleanup).

## 5ax. Prerelease 3 (2026-12-28)

The state of 5aw is **Prerelease 3** (`build_merged.py --version`; tag `prerelease-3`). Changes
from Prerelease 2: the low weeks' sprite sheets with long runs (5aw) in every image, and the
dub's menu heads (5aw). MSU-1 files made for Prerelease 2 (`msu_pack.py` or the web patcher)
work unchanged.

## 5ay. MSU-1 dub: hang on the game's IRQ (2026-12-28)

A player of the Prerelease 3 dub reported a crash in week 2 at the clock's 2:29 (the HUD shows
week:minute, so minute `$1D`), every time; the user couldn't reproduce it outdoors at that
minute.

**Cause** (Conn's patch, made worse by the merge). Each week's IRQ handler is the dub's
(`$C1:F640`, set by the builder as in his patch): `LDA $7FFFD4 : CMP #$02 : BEQ video : JML
$80835D` (the game's handler). It sets no register size. In play the game raises IRQs in two
places: the HUD split (`$0128`, V-IRQ at line `$38`, from `$8C:DD8A`) and the IRQ thread of
the dungeon module's step `$B0` = 10 (`$82:9949`: `INC $012A`, the `$9E:CAE9` sequence). An IRQ
landing in code with 16-bit A reads `CMP #$02` as three bytes and runs on into `ORA $5C : EOR
$8083,X : RTI` without reading `$4211`, so the IRQ fires again at once: the game hangs (the
MSU-1 track plays on). With 8-bit A it changes A before the game's handler saves it. Where the
IRQ lands depends on timing; in Conn's own weeks it happens to land in 8-bit code in the test
below, in the merged image (more code per frame) it doesn't.

**Fix** (`msu.irq_routine`, written over the patch's handler in every week, 29 of its 30
bytes): `PHP : SEP #$20 : PHA`, the same test, then `PLA : PLP : JML` the game's handler, or on
the video's path its `STA $0012` and `LDA $4211`, then `PLA : PLP : RTI` (the patch's path
ended in `JML $8083A3`, an RTI). P and A are kept in both paths.

**Checks.**
- IRQ test (Mesen, the week 2 sweep save, no MSU-1 files): in play, `$0128` held set (the
  game's own HUD split IRQ every frame), main-loop frames counted over 1200 video frames.
  Prerelease 3's dub: the main loop stops after 100-199 (hung). Fixed dub: 1100+. Standard
  image: 1200. Conn's patched week 2: 1100+.
- Exit sweep of week 2 with the clock set to minute 29 after each warp (fixed dub image against
  Conn's patched week 2): 92 of 92 entrances identical, none hung. (The room sweep at that
  minute ran out of time in both images and wasn't compared.)
- The intro video with Conn's real files: frames 300-700 identical to Prerelease 3's frame for
  frame, the same 17 MSU-1 writes; sampled every 5 frames to 2500, the fixed image differs from
  Prerelease 3 about as much as Prerelease 3 differs from itself between two runs (the video's
  timing varies by a frame).
- The standard, SPC replacement and French images are byte-identical; the dub image differs in
  the four handlers (120 bytes) and the checksum.

## 5az. Black screen before the results (2026-12-28)

From the user's quick-build savestates at the witch at the end of each week: moments after the
ending, the screen showed garbage for about a quarter of a second before the results screen.

**Cause** (the original game's). The continue/results screen (`$A6:8000`) uploads its font and
palette with the screen off, then fades in (brightness 0 to 15 over 15 frames, `$A6:837D`)
before it builds its tilemap (`$7F0000`, built at the end of the fade and copied to VRAM `$0000`
every frame from then on). During the fade BG1, its only layer, shows the tilemap the game left
in VRAM drawn with the new font.

**Fix** (`weekswitch.results_blank`, in every image): the 5 NOPs after the wait for vblank
before the fade become a JSL to a stub that fills BG1's tilemap (VRAM `$0000`, 32x32) with
`$0000` by a fixed-source DMA, while the screen is still off. Tile 0 of the font is empty and
colour 0 black, so the fade shows a black screen and the results appear when their tilemap is
first copied, as before.

**Checks** (the user's four savestates, quick build, 1500 frames each, a screenshot every 2
frames): every frame of the fade is black in all four weeks; before the fix they showed the
garbage. The other frames are the same as before, apart from the witch's animation in week 4,
which also differs between two runs of the unchanged image. The final results screens are
identical.

## 5ba. Prerelease 4 (2026-12-28)

The state of 5az is **Prerelease 4** (`build_merged.py --version`; tag `prerelease-4`). Changes
from Prerelease 3: the dub's IRQ handler (5ay) and the black screen before the results (5az).
MSU-1 files made for Prerelease 2 or 3 work unchanged.

## 5bb. MSU-1 dub: silent broadcast after the day select (2026-12-28)

From play testing with Conn's real files: the intro video played, but there was no broadcast
audio (the user's savestate: week 1, minute 10, MSU-1 track 14 selected, paused, at its first
sample).

**Cause.** The dub patch's file menu setup (`$A4:826A`, `JSR $8C00` : `JSR $8BD0`) puts the clock
at minute 5 with 384 frames left (`$7EF4FF` and `$7FFFFF` = 5, `$7FFFFA` = `$0180`). The menu's
START action (`$A4:8B00`) selects the week's broadcast track (week*10+4) and leaves it paused
(`$A4:8B70`), and the minute check (`$xx:F934`) starts it on the tick to minute 6
(`LDA #1 : STA $2007`), 6.4 seconds into play. A restart that the day select asks for (another
week, or a new game outside week 1; 5n-5p) skips the menu and runs the START action at once
(`weekswitch.entry_stub`), with the clock where the skipped intro left it: minute 6, about 1,050
frames left. The tick to minute 6 never came, so the track stayed paused for the hour. A plain
boot and the move to the next week at a week's end go through the menu and were not affected.

**Fix** (`weekswitch.entry_stub`): where a file menu copy holds the dub's clock setup
(`MENU_CLOCK`, found in its bank), the restart sets the clock the same way before the START
action. The other images have no such setup: they are byte-identical to before.

**Checks** (dub image with Conn's real files, from power-on with the user's save):
- Day select to week 1 with the Prerelease 4 image: reproduced (track 14 paused at its start
  through minute 8).
- With the fix, day select to weeks 2, 3 and 4 (the three file menu copies): the file loads at
  minute 5 with 384 frames left, the tick to minute 6 comes 383 frames later, the dub writes
  `$2007` = 1 and the track plays (44.1 kHz, about 2,940 bytes a frame).
- From the title, skipping the intro video and watching it to the end: as before (week 2 track
  24 from the minute-6 tick).
- The standard, SPC replacement, French, German, both Japanese and the quick build: identical to
  their Prerelease 4 builds.

## 5bc. Prerelease 5 (2026-12-28)

The state of 5bb is **Prerelease 5** (`build_merged.py --version`; tag `prerelease-5`). Changes
from Prerelease 4: the dub's broadcast after the day select (5bb). MSU-1 files made for
Prerelease 2 to 4 work unchanged.

## 5bd. Black lines at the top of the screen on pausing (2026-12-29)

Play testing: a black flash at the top of the screen sometimes, for example on pressing START to
pause, in every image; the originals do it too, less.

**Cause.** The NMI's uploads run past the end of vblank on some frames, so the screen is still
forced blank when the first lines are drawn. On the pause frame the NMI does its usual uploads
(Link's graphics, the 1 KB at `$7EAE80`, the HUD strip `$7EC780`, 398 bytes, while `$16` is set,
the OAM) and also the job in `$17` (set by the game for one frame, cleared by the NMI; job 1,
`$80:8E76`, is the pause menu's BG3 tilemap, 2 KB from `$001000` to VRAM `$6800`). Measured in
Mesen (the scanline of the NMI's last `$2100` write, which turns the screen back on):
- the original week 1 (the user's save): line 252 on a normal frame, line 3 on the pause frame
  (2-3 black lines);
- Prerelease 5 (standard image, and the dub from the user's savestate): line 256-257 on a
  normal frame, line 7 on the pause frame (6 black lines; screenshots: 3 frames with 6 black
  rows). The extra 4 lines are the Timeless HUD hook (`hud.py`, which replaces the HUD upload
  in every image): it checks the options record in save RAM on every frame.

**Fix** (`hud.py`, in every image): the hook delays the HUD upload by one frame when a job is
due in `$17`, but never on two frames running (a flag in `$437F`, a spare read/write byte of DMA
channel 7 that no week uses). `$16` stays set while the HUD is shown (the NMI doesn't clear it;
the pause setup at `$80:E1E0` does), so the HUD goes up on the next frame; it shows the same
buffer one frame later.

**Checks:**
- Pause frame after the fix: standard image (booted with the user's save, paused at minute 6)
  line 261; dub (the user's savestate, week 1 minute 18) line 0 (not displayed). The frames
  after it are unchanged.
- Screenshots of every frame from 20 to 140 of the user's savestate with a pause: before the
  fix frames 44-46 have 6 black rows at the top; after it none, and every other frame is
  pixel-identical.
- Full regression (`tools/mesen/verify.sh`, the release build): week 4 lockstep 1700/1700;
  rooms 144/144 in weeks 1, 2 and 3. Exits: the entrances that finish in both match except the
  third value, which varies between runs (week 1 `002`; week 2 `004`; week 3 `004`, `00B`,
  `01F`); week 1 `$38` and week 3 `$4D`/`$4F` hang in both, as before.
- Reset after loading the user's savestate, then the file (reported as a change: the day
  starts over at 1:05 with Link in bed): the Prerelease 4, 5 and new dub images do the same,
  frame for frame. It is Conn's dub patch: with the save from that state, the original week 1
  and the standard image continue at the saved minute (6) with Link standing in the house; the
  original week 1 with `ast_w1_msu1.ips` and the dub image start at minute 5, 384 frames left
  (his file menu's clock setup, 5bb), with the wake-up scene. His narration is one track per
  week from minute 6 and MSU-1 audio can't start mid-track, so that is kept (the user's
  decision) and documented in the README.

## 5be. Prerelease 6 (2026-12-29)

The state of 5bd is **Prerelease 6** (`build_merged.py --version`; tag `prerelease-6`). Changes
from Prerelease 5: the black lines at the top of the screen on pausing (5bd), in every image,
and the README's note on the dub starting the day over when a file is loaded. MSU-1 files made
for Prerelease 2 to 5 work unchanged.

## 5. Next steps

1. **More sharing: decided against for now (2026-12-18).** 43 of 64 windows leaves room for the
   planned features (Master Quest rooms, mascots, in-game text). Each of these banks would
   free one window:
   - Week 3's `$9C`: week 4 rewrote a routine there, and it is entered from the slideshow banks.
   - Week 2 on week 1's `$80`: it holds the interrupt handlers and each week's own switch code,
     and the builder assumes every low week keeps its own.
   - Week 2 on week 1's `$A0`: the broadcast event code, rewritten per week; no safe hook
     ranges.
   - Week 2 on week 1's `$82`: the overworld engine's per-week tables into the week's own
     overworld data. Overworld option 2 would make it shareable without extra work.
   - `$89`, `$97`, `$9B`: many hooks, with a risk of slowdown.
2. **FastROM: done for now (decided 2026-12-19).** `$9B`, `$89`, `$8C` and `$8F` still run slow
   (8-11% of each low week's code), probably too little to notice.
3. **Features (next):** Master Quest and stronger bosses per file are done (sections 5ab,
   5ac); Timeless is done (5ad: the loop and the hidden clock); Item Fix is done (5ae); translations
   are under way (5af: Spanish, French, German and Japanese done); cancel flute transport is
   always on (5ag); the sword grabs items and smashes pots, the hurricane spin and lamp burns
   enemies, Maple, green Aginah, subtitles and the music in play (5al), cartridge settings on the
   OPTIONS page (5ah, 5ai, 5aj; green Aginah also in the slideshows, 5am); the 1/4 magic meter a new-game option (5aj, MAGIC UPGRADE since 5ak); our menu words
   and lines in every language (5ak); French and German picture builds, the Japanese title screens (5an); an MSU-1 build with Conn's
   SPC replacement (5ao) or his English dub (5ap). Mascots:
   done (section 5aa). More save slots: dropped (decided 2026-12-19). The week switch keeps
   its state for one file (the marker, FAR, REQ and the autosave), so more slots would mean
   reworking it.

## 6. Design decisions for later

- **Week progression (decided 2026-12-10): automatic, no boot menu.** A new game starts in
  week 1. Loading a file runs the week it's on. When a week ends, the file is marked finished
  with that week and the game restarts into the next week with that file. The engine already
  handles a save from an earlier week: on loading (`$8C:E7D3`–`$E7E7` in week 4) it compares
  the save's week and two other identifiers with the running week, and if they differ it runs
  a "new week" path that resets per-week state and keeps progress. A hidden chapter select
  (a button combination on the file screen) lets a file replay any week it has reached,
  because weeks are timed and some things can be missed. Both are built (sections 5n-5p):
  the select is held Select + START on the file menu, labelled DAY. Weeks end only when the clock runs out (dying returns to the
  week's start), and the ending then plays as usual; week 4 also has a failure ending if the
  final boss isn't beaten.
- **More save slots (dropped 2026-12-19, see section 5).** AST keeps one file (one `$500`-byte block, plus what looks like a
  backup area) in 8 KB of save RAM, which in ALttP holds three. Two or three slots would fit;
  the work is in the file screen. Slot 1 must stay compatible with existing saves. After the
  merge works.
- **Slideshow character.** Some slides are nearly the same each week except for which of the
  two player characters (boy or girl) appears. The merged ROM could pick boy or girl slides at
  random each time.
- **End-of-week witch scene.** Done (section 5o): the message is now "There's still a long
  way to go. / Come back soon! Heeheehee." An earlier note said some old text showed through
  under the English; screenshots of weeks 1 and 2 (old and new text) show none.
