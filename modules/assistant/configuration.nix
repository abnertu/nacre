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
}:
pkgs.runCommand "quickshell-assistant"
  {
    settings = builtins.toJSON {
      inherit socket;
      noctalia = "${bin}/noctalia";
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
  }
  ''
    cp -r ${./quickshell} "$out"
    chmod u+w "$out" "$out/Texts.js"
    # In the repository, a link to the file that the overview uses too.
    rm "$out/Theme.qml"
    cp ${../quickshell/Theme.qml} "$out/Theme.qml"
    cp "$settingsPath" "$out/settings.json"
    cat "$textsPath" >> "$out/Texts.js"
  ''
