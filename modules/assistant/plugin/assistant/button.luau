-- Toggle the panel of the assistant, as the key does.
local paths = require("./paths.luau")

barWidget.setGlyph("sparkles")
barWidget.setTooltip(noctalia.tr("tooltip"))

function onClick()
  noctalia.runAsync({ paths.hyprctl, "dispatch", 'hl.dsp.global("nix-config:assistant")' })
end
