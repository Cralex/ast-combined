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
--   $0000      entrance count n
--   $0010 + 8i entrance, mode, room ($A0, 2 bytes), overworld screen ($8A), screen hash (3)
--   $0800      reader count m, then 6-byte entries: reader PC (3), bank (1), lowest offset (2)
local FIRST, LAST, WAIT, LO, HI = __FIRST__, __LAST__, __WAIT__, __LO__, __HI__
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
  local bank = (addr >> 16) | 0x80
  local key = pc * 256 + bank
  local e = seen[key]
  if not e then
    if #order >= 1000 then return end
    e = { pc, bank, addr & 0xFFFF }; seen[key] = e; order[#order + 1] = e
  elseif (addr & 0xFFFF) < e[3] then e[3] = addr & 0xFFFF end
end
if LO <= HI then
  for b = LO, HI do
    emu.addMemoryCallback(onread, emu.callbackType.read, (b << 16) | 0x8000, (b << 16) | 0xFFFF)
    emu.addMemoryCallback(onread, emu.callbackType.read, ((b & 0x7F) << 16) | 0x8000, ((b & 0x7F) << 16) | 0xFFFF)
  end
end

local function screenhash()
  local buf, h = emu.getScreenBuffer(), 0
  for i = 1, #buf do h = (h * 31 + (buf[i] & 0xFFFFFF)) & 0xFFFFFF end
  return h
end

local frame, vframe, playing, state = 0, 0, 0, nil   -- game frames (main loop), video frames
local ent, since = FIRST, nil
local results, out = {}, nil

emu.addEventCallback(function()
  if not started then return end
  local mod = emu.read(0x10, wram)
  local inp = {}
  if state == nil and (mod == 0x00 or mod == 0x01) then
    local p = vframe % 40
    if p == 0 then inp.start = true elseif p == 20 then inp.a = true end
  end
  emu.setInput(inp, 0)
end, emu.eventType.inputPolled)

local function finish()
  if not out then
    out = {}
    for a = 0, 0x1FFF do out[a] = 0 end
    out[0] = #results
    for i, r in ipairs(results) do
      local o = 0x10 + (i - 1) * 8
      for k = 1, 8 do out[o + k - 1] = r[k] end
    end
    local m = math.min(#order, 1000)
    out[0x800], out[0x801] = m & 0xFF, m >> 8
    for i = 1, m do
      local e, o = order[i], 0x802 + (i - 1) * 6
      out[o], out[o + 1], out[o + 2] = e[1] & 0xFF, (e[1] >> 8) & 0xFF, e[1] >> 16
      out[o + 3] = e[2]; out[o + 4], out[o + 5] = e[3] & 0xFF, e[3] >> 8
    end
  end
  for a = 0, 0x1FFF do emu.write(a, out[a], sram) end
  emu.stop(0)
end

-- Savestates can only be made and loaded inside an exec callback, so the sweep runs from the
-- game's mode dispatcher ($80:8136, the same in all four weeks), which runs once per game frame.
emu.addMemoryCallback(function()
  if not started then return end
  frame = frame + 1
  if out then return end
  if state == nil then
    local md = emu.read(0x10, wram)
    if (md == 0x03 or md == 0x05) and emu.read(0x11, wram) == 0 then playing = playing + 1 else playing = 0 end
    if playing >= 60 then state = emu.createSavestate() end
    return
  end
  if since == nil then
    emu.loadSavestate(state)
    emu.write(0x010E, ent, wram); emu.write(0x010F, 0, wram)
    emu.write(0x010C, 0x02, wram); emu.write(0x11, 0, wram); emu.write(0x10, 0x0B, wram)
    since = 0
    return
  end
  since = since + 1
  if since >= WAIT then
    local h = screenhash()
    results[#results + 1] = { ent, emu.read(0x10, wram), emu.read(0xA0, wram), emu.read(0xA1, wram),
      emu.read(0x8A, wram), h & 0xFF, (h >> 8) & 0xFF, h >> 16 }
    ent = ent + 1; since = nil
    if ent > LAST then finish() end
  end
end, emu.callbackType.exec, 0x808136, 0x808136)

-- keep rewriting the results until the stop takes effect
emu.addEventCallback(function()
  vframe = vframe + 1
  if out then finish() elseif vframe > 60000 then finish() end
end, emu.eventType.endFrame)
