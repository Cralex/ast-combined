-- Screenshot exporter for Mesen2 --testRunner (same inputs as lockstep.lua). Reads the exact
-- frame buffer (emu.takeScreenshot can lag at maximum speed) and encodes it as width, height,
-- palette (count, RGB triples; 0 means 256) and (index, run-1) pairs. Lua file access is off by
-- default, so the data leaves through save RAM: one run per 8 KB chunk with CHUNK = 0, 1, ...
-- Save RAM layout: [0..3] total encoded size, [4..5] chunk length, then the chunk.
local F, CHUNK, KEEP = __F__, __CHUNK__, __KEEP__   -- KEEP: start from the existing save, stand still in play
local wram, sram = emu.memType.snesWorkRam, emu.memType.snesSaveRam
-- Deterministic start: the emulator may run a few frames before this script attaches, and RAM
-- powers on random. Clear RAM, reset the console, and count frames from the reset.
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
local frame, seed, out = 0, 12345, nil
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
  elseif not KEEP then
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
    if not out then
      -- encode the exact frame buffer: palette + run-length of palette indices
      local buf = emu.getScreenBuffer()
      local w = 256
      local h = #buf // w
      local pal, pidx, idx = {}, {}, {}
      for i = 1, #buf do
        local c = buf[i] % 16777216
        local k = pidx[c]
        if not k then
          if #pal < 256 then pal[#pal + 1] = c; k = #pal - 1; pidx[c] = k else k = 0 end
        end
        idx[i] = k
      end
      local enc = { w % 256, w // 256, h % 256, h // 256, #pal % 256 }
      for _, c in ipairs(pal) do
        enc[#enc + 1] = c // 65536; enc[#enc + 1] = (c // 256) % 256; enc[#enc + 1] = c % 256
      end
      local i = 1
      while i <= #idx do
        local j = i
        while j < #idx and idx[j + 1] == idx[i] and j - i < 255 do j = j + 1 end
        enc[#enc + 1] = idx[i]; enc[#enc + 1] = j - i
        i = j + 1
      end
      local n = #enc
      out = {}
      for a = 0, 0x1FFF do out[a] = 0 end
      for k = 0, 3 do out[k] = math.floor(n / (256 ^ k)) % 256 end
      local s, e = CHUNK * 8186 + 1, math.min(n, (CHUNK + 1) * 8186)
      local len = math.max(0, e - s + 1)
      out[4], out[5] = len % 256, len // 256
      for i = 0, len - 1 do out[6 + i] = enc[s + i] end
    end
    for a = 0, 0x1FFF do emu.write(a, out[a], sram) end   -- rewrite until the stop takes effect
    emu.stop(0)
  end
end, emu.eventType.endFrame)
