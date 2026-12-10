-- Screenshot exporter for Mesen2 --testRunner (same inputs as lockstep.lua). Lua file access is
-- off by default, so the PNG leaves through save RAM: run once per 8 KB chunk with CHUNK = 0, 1, ...
-- Save RAM layout: [0..3] total PNG size, [4..5] chunk length, then the chunk.
local F, CHUNK = __F__, __CHUNK__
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
local frame, seed = 0, 12345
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
  if frame == F then
    local png = emu.takeScreenshot()
    local n = #png
    for a = 0, 0x1FFF do emu.write(a, 0, sram) end
    for k = 0, 3 do emu.write(k, (n // (256 ^ k)) % 256, sram) end
    local s, e = CHUNK * 8186 + 1, math.min(n, (CHUNK + 1) * 8186)
    local len = math.max(0, e - s + 1)
    emu.write(4, len % 256, sram); emu.write(5, len // 256, sram)
    for i = 0, len - 1 do emu.write(6 + i, png:byte(s + i), sram) end
    emu.stop(0)
  end
end, emu.eventType.endFrame)
