# Credits

AST Combined stands entirely on the work of the people who restored, translated and patched
*BS Zelda no Densetsu: Kodai no Sekiban* over more than twenty years. Everyone who made a patch
offered on the patch page of [bszelda.zeldalegends.net](http://bszelda.zeldalegends.net/sekibanfiles.shtml)
is listed below, whether or not this project uses that patch. Names are spelled as the site and
the patches' readmes spell them. Some people appear under more than one spelling (Con / Conn,
SmashManiac / Smash Maniac, DarkShade / Darkshade); they are listed as the source wrote them.

If you were left out, or your name is wrong, please open an issue.

## The game

*BS Zelda no Densetsu: Kodai no Sekiban* (The Legend of Zelda: Ancient Stone Tablets) was made by
Nintendo and broadcast over St.GIGA's Satellaview service in 1997. Its music is by Koji Kondo.

## Patches this project builds on

### The Official version ROMs

The builder starts from the site's four "Official version" ROMs. These already contain the
patches below.

| Patch | By |
|---|---|
| Base patch (overworld map, sound, overworld music, indoor items) | Roto, Dreamer_Nom |
| Official Indoor patch (dungeons, caves and houses as broadcast) | Euclid, Duke Serkol |
| Upgrade patch: ALttP music | Con, Vehiek, Duke Serkol, SmashManiac |
| Upgrade patch: SRAM fix for other emulators | Litude |
| Upgrade patch: minute save, keeping the shield after week 4, week 4 level 8 boss fix | Con |
| Upgrade patch: gender and results menus | Con, Mottzilla |
| Upgrade patch: title and end screens | Con, Duke Serkol, Mottzilla, DaMarsMan, and others |
| Upgrade patch: week 4 protagonist sprite fix | Euclid, Real Hotdog, eddzzz |
| Upgrade patch: real hardware fix | d4s |
| Upgrade patch: random mole | Vehiek, Con |
| English translation | David, Euclid, Duke Serkol, Beno |
| English translation: translated BigBag | MadHatter, Con |
| English translation: flute map signs | MadHatter |
| Sublines patch (broadcast subtitles) | Con, Smash Maniac, Duke Serkol; the readme also thanks SmashManiac (`lines.exe`), Duke Serkol (the text files), MadHatter (play testing and corrections), GlitterBerry (the first translation of the videos) and all the play testers |
| Intro/end patch (intro and ending from the broadcast) | Con (2009); real hardware compatibility by Master of Puppets (2012); intro screens cleaned up by DarkShade (2020). From the site's news, as the patch page doesn't credit it. |
| Native bug fixes | MoN, Con |

### Patches read by the builder

| Patch | By | In AST Combined |
|---|---|---|
| Master Quest Indoor patch | Duke Serkol, Euclid | MASTER QUEST, a new-game option |
| Stronger boss patch | Con | STRONGER BOSSES, a new-game option |
| Timeless patch (clockhide version) | Con, JamesBond007 | TIMELESS, a new-game option |
| Item fix | Con, Duke Serkol | EXTRA ITEMS, a new-game option |
| 1/4 Magic Meter patch | Con | MAGIC UPGRADE, a new-game option |
| Mascott patch (Link and Impa, Malon, Saria; Terra) | Con, Tre | Eight characters on the new-game menu |
| grab items with sword patch | Con | OPTIONS page |
| Pot Smashing patch | Con | OPTIONS page |
| Hurricane Spin patch | Con | OPTIONS page |
| Lamp burns enemies | Con (Conn) | OPTIONS page |
| Maple patch | Con | OPTIONS page |
| Aginah patch | Con | OPTIONS page, and in the slideshows |
| cancel flute transport patch | Con | Always on |
| German Translation v2.0 | RedScorpion, Con; script translated by RedScorpion's crew at snesfreaks.com; spelling fixes thanks to KillBill_158 | LANGUAGE (OPTIONS page); German picture build |
| French Translation | blyn (Blyn): hack and subtitles; Happexamendios: original script translation; Blyn, Ours1011, Manu-Rid: proofreading; Spiral, Exocil, Ours1011, Manu-Rid, Tomdomix, Blyn: testing | LANGUAGE; French picture build |
| Spanish Translation | Dervour Traducciones | LANGUAGE |
| Japanese Restoration | Conn (Con); intro and title screens by Duke Serkol and DarkShade | LANGUAGE |
| Japanese Restoration title screens | DarkShade, Con, Beerad, Mottzilla (two versions: Conn's and Darkshade's) | Japanese title builds |
| MSU-1 SPC Replacement patch | Conn; themes (ALBW / Parallel Worlds interpretation) by Quertymodo | `--msu spc` build |
| MSU-1 English Dub patch | Conn; audio by Conn, Trovsky and Scratcher, based on work by DJ Emergency and FirebrandX | `--msu dub` build |

The MSU-1 readmes also thank mwreichelt (the template that enabled sd2snes support),
Ikari_01 (coding support), and byuu, TheRetromancer, EmuandCo, qwertmode and SePH (tips, play
testing and debugging). The French readme thanks 4ph for sharing information on the game, and
Euclid, Con and everyone who worked on the restoration. The German v1 readme thanks Con, and
D4s, Svambo, mi213, scorp.ius, stormfather, klappi, Moi-Même, treasurecollector and
TheRzarector, among others.

## Other patches on the site

Not used by AST Combined, but part of the same restoration effort.

| Patch | By |
|---|---|
| Master Quest version ROMs and their SPC Replacement MSU-1 patch | the patches above; MSU-1 by Conn, themes by Quertymodo |
| Title Screen Upgrade patch | DarkShade |
| Master Quest Title Screen | Con, Beerad, Mottzilla (design by Beerad) |
| Developer Debug | discovered by Dreamer Nom |
| no bgm patch | Real Hotdog (the MUSIC setting does the same for every song in play) |
| Former Indoor patch | Duke Serkol, Euclid |
| gender patches | Dreamer Nom |
| Floors Patch | David |
| Sound FX Patch | Dreamer Nom |
| Overworld Patch | Roto |
| Hero's Hat Patch | Okibi |

## Research, media and tools from the site

- Kiddo Cabusses: uploaded the full broadcast playthrough videos that made the exact indoors
  possible, and shared the *Sound and Drama* music.
- DeGamer (DVD conversion) and Cent208 (sending it): the *Zelda no Video* clip.
- Euclid: ASTDE, the AST editor.
- Dreamer Nom: technical notes, music notes and the graphics decoder.
- Okibi: research notes.
- The site and its maintainers, for hosting all of this for so long.

## Tools used to make AST Combined

- [Mesen2](https://github.com/SourMesen/Mesen2) by Sour: every test, the code/data logs the
  builder relies on, and its Lua scripting.
- [jpdasm](https://github.com/spannerisms/jpdasm) by spannerisms: the ALttP Japanese 1.0
  disassembly, for labels and understanding the engine.
- [zelda3](https://github.com/snesrev/zelda3) by snesrev: a C reimplementation of ALttP, used as
  a reference.

## AST Combined

- **Cralex**: the idea, project lead, the feature list and every design decision, play
  testing.
- **Claude** (Anthropic's AI model, working in Claude Code): wrote the builder and all the other
  tools in `tools/`, the emulator test scripts, the analysis and the documentation, including
  this file, under Cralex's direction. Claude also ran the automated emulator checks the
  documentation describes. Because the code is machine-written, please report anything that
  behaves differently from the original weeks.
