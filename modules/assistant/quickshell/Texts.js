// The texts of the panel. configuration.nix adds two lines at the end, which set
// the language and its texts from texts.json.
var language = "";
var texts = {};

// The text of a key, with `{name}` replaced by the value of that name.
function say(key, values) {
  return texts[key].replace(/\{(\w+)\}/g, (_, name) => values[name]);
}
