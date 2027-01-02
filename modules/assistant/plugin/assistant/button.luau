-- Toggle the panel of the assistant, as the key does, and show its state while
-- it is closed. Mark.qml of the panel writes the state and then sends a message.
local paths = require("./paths.luau")

local STATE = `{noctalia.getenv("XDG_RUNTIME_DIR")}/nix-config-assistant/state`
local NORMAL = { tooltip = "tooltip" }
-- The look for each word of the state: the color of the dot, and the tooltip.
local LOOKS = {
  waits = { dot = "primary", tooltip = "waits" },
}
local DOT_SIZE = 6
-- Nobody sends a message when the panel crashes. So a mark looks at the file
-- every two seconds, and the normal look does not need to.
local MARKED_INTERVAL = 2000
local NORMAL_INTERVAL = 3600000

local shown = nil

local function draw(look)
  -- Without a color, the glyph takes the one that the settings of the bar give.
  local content = { ui.glyph({ key = "glyph", name = "sparkles" }) }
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
    return
  end

  shown = look
  draw(look)
  barWidget.setTooltip(noctalia.tr(look.tooltip))
  noctalia.setUpdateInterval(if look == NORMAL then NORMAL_INTERVAL else MARKED_INTERVAL)
end

onIpc = update
update()

function onClick()
  noctalia.runAsync({ paths.hyprctl, "dispatch", 'hl.dsp.global("nix-config:assistant")' })
end
