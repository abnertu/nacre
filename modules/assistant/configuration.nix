# The configuration directory of the panel, as `quickshell -c assistant` reads
# it: the QML files, and the values that Nix decides in settings.json.
{
  pkgs,
  # The program directory of the platform.
  bin,
  # desktop.assistant.socket
  socket,
  # desktop.assistant.language
  language,
  # desktop.assistant.voice
  voice,
}:
let
  inherit (pkgs) lib;
  shader = voice.input.enable && voice.gpu;
  soft = voice.input.enable && !voice.gpu;
in
pkgs.runCommand "quickshell-assistant"
  {
    settings = builtins.toJSON {
      inherit socket;
      # The key and the cloud, or null without speech.
      voice = if voice.input.enable then { inherit (voice) gpu; } else null;
      noctalia = "${bin}/noctalia";
      quickshell = "${bin}/quickshell";
      uwsm = "${bin}/uwsm";
      xdgOpen = "${bin}/xdg-open";
    };
    texts = ''
      language = ${builtins.toJSON language};
      texts = ${builtins.toJSON (pkgs.lib.importJSON ./texts.json).${language}};
    '';
    passAsFile = [
      "settings"
      "texts"
    ];
    nativeBuildInputs = lib.optional soft pkgs.python3 ++ lib.optional shader pkgs.qt6.qtshadertools;
  }
  ''
    cp -r ${./quickshell} "$out"
    chmod u+w "$out" "$out/Texts.js"
    # In the repository, a link to the file that the overview uses too.
    rm "$out/Theme.qml"
    cp ${../quickshell/Theme.qml} "$out/Theme.qml"
    cp "$settingsPath" "$out/settings.json"
    cat "$textsPath" >> "$out/Texts.js"
    ${lib.optionalString soft ''python3 ${./masks.py} > "$out/masks.json"''}
    ${lib.optionalString shader ''
      qsb --glsl "300 es,120,150" -o "$out/cloud.frag.qsb" "$out/cloud.frag"
    ''}
  ''
