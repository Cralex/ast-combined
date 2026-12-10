-- Headless determinism probe for Mesen2 (--testRunner). Run the same script on two ROMs and
-- compare the results: identical streams mean the two ROMs behaved identically.
-- Results are written into save RAM at the end (Lua file access is off by default), so read
-- them from Mesen2's Saves/<rom>.srm:
--   [0..1]  sample count N (little-endian)
--   then N x 4 bytes: module ($7E0010), 24-bit hash of WRAM $0000-$1FFF (minus the stack page $0100-$01FF) + $F000-$F4FF
--   at 0x1C00: up to 256 x 4 bytes: 32-bit hash of save RAM every 512 frames
local FRAMES = 30000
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

local frame, samples, shash = 0, {}, {}
local seed = 12345
local function rnd() seed = (seed * 1103515245 + 12345) % 2147483648; return seed end

local function hash_range(t, a0, a1, h)
  for a = a0, a1 do h = (h * 31 + emu.read(a, t)) % 16777216 end
  return h
end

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
  if frame % 16 == 0 and #samples < 1700 then
    local h = hash_range(wram, 0x0000, 0x00FF, 0)
    h = hash_range(wram, 0x0200, 0x1FFF, h)
    h = hash_range(wram, 0xF000, 0xF4FF, h)
    samples[#samples + 1] = { emu.read(0x10, wram), h }
  end
  if frame % 512 == 0 and #shash < 256 then
    local h = 0
    for a = 0, 0x1FFF do h = (h * 33 + emu.read(a, sram)) % 4294967296 end
    shash[#shash + 1] = h
  end
  if frame >= FRAMES then
    for a = 0, 0x1FFF do emu.write(a, 0, sram) end
    emu.write(0, #samples % 256, sram); emu.write(1, #samples // 256, sram)
    for i, s in ipairs(samples) do
      local o = 2 + (i - 1) * 4
      emu.write(o, s[1], sram)
      emu.write(o + 1, s[2] % 256, sram); emu.write(o + 2, (s[2] // 256) % 256, sram)
      emu.write(o + 3, s[2] // 65536, sram)
    end
    for i, h in ipairs(shash) do
      local o = 0x1C00 + (i - 1) * 4
      for k = 0, 3 do emu.write(o + k, (h // (256 ^ k)) % 256, sram) end
    end
    emu.stop(0)
  end
end, emu.eventType.endFrame)
