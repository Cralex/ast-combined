-- Log the values the game writes to the sound chip's ports ($2140-$2143). Mesen2 --testRunner,
-- same inputs and deterministic start as lockstep.lua. Placeholders: __START__ first frame to
-- log, __F__ frame to stop at.
-- Output (Saves/<rom>.srm): [0..1] entry count, then 4-byte entries:
--   frame (2, little-endian), port (0-3) | 0x80 if written through banks $80-$BF, value,
-- followed at 0x1FF0 by the CPU address (3 bytes) of the first logged write.
local START, F = __START__, __F__
local wram, sram = emu.memType.snesWorkRam, emu.memType.snesSaveRam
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

local frame, log, out = 0, {}, nil
local function onapu(addr, value)
  if not started or frame < START or #log >= 2040 then return end
  local s = emu.getState()
  log[#log + 1] = { frame, (addr & 3) | ((addr >> 16) >= 0x80 and 0x80 or 0), value,
                    (s["cpu.k"] << 16) | s["cpu.pc"] }
end
for b = 0, 0x3F do
  emu.addMemoryCallback(onapu, emu.callbackType.write, (b << 16) | 0x2140, (b << 16) | 0x2143)
  emu.addMemoryCallback(onapu, emu.callbackType.write, ((b | 0x80) << 16) | 0x2140, ((b | 0x80) << 16) | 0x2143)
end

local seed = 12345
local function rnd() seed = (seed * 1103515245 + 12345) % 2147483648; return seed end
local dir, dirleft = nil, 0
emu.addEventCallback(function()
  if not started then return end
  local mod = emu.read(0x10, wram)
  local inp = {}
  if mod == 0x00 or mod == 0x01 then
    local p = frame % 40
    if p == 0 then inp.start = true elseif p == 20 then inp.a = true end
  elseif mod == 0x0A then
    if frame % 60 == 0 then inp.start = true end
  else
    if dirleft <= 0 then
      dir = ({ "up", "down", "left", "right" })[rnd() % 4 + 1]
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
    if not out then
      out = {}
      for a = 0, 0x1FFF do out[a] = 0 end
      out[0], out[1] = #log & 0xFF, #log >> 8
      for i, e in ipairs(log) do
        local o = 2 + (i - 1) * 4
        out[o], out[o + 1], out[o + 2], out[o + 3] = e[1] & 0xFF, e[1] >> 8, e[2], e[3]
      end
      if log[1] then
        out[0x1FF0], out[0x1FF1], out[0x1FF2] = log[1][4] & 0xFF, (log[1][4] >> 8) & 0xFF, log[1][4] >> 16
      end
    end
    for a = 0, 0x1FFF do emu.write(a, out[a], sram) end
    emu.stop(0)
  end
end, emu.eventType.endFrame)
