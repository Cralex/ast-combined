-- Visit every dungeon entrance from a save and record what each one shows. Mesen2 --testRunner.
-- Placeholders: __FIRST__/__LAST__ entrance range, __WAIT__ frames to wait after each warp,
-- __LO__/__HI__ CPU bank range whose readers are traced (offsets $8000-$FFFF and the $00-$3F
-- mirrors). Starts from the save in Saves/<rom>.srm (copy one there first).
--
-- Once play has run for 60 frames, the script saves the emulator state. For each entrance it
-- restores that state and enters the entrance the way the overworld door code does ($9B:B837
-- in week 4): $010E = entrance, $010C = $02 (dungeon load), mode $10 = $0B (iris close).
--
-- Output (Saves/<rom>.srm):
--   $0000      result count n (2 bytes); $000C "SWP1" marks a finished run
--   $0010 + 8i entrance or room (low byte), mode ($FF: hung), room ($A0, 2 bytes),
--              overworld screen ($8A), screen hash (3)
--   $0008      times the data bank at the dispatcher was not the dispatcher's own bank (2 bytes),
--              $000A the entrance or room where it first happened (a week 4 routine run by a
--              low-bank week can leave week 4's bank there, e.g. $80:8451 PHK : PLB)
--   $1000      reader count m, then 6-byte entries: reader PC (3), bank (1), lowest offset (2)
local FIRST, LAST, WAIT, LO, HI = __FIRST__, __LAST__, __WAIT__, __LO__, __HI__
-- ROOMS >= 0: sweep room numbers FIRST..LAST instead of entrances. Each one enters entrance ROOMS
-- and replaces the room number right after the loader stores it ($82:D008 STA $A0, all weeks).
local ROOMS = __ROOMS__
-- MIRROR: instead of LO..HI, trace every instruction run and every byte read through the
-- $00-$3F:8000-FFFF mirror of the main game (the true bank is recorded, so $2A stays $2A).
local MIRROR = __MIRROR__
-- EXIT: after each warp, hold Down until Link walks back out, wait for the overworld to settle,
-- and record the area, the sprite types loaded and the background tilemaps instead of the
-- screen: a check of the full overworld load that follows a dungeon exit.
local EXIT = __EXIT__
-- MAP: record a hash of the decoded room map ($7E:2000-$5FFF, written by the room loader)
-- instead of the screen: unlike the screen, it doesn't depend on where enemies happen to be.
local MAP = __MAP__
-- SPRITES: record a hash of the sorted sprite types loaded ($0E20,X where $0DD0,X ~= 0) and, in
-- the overworld column, how many there are.
local SPRITES = __SPRITES__
-- PRESS: hold a button for 4 game frames, a given number of frames after each warp
-- (e.g. "x:150" opens the map once the room has loaded); empty for none.
local PRESS_BTN, PRESS_AT = ("__PRESS__"):match("(%a+):(%d+)")
PRESS_AT = tonumber(PRESS_AT)
-- Where the game's mode dispatcher and the room loader's STA $A0 are: $80:8136 and $82:D00A in
-- the original weeks; a week running from the low banks of a merged image has them at $00/$02.
local DISPATCH, ROOMHOOK = __DISPATCH__, __ROOMHOOK__
local wram, sram = emu.memType.snesWorkRam, emu.memType.snesSaveRam

local started = false
local function clear() for a = 0, 0x1FFFF do emu.write(a, 0, wram) end end
emu.addEventCallback(function() clear(); started = true end, emu.eventType.reset)
local kicked = false
emu.addEventCallback(function()
  if not kicked then kicked = true; clear(); emu.reset() end
end, emu.eventType.endFrame)

-- readers of the traced banks
local seen, order = {}, {}
local function onread(addr)
  if not started then return end
  local s = emu.getState()
  local pc = (s["cpu.k"] << 16) | s["cpu.pc"]
  if MIRROR then pc = pc & 0xFFFF00 end   -- per 256-byte page of code, to keep the list short
  local bank = MIRROR and (addr >> 16) or ((addr >> 16) | 0x80)
  local key = pc * 256 + bank
  local e = seen[key]
  if not e then
    if #order >= 1000 then return end
    e = { pc, bank, addr & 0xFFFF }; seen[key] = e; order[#order + 1] = e
  elseif (addr & 0xFFFF) < e[3] then e[3] = addr & 0xFFFF end
end
local function onexec(addr) onread(addr) end
if MIRROR then
  for b = 0, 0x3F do   -- ROM halves only: $xx:0000-7FFF holds RAM and registers
    emu.addMemoryCallback(onread, emu.callbackType.read, (b << 16) | 0x8000, (b << 16) | 0xFFFF)
    emu.addMemoryCallback(onexec, emu.callbackType.exec, (b << 16) | 0x8000, (b << 16) | 0xFFFF)
  end
elseif LO <= HI then
  for b = LO, HI do
    emu.addMemoryCallback(onread, emu.callbackType.read, (b << 16) | 0x8000, (b << 16) | 0xFFFF)
    emu.addMemoryCallback(onread, emu.callbackType.read, ((b & 0x7F) << 16) | 0x8000, ((b & 0x7F) << 16) | 0xFFFF)
  end
end

-- Fingerprint of the play field: rows 48-207 only, leaving out the HUD (clock, hearts) and the
-- subtitle lines, which depend on timing rather than on the room.
local function screenhash()
  local buf, h = emu.getScreenBuffer(), 0
  for i = 48 * 256 + 1, 208 * 256 do h = (h * 31 + (buf[i] & 0xFFFFFF)) & 0xFFFFFF end
  return h
end

local frame, vframe, playing, state = 0, 0, 0, nil   -- game frames (main loop), video frames
local lastmode, inmode = -1, 0
local ent, since = FIRST, nil
local results, out = {}, nil
local dbbad, dbfirst = 0, 0

emu.addEventCallback(function()
  if not started then return end
  local mod = emu.read(0x10, wram)
  local inp = {}
  -- Presses follow the mode, not the clock, so a slower build still loads the same file:
  -- Start on the title, then A once the file select has settled.
  if mod ~= lastmode then lastmode, inmode = mod, 0 else inmode = inmode + 1 end
  if EXIT and since ~= nil and mod == 0x03 then inp.down = true end
  if PRESS_BTN and since ~= nil and since >= PRESS_AT and since < PRESS_AT + 4 then inp[PRESS_BTN] = true end
  if state == nil then
    if mod == 0x00 and inmode % 60 == 30 then inp.start = true end
    if mod == 0x01 and inmode % 120 == 90 then inp.a = true end
  end
  emu.setInput(inp, 0)
end, emu.eventType.inputPolled)

local function finish()
  if not out then
    out = {}
    for a = 0, 0x1FFF do out[a] = 0 end
    out[0], out[1] = #results & 0xFF, #results >> 8
    out[0x0C], out[0x0D], out[0x0E], out[0x0F] = 0x53, 0x57, 0x50, 0x31   -- "SWP1": results are complete
    out[0x08], out[0x09], out[0x0A] = math.min(dbbad, 0xFFFF) & 0xFF, math.min(dbbad, 0xFFFF) >> 8, dbfirst & 0xFF
    for i, r in ipairs(results) do
      local o = 0x10 + (i - 1) * 8
      for k = 1, 8 do out[o + k - 1] = r[k] end
    end
    local m = math.min(#order, 680)
    out[0x1000], out[0x1001] = m & 0xFF, m >> 8
    for i = 1, m do
      local e, o = order[i], 0x1002 + (i - 1) * 6
      out[o], out[o + 1], out[o + 2] = e[1] & 0xFF, (e[1] >> 8) & 0xFF, e[1] >> 16
      out[o + 3] = e[2]; out[o + 4], out[o + 5] = e[3] & 0xFF, e[3] >> 8
    end
  end
  for a = 0, 0x1FFF do emu.write(a, out[a], sram) end
  emu.stop(0)
end

-- Savestates can only be made and loaded inside an exec callback, so the sweep runs from the
-- game's mode dispatcher ($80:8136, the same in all four weeks), which runs once per game frame.
local lasttick, rescue, outside = 0, nil, 0

local function warp()
  emu.loadSavestate(state)
  emu.write(0x010E, ROOMS >= 0 and ROOMS or ent, wram); emu.write(0x010F, 0, wram)
  emu.write(0x010C, 0x02, wram); emu.write(0x11, 0, wram); emu.write(0x10, 0x0B, wram)
  since = 0
end

if ROOMS >= 0 then
  emu.addMemoryCallback(function()
    if since ~= nil then
      emu.write(0xA0, ent & 0xFF, wram); emu.write(0xA1, ent >> 8, wram)
      emu.write(0x048E, ent & 0xFF, wram); emu.write(0x048F, ent >> 8, wram)
    end
  end, emu.callbackType.exec, ROOMHOOK, ROOMHOOK)
end

emu.addMemoryCallback(function()
  if not started then return end
  frame = frame + 1; lasttick = vframe
  if out then return end
  if state ~= nil and emu.getState()["cpu.dbr"] ~= (DISPATCH >> 16) then
    if dbbad == 0 then dbfirst = ent end
    dbbad = dbbad + 1
  end
  if state == nil then
    local md = emu.read(0x10, wram)
    if (md == 0x03 or md == 0x05) and emu.read(0x11, wram) == 0 then playing = playing + 1 else playing = 0 end
    if playing >= 60 then state = emu.createSavestate() end
    return
  end
  if since == nil then warp(); outside = 0; return end
  since = since + 1
  if EXIT then
    local md = emu.read(0x10, wram)
    if md == 0x05 and emu.read(0x11, wram) == 0 and since > 60 then outside = outside + 1 else outside = 0 end
    if outside >= 90 or since >= WAIT * 4 then
      -- sprite types in use (16 slots: type $0E20,X, state $0DD0,X), as a sorted list
      local types = {}
      for x = 0, 15 do
        if emu.read(0x0DD0 + x, wram) ~= 0 then types[#types + 1] = emu.read(0x0E20 + x, wram) end
      end
      table.sort(types)
      local sh = 0
      for _, t in ipairs(types) do sh = (sh * 31 + t + 1) & 0xFFFF end
      local vh = 0
      for a = 0, 0x3FFF do vh = (vh * 31 + emu.read(a, emu.memType.snesVideoRam)) & 0xFFFFFF end
      results[#results + 1] = { ent, md, emu.read(0x8A, wram), sh & 0xFF, sh >> 8, vh & 0xFF, (vh >> 8) & 0xFF, vh >> 16 }
      ent = ent + 1; since = nil
      if ent > LAST then finish() end
    end
    return
  end
  if since >= WAIT then
    local h, ow = 0, emu.read(0x8A, wram)
    if SPRITES then
      local types = {}
      for x = 0, 15 do
        if emu.read(0x0DD0 + x, wram) ~= 0 then types[#types + 1] = emu.read(0x0E20 + x, wram) end
      end
      table.sort(types)
      for _, t in ipairs(types) do h = (h * 31 + t + 1) & 0xFFFFFF end
      ow = #types
    elseif MAP then
      for a = 0x2000, 0x5FFF do h = (h * 31 + emu.read(a, wram)) & 0xFFFFFF end
    else
      h = screenhash()
    end
    results[#results + 1] = { ent, emu.read(0x10, wram), emu.read(0xA0, wram), emu.read(0xA1, wram),
      ow, h & 0xFF, (h >> 8) & 0xFF, h >> 16 }
    ent = ent + 1; since = nil
    if ent > LAST then finish() end
  end
end, emu.callbackType.exec, DISPATCH, DISPATCH)

-- Watchdog: an entrance that hangs the game stops the dispatcher. After 600 video frames without
-- it, record mode $FF for that entrance and recover from the next instruction the CPU runs.
-- The record shows where the CPU was: the room column holds the PC, the next one its bank, and
-- the hash column the game mode and submode ($10, $11).
local skip = 0
local function onrescue()
  -- the first instructions after the end of a frame are the NMI handler: skip past them
  skip = skip + 1
  if skip < 5000 then return end
  skip = 0
  emu.removeMemoryCallback(rescue, emu.callbackType.exec, 0x000000, 0xFFFFFF)
  rescue = nil
  local s = emu.getState()
  local pc = s["cpu.pc"]
  results[#results + 1] = { ent, 0xFF, pc & 0xFF, pc >> 8, s["cpu.k"], 0, emu.read(0x11, wram), emu.read(0x10, wram) }
  ent = ent + 1; lasttick = vframe
  if ent > LAST then finish() else warp() end
end

-- keep rewriting the results until the stop takes effect
emu.addEventCallback(function()
  vframe = vframe + 1
  if out then finish(); return end
  if vframe > 400000 then finish(); return end
  if state ~= nil and since ~= nil and rescue == nil and vframe - lasttick > 600 then
    rescue = emu.addMemoryCallback(onrescue, emu.callbackType.exec, 0x000000, 0xFFFFFF)
  end
end, emu.eventType.endFrame)
