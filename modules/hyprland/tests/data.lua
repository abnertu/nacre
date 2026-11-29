-- Reject malformed native JSON and preserve its supported value types.
local root = debug.getinfo(1, "S").source:sub(2):match("(.+)/tests/[^/]+$") or "."
package.path = root .. "/config/lua/?.lua;" .. root .. "/config/lua/?/init.lua;" .. package.path
local json = require("hyprconf.util.json")

local function check_json()
  local decoded = json.decode('[[null,false,1],"\\u4e2d\\u6587\\ud83d\\ude00",-1.5e2]')
  assert(decoded[1][1] == json.null and #decoded[1] == 3 and decoded[1][2] == false)
  assert(decoded[2] == "中文😀" and decoded[3] == -150)
  assert(
    json.encode({ flag = false, values = { json.null, true, 1 }, text = "a\nb" })
      == '{"flag":false,"text":"a\\u000ab","values":[null,true,1]}'
  )
  for _, invalid in ipairs({
    "01",
    "1.",
    "1e",
    "-",
    '"\\uZZZZ"',
    '"\\ud800"',
    '"\\udc00"',
    '"line\nbreak"',
    '{"x":null,"x":1}',
    "[1,]",
    "true false",
  }) do
    assert(not pcall(json.decode, invalid), "accepted malformed JSON")
  end
end

check_json()
