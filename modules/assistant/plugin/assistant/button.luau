-- Toggle the panel of the assistant, as the key does, and show its state while
-- it is closed. Mark.qml of the panel writes the state and then sends a message.
-- Nix writes this module: a program, and the texts in the language of the panel.
local settings = require("./settings.luau")

local STATE = `{noctalia.getenv("XDG_RUNTIME_DIR")}/nix-config-assistant/state`
local NORMAL = { tooltip = "button" }
-- The look for each word of the state: the tooltip, the color of a dot, and
-- whether the sparkles move.
local LOOKS = {
  waits = { tooltip = "buttonWaits", dot = "primary" },
  works = { tooltip = "buttonWorks", moves = true },
}
local DOT_SIZE = 6
-- Nobody sends a message when the panel crashes. So a mark looks at the file
-- every two seconds, and the normal look does not need to.
local MARKED_INTERVAL = 2000
local NORMAL_INTERVAL = 3600000
-- The widget API moves nothing by itself, so each step of the motion is a draw.
local STEP_INTERVAL = 100
-- The steps of one breath, in which the sparkles also lean to both sides.
local BREATH = 32
local LEAN = 12

local shown = nil
local step = 0

local function draw(look)
  -- Without a color, the glyph takes the one that the settings of the bar give.
  local phase = step / BREATH * 2 * math.pi
  local content = {
    ui.glyph({
      key = "glyph",
      name = "sparkles",
      rotation = math.sin(phase) * LEAN,
      opacity = 0.75 + math.cos(phase) * 0.25,
    }),
  }
  if look.dot then
    table.insert(
      content,
      ui.box({
        key = "dot",
        width = DOT_SIZE,
        height = DOT_SIZE,
        radius = DOT_SIZE / 2,
        fill = look.dot,
      })
    )
  end

  -- The gap puts the dot over the corner, so the button keeps its width.
  barWidget.render(ui.row({ gap = -DOT_SIZE, align = "start" }, content))
end

function update()
  local look = LOOKS[noctalia.readFile(STATE)] or NORMAL
  if look == shown then
    if look.moves then
      step += 1
      draw(look)
    end

    return
  end

  shown = look
  step = 0
  draw(look)
  barWidget.setTooltip(settings.texts[look.tooltip])
  noctalia.setUpdateInterval(
    if look.moves then STEP_INTERVAL elseif look.dot then MARKED_INTERVAL else NORMAL_INTERVAL
  )
end

onIpc = update
update()

function onClick()
  noctalia.runAsync({ settings.hyprctl, "dispatch", 'hl.dsp.global("nix-config:assistant")' })
end
