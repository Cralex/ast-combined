-- mascots.lua: new game as character __N__ (Down pressed __N__ times on the new-game menu),
-- then, 300 frames into play, print the file's character byte, the sprite sheet bank and the
-- player's palette row (run by mascotcheck.py).
local w, sr = emu.memType.snesWorkRam, emu.memType.snesSaveRam
local N = __N__
local f, menu, play, done = 0, -1, 0, false
emu.addEventCallback(function()
  local m, sub, inp = emu.read(0x10, w), emu.read(0x11, w), {}
  if menu < 0 then
    if m == 0 and sub ~= 2 and (f % 150) < 4 then inp.start = true end   -- title, intro
  else
    local t = f - menu
    for k = 1, N do if t >= 90 + 30 * k and t < 94 + 30 * k then inp.down = true end end
    local ts = 120 + 30 * N
    if t >= ts and t < ts + 4 then inp.start = true end              -- opens the options page
    if t >= ts + 40 and t < ts + 44 then inp.start = true end        -- START on it: the file
    if play == 0 and t > ts + 100 and (m < 7 or m == 0x17) and (t % 150) >= 60 and (t % 150) < 64 then inp.start = true end
  end
  emu.setInput(inp, 0)
end, emu.eventType.inputPolled)
emu.addEventCallback(function()
  f = f + 1
  local m, sub = emu.read(0x10, w), emu.read(0x11, w)
  if menu < 0 and m == 0 and sub == 2 then menu = f end
  if menu >= 0 and m >= 7 and m ~= 0x17 and m < 0x40 then play = play + 1 end
  if play >= 300 and not done then
    done = true
    local pal = ""
    for a = 0xC4E2, 0xC4FF do pal = pal .. string.format("%02X", emu.read(a, w)) end
    print(string.format("RESULT %d %02X %02X %s", N, emu.read(0x1C, sr), emu.read(0x1E7E, w), pal))
    emu.stop(0)
  end
  if f > 6000 then print("TIMEOUT " .. N); emu.stop(1) end
end, emu.eventType.endFrame)
