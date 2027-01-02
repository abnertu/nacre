# The configuration directory of the overview, as `quickshell -c overview` reads
# it: the QML files, and the values that Nix decides in settings.json.
{
  pkgs,
  # The program directory of the platform.
  bin,
  # desktop.overview.layout
  layout,
}:
pkgs.runCommand "quickshell-configuration"
  {
    settings = builtins.toJSON {
      inherit layout;
      noctalia = "${bin}/noctalia";
    };
    passAsFile = [ "settings" ];
  }
  ''
    mkdir "$out"
    cp -r ${./quickshell} "$out/overview"
    chmod u+w "$out/overview"
    # In the repository, a link to the file that the assistant uses too.
    rm "$out/overview/Theme.qml"
    cp ${../quickshell/Theme.qml} "$out/overview/Theme.qml"
    cp "$settingsPath" "$out/overview/settings.json"
  ''
