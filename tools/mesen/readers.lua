-- Which code reads which ROM banks? Mesen2 --testRunner script, same inputs as lockstep.lua.
-- Placeholders: __F__ frames to run, __KEEP__ start from the existing save (true) or a cleared
-- one, __LO__/__HI__ CPU bank range to watch (offsets $8000-$FFFF; mirrors of $80+ banks too).
-- Output (Saves/<rom>.srm): [0..1] entry count, then 8-byte entries:
--   reader PC (3), bank read (1), lowest offset read (2), read count capped at 65535 (2)
local F, KEEP, LO, HI = __F__, __KEEP__, __LO__, __HI__
local wram, sram = emu.memType.snesWorkRam, emu.memType.snesSaveRam
local started = false
local function clear()
  for a = 0, 0x1FFFF do emu.write(a, 0, wram) end
  if not KEEP then for a = 0, 0x1FFF do emu.write(a, 0, sram) end end
end
emu.addEventCallback(function() clear(); started = true end, emu.eventType.reset)
local kicked = false
emu.addEventCallback(function()
  if not kicked then kicked = true; clear(); emu.reset() end
end, emu.eventType.endFrame)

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
    e = { pc, bank, addr & 0xFFFF, 0 }; seen[key] = e; order[#order + 1] = e
  end
  if (addr & 0xFFFF) < e[3] then e[3] = addr & 0xFFFF end
  if e[4] < 65535 then e[4] = e[4] + 1 end
end
for b = LO, HI do
  emu.addMemoryCallback(onread, emu.callbackType.read, (b << 16) | 0x8000, (b << 16) | 0xFFFF)
  emu.addMemoryCallback(onread, emu.callbackType.read, ((b & 0x7F) << 16) | 0x8000, ((b & 0x7F) << 16) | 0xFFFF)
end

local frame, seed = 0, 12345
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

local out = nil
emu.addEventCallback(function()
  if not started then return end
  frame = frame + 1
  if frame >= F then
    if not out then
      out = {}
      for a = 0, 0x1FFF do out[a] = 0 end
      local n = math.min(#order, 1023)
      out[0], out[1] = n & 0xFF, n >> 8
      for i = 1, n do
        local e, o = order[i], 2 + (i - 1) * 8
        out[o], out[o + 1], out[o + 2] = e[1] & 0xFF, (e[1] >> 8) & 0xFF, e[1] >> 16
        out[o + 3] = e[2]
        out[o + 4], out[o + 5] = e[3] & 0xFF, e[3] >> 8
        out[o + 6], out[o + 7] = e[4] & 0xFF, e[4] >> 8
      end
    end
    for a = 0, 0x1FFF do emu.write(a, out[a], sram) end
    emu.stop(0)
  end
end, emu.eventType.endFrame)
