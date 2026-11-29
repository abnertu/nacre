-- Exercise the real configuration entry point with inert compositor declarations.
local script = debug.getinfo(1, "S").source:sub(2)
if script:sub(1, 1) ~= "/" then
  script = assert(os.getenv("PWD")) .. "/" .. script
end
local root = assert(script:match("(.+)/tests/[^/]+$"))
local state_dir = assert(arg[1], "usage: lua tests/config.lua <state-dir>")
local palette = state_dir .. "/hypr/noctalia.lua"
local config_home = state_dir

local getenv = os.getenv
---@diagnostic disable: duplicate-set-field
-- luacheck: push ignore 122 143
os.getenv = function(name)
  local fixed = {
    HOME = state_dir,
    HYPR_CONFIG_DIR = root .. "/config",
    HYPR_STATE_DIR = state_dir,
    XDG_CONFIG_HOME = config_home,
    XDG_RUNTIME_DIR = state_dir,
  }
  if fixed[name] then
    return fixed[name]
  end
  return getenv(name)
end

-- luacheck: pop

---@diagnostic disable: duplicate-set-field
-- luacheck: push ignore 122 143
os.execute = function(command)
  error("configuration launched a process while loading: " .. tostring(command))
end
io.popen = function(command)
  error("configuration read command output while loading: " .. tostring(command))
end
-- luacheck: pop

local active_border

local function declaration(path)
  return setmetatable({}, {
    __index = function(_, name)
      return declaration(path .. "." .. name)
    end,
    __call = function(_, value)
      assert(
        path ~= "hl.exec_cmd" and path ~= "hl.dispatch",
        "configuration performed a runtime action while loading: " .. path
      )
      if path == "hl.config" and value.general and value.general.col then
        active_border = value.general.col.active_border
      end
      return declaration(path .. "_handle")
    end,
  })
end

-- luacheck: globals hl
hl = declaration("hl")

---@param expected string
local function check_border(expected)
  active_border = nil
  dofile(root .. "/config/hyprland.lua")
  assert(active_border == expected, "expected an active border of " .. expected)
end

---@param path string
---@param color string
local function write_palette(path, color)
  local generated = assert(io.open(path, "w"))
  generated:write(string.format(
    [[
local colors = { primary = %q }
return {
  colors = colors,
  apply_theme = function()
    hl.config({ general = { col = { active_border = colors.primary } } })
  end,
}
]],
    color
  ))
  assert(generated:close())
end

check_border("rgb(7aa2f7)")
for _, color in ipairs({ "rgb(123456)", "rgb(fedcba)" }) do
  write_palette(palette, color)
  check_border(color)
end
assert(os.remove(palette))
check_border("rgb(7aa2f7)")

-- A real reload reads the new environment when importing the context.
config_home = ""
package.loaded["hyprconf.context"] = nil
package.loaded["hyprconf.compositor.theme"] = nil
write_palette(state_dir .. "/.config/hypr/noctalia.lua", "rgb(654321)")
check_border("rgb(654321)")
print("Configuration loads the current palette without launching processes")
