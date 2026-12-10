-- Headless RAM snapshot for Mesen2 (--testRunner), same inputs as lockstep.lua.
-- Edit F (frame) and SRC before running: SRC >= 0 copies 8 KB of WRAM starting at SRC into
-- save RAM; SRC = -1 leaves save RAM as the game wrote it. Read the result from Saves/<rom>.srm.
local F, SRC = __F__, __SRC__
local wram, sram = emu.memType.snesWorkRam, emu.memType.snesSaveRam
-- Deterministic start: the emulator may run a few frames before this script attaches, and RAM
-- powers on random. Clear RAM, reset the console, and count frames from the reset.
local started = false
local function clear()
  for a = 0, 0x1FFFF do emu.write(a, 0, wram) end
  for a = 0, 0x1FFF do emu.write(a, 0, sram) end
end
emu.addEventCallback(function() clear(); started = true end, emu.eventType.reset)
local kicked = false
emu.addEventCallback(function()
  if not kicked then kicked = true; clear(); emu.reset() end
end, emu.eventType.endFrame)
local frame, seed, snap = 0, 12345, nil
local function rnd() seed = (seed * 1103515245 + 12345) % 2147483648; return seed end
local dir, dirleft = nil, 0
emu.addEventCallback(function()
  if not started then return end
  local mod = emu.read(0x10, wram)
  local inp = {}
  -- AST modes: $00 intro/title, $01 file select, $03 play, $0A item menu
  if mod == 0x00 or mod == 0x01 then
    local p = frame % 40
    if p == 0 then inp.start = true elseif p == 20 then inp.a = true end
  elseif mod == 0x0A then
    if frame % 60 == 0 then inp.start = true end
  else
    if dirleft <= 0 then
      local d = rnd() % 4
      dir = ({ "up", "down", "left", "right" })[d + 1]
      dirleft = 20 + rnd() % 40
    end
    inp[dir] = true; dirleft = dirleft - 1
    if frame % 37 == 0 then inp.b = true end
    if frame % 53 == 0 then inp.a = true end
  end
  emu.setInput(inp, 0)
end, emu.eventType.inputPolled)
emu.addEventCallback(function()
  if not started then return end
  frame = frame + 1
  if frame >= F then
    if SRC >= 0 then
      if not snap then snap = {}; for a = 0, 0x1FFF do snap[a] = emu.read(SRC + a, wram) end end
      for a = 0, 0x1FFF do emu.write(a, snap[a], sram) end   -- rewrite until the stop takes effect
    end
    emu.stop(0)
  end
end, emu.eventType.endFrame)
