-- The test takes the place of Noctalia, so it writes the globals of Noctalia.
--!nolint BuiltinGlobalWrite
-- The look of the bar button for each state of the panel. checks.nix puts
-- button.luau behind this file, and then a call of `test`. The widget sets its
-- interval last, which ends a look.
local state = "waits"
local look = {}
local looks = {}

function test(update, on_ipc)
  local waiting = looks[1]
  state = "idle"
  on_ipc("changed", "")
  local idle = looks[2]
  assert(idle, "the message changes nothing")
  assert(#idle.content == 1 and #waiting.content == 2, "only a waiting button has a dot")
  local sparkles, dot = waiting.content[1], waiting.content[2]
  assert(sparkles.name == idle.content[1].name, "the button changes its glyph")
  assert(
    sparkles.color == nil and idle.content[1].color == nil,
    "the button ignores the color that the bar gives it"
  )
  assert(waiting.gap + dot.width == 0, "the dot makes the button wider")
  assert(waiting.tooltip ~= idle.tooltip, "the tooltips are equal")
  assert(idle.interval >= 60000, "the normal look polls")

  state = "waits"
  on_ipc("changed", "")
  -- The panel crashed: no message, and systemd removed the file.
  state = nil
  assert(looks[3].interval <= 5000, "a mark never looks again")
  update()
  assert(#looks[4].content == 1, "the mark outlives the panel")

  state = "works"
  on_ipc("changed", "")
  assert(looks[#looks].interval <= 200, "the motion has too few steps")
  local still = idle.content[1]
  local first = look.content[1].rotation
  update()
  assert(look.content[1].rotation ~= first, "the sparkles stand still")
  assert(#look.content == 1, "a dot without a request")
  state = nil
  update()
  local last = look.content[1]
  assert(
    last.rotation == still.rotation and last.opacity == still.opacity,
    "the motion leaves a trace"
  )
  assert(looks[#looks].interval == idle.interval, "the motion goes on")
end

require = function()
  return { texts = { button = "a", buttonWaits = "b", buttonWorks = "c" } }
end
local function props(value)
  return value
end
ui = {
  row = function(row, content)
    return { gap = row.gap, content = content }
  end,
  glyph = props,
  box = props,
}
barWidget = {
  render = function(row)
    look.gap = row.gap
    look.content = row.content
  end,
  setTooltip = function(text)
    look.tooltip = text
  end,
}
noctalia = {
  getenv = function()
    return "/run/user/1"
  end,
  readFile = function(path)
    return if path == "/run/user/1/nix-config-assistant/state" then state else nil
  end,
  setUpdateInterval = function(milliseconds)
    table.insert(looks, table.clone(look))
    looks[#looks].interval = milliseconds
  end,
}
