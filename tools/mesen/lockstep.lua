-- Headless determinism probe for Mesen2 (--testRunner). Run the same script on two ROMs and
-- compare the results: identical streams mean the two ROMs behaved identically.
-- Results are written into save RAM at the end (Lua file access is off by default), so read
-- them from Mesen2's Saves/<rom>.srm:
--   [0..1]  sample count N (little-endian)
--   then N x 4 bytes: module ($7E0010), 24-bit hash of sound-port writes so far and of WRAM $0000-$1FFF (minus scratch $0000-$000F, which holds pointers into the remapped save RAM, and the stack page $0100-$01FF) + $F000-$F4FF
--   at 0x1C00: up to 255 x 4 bytes: 32-bit hash of save RAM every 512 frames
--   at 0x1FFC: 32-bit sum of bytes 0..0x1FFB (detects results overwritten by the game)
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

local frame, samples, shash, out = 0, {}, {}, nil
-- Every value the game writes to the sound chip's ports ($2140-$2143), in order (not timed:
-- the harness has a few frames of start-up jitter), folds into a hash mixed into each sample.
local apu = 0
local function onapu(addr, value)
  if started then apu = (apu * 31 + (addr & 3) * 256 + value) & 0xFFFFFF end
end
for b = 0, 0x3F do
  emu.addMemoryCallback(onapu, emu.callbackType.write, (b << 16) | 0x2140, (b << 16) | 0x2143)
  emu.addMemoryCallback(onapu, emu.callbackType.write, ((b | 0x80) << 16) | 0x2140, ((b | 0x80) << 16) | 0x2143)
end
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
    -- a burst of presses (every other frame for 10 frames): the intro accepts Start only
    -- after a timing-sensitive point, and with a single press, two ROMs a few cycles apart
    -- can land on different presses, 40 frames apart, which shifts every later frame
    local p = frame % 40
    if p < 10 and p % 2 == 0 then inp.start = true elseif p >= 20 and p < 30 and p % 2 == 0 then inp.a = true end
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
    local h = hash_range(wram, 0x0010, 0x007D, 0)       -- $007E: room data bank, remapped
    h = hash_range(wram, 0x007F, 0x00FF, h)
    h = hash_range(wram, 0x0200, 0x1FFF, h)
    h = hash_range(wram, 0xF000, 0xF4FF, h)
    h = (h * 31 + apu) & 0xFFFFFF
    samples[#samples + 1] = { emu.read(0x10, wram), h }
  end
  if frame % 512 == 0 and #shash < 255 then
    local h = 0
    for a = 0, 0x1FFF do h = (h * 33 + emu.read(a, sram)) % 4294967296 end
    shash[#shash + 1] = h
  end
  if frame >= FRAMES then
    if not out then
      out = {}
      for a = 0, 0x1FFF do out[a] = 0 end
      out[0], out[1] = #samples % 256, #samples // 256
      for i, s in ipairs(samples) do
        local o = 2 + (i - 1) * 4
        out[o], out[o + 1], out[o + 2], out[o + 3] = s[1], s[2] % 256, (s[2] // 256) % 256, s[2] // 65536
      end
      for i, h in ipairs(shash) do
        local o = 0x1C00 + (i - 1) * 4
        for k = 0, 3 do out[o + k] = math.floor(h / (256 ^ k)) % 256 end
      end
      local sum = 0
      for a = 0, 0x1FFB do sum = (sum + out[a]) % 4294967296 end
      for k = 0, 3 do out[0x1FFC + k] = math.floor(sum / (256 ^ k)) % 256 end
    end
    -- the game keeps running until the stop takes effect and may save over the results,
    -- so rewrite them every frame until then
    for a = 0, 0x1FFF do emu.write(a, out[a], sram) end
    emu.stop(0)
  end
end, emu.eventType.endFrame)
