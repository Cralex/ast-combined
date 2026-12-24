# Optional patches: survey (2026-12-10)

Every current (non-obsolete) patch from the site's download page, measured against the
Official ROMs (`bszelda_astN.smc`). "Differs" counts bytes the patch changes; "code" counts
changed bytes the code/data logs saw run as code. Patches stay inputs to the build tool, like
the ROMs: none are shipped.

## Already in the Official ROMs

These change nothing when applied to the Official ROMs. The Official set already includes them:

| Patch | Weeks |
|---|---|
| Native bug fixes: cane, cape, glove, Kholdstare shell, Mothula | 3, 4 (the weeks they're for) |
| Castle staircase sound fix | 3, 4 (weeks 1 and 2 still lack it: 39 bytes) |

## Small gameplay and cosmetic patches

| Patch | Weeks | Differs per week | Where | Notes |
|---|---|---|---|---|
| Cancel flute transport | 1–4 (one file per week) | ~200 | `$86` (new code in free space), `$8A` (hook) | The French translation already contains it. Always on in the merged image (merge-plan 5ag) |
| Grab items with sword | all (one file) | 121 | `$86` | A cartridge setting in the merged image (merge-plan 5ah) |
| Lamp burns enemies | all | 14 | `$88` | A cartridge setting in the merged image (merge-plan 5ai) |
| Pot smashing (L2+ sword) | all | 112 | `$9D`, `$81` | A cartridge setting in the merged image (merge-plan 5ah) |
| Stronger bosses | 1–4 | 2–47 | `$8D`, `$86`, `$A0` | Week 2 needs the music patch |
| Maple (witch's assistant) | 1–4 | 372 | `$8D`, `$82` | A cartridge setting in the merged image (merge-plan 5aj) |
| Green Aginah | all, plus a cutscene file per week | 1 (+ up to 19 KB of slideshow pictures for cutscene 3) | `$8D`; slideshow banks | A cartridge setting in the merged image (GREEN AGINAH), in play and in the slideshows (merge-plan 5aj, 5am) |
| 1/4 magic meter | 2–4 | 31–265 | `$A2`, `$BC` (text), `$85` | A new-game option in the merged image, MAGIC UPGRADE (merge-plan 5aj, 5ak) |
| Hurricane spin | 4 | 263 | `$A4`, `$87`, `$BC` (text) | A cartridge setting in the merged image, week 4 only (merge-plan 5ai) |
| Item fix (shovel, cape, Book of Mudora, boomerang) | 3, 4 (Official and MQ versions for week 4) | 116 / ~4,000 | `$AA`, `$AB` (chests in rooms), `$BC` (text), `$8A`, `$89` | Changes room data, so it needs its own MQ variant (which exists) |
| Timeless (clock hidden, or last minute loops) | 1–4 | 50–300 | `$8A`, `$80`, `$A0` (HUD and timer code) | |
| No overworld music | all | 1 | `$80` | Not used: it predates the restored indoor music. The merged image's MUSIC setting turns off all music in play its own way (merge-plan 5al) |
| Developer debug start | all | 1 | `$9F` | |

## Mascot patches (Link with Impa, Malon or Saria)

One file for all weeks, about 8.4 KB changed: the player graphics (`$90`, `$98`), and code and
palettes in `$A4`/`$A6` (Saria also changes 18 bytes in `$9B`). The three variants overlap in
7,950 bytes, so they are alternatives.

**As a new-file option:** about 25 KB for all three variants, plus hooks where the graphics and
palettes load, chosen by a byte in the save file (like the dungeon set).

## Translations

| Language | Differs per week | What it covers | MQ version |
|---|---|---|---|
| Spanish | ~36 KB | Dialogue only (`$BC`, `$A3`, font in `$95`/`$96`) | No |
| Japanese restoration | ~37–44 KB (73–80 KB with a title screen) | Dialogue, font, menus | No |
| German v2 | 540–650 KB | Dialogue, menus, subtitles, **and the slideshow pictures** | No |
| French | 600–790 KB | Same as German, also the end-of-week screen | Yes |

- **As built (merge-plan 5af, 5an):** every language's dialogue, menus and in-game text are in
  every image, switchable on the OPTIONS page; one language's pictures (French or German
  slideshows, end-of-week screens and title card) are a build option, `--pictures fr|de`; the
  Japanese title screens likewise, `--pictures ja-conn|ja-darkshade`.
- **At build time, every language fits.** A translation replaces the English in place, so it
  needs no extra space. The build tool would patch each week's ROM with the chosen language
  before merging.
- **Several languages selectable in the game would not fit**, because German and French
  translate every slideshow picture. Only the text-only translations (Spanish, Japanese, about
  40 KB per week each) could be added as in-game choices.
- **Master Quest with a translation.** The language patches were made on the Official dungeon
  ROMs, and German also includes the item fix. Applied whole to MQ rooms, they would put back
  some Official room bytes (German overlaps MQ in 1,085 bytes in week 4). Because the build
  tool combines the pieces itself, it can take each patch's text and pictures and leave the
  room data to the chosen dungeon set. That makes every language work with both sets.
- **What MQ adds to a translation** is small. French Official and French MQ differ by 290–1,640
  bytes per week, mostly room data that matches the MQ patch, plus about 280 bytes elsewhere
  (`$86`, `$8A`, `$A5`, `$B1`). For languages without an MQ version, those few strings need
  checking.

## MSU-1

| Patch | Weeks | Differs per week | Where | Notes |
|---|---|---|---|---|
| MSU-1 SPC replacement (Conn; Official and MQ zips, same bytes) | 1–4 | ~500 (code at `$FB:F300`) | `$80` (NMI), `$A4`, `$A8`, slide programs | A build option in the merged image, `--msu spc` (merge-plan 5ao) |
| MSU-1 English dub (Conn) | 1–4 | 2.5–3.8 KB | `$80`, `$82`, `$9C`, `$A0`, `$A4`, `$A6`, `$A8`, `$B8`, `$BC` (text), `$BE`, an intro video player in `$C1:F000` | A build option, `--msu dub` (merge-plan 5ap); files named with `tools/msu_pack.py dub` |

## Conflicts

Measured in week 4 (bytes both patches change to different values):

- **Translations vs patches that add English text** (item fix, hurricane spin, 1/4 magic
  meter): 33–1,032 bytes each, all in the text bank. Each needs its text translated or
  re-inserted per language.
- **Translations vs timeless and mascots:** 12–54 bytes each (HUD and menu tiles).
- **Translations with each other:** they overlap almost everywhere, so only one at a time.
- **Mascot variants with each other:** alternatives (see above).
- Everything else is independent.
