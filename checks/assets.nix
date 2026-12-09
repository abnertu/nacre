# Syntax of the projected home assets: JSON, the overview QML and JavaScript.
{ pkgs }:
pkgs.runCommand "home-source-assets"
  {
    nativeBuildInputs = [
      pkgs.nodejs
      pkgs.jq
      pkgs.findutils
      pkgs.gnused
      pkgs.qt6.qtdeclarative
    ];
  }
  ''
    find ${../files/home}/.config ${../modules/vesktop/defaults} -name '*.json' -exec jq empty {} +
    find ${../modules/overview/config} -name '*.qml' -exec qmlformat {} + >/dev/null 2>&1
    find ${../modules/overview/config} -name '*.js' | while read -r file; do
      sed 's/^\.pragma library$//' "$file" | node --check >/dev/null
    done
    echo "Tracked JSON, overview QML and JavaScript syntax passed."
    touch "$out"
  ''
