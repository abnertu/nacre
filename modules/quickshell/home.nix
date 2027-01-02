# What the Quickshell configurations of Forma share: Theme.qml, which each of
# them links, and the file with the colors that it reads.
{ lib, formaConfig, ... }:
let
  baseline = import ../../lib/baseline.nix lib;
  inherit (formaConfig.desktop) assistant overview;
in
lib.mkIf (assistant.enable || overview.enable) {
  # Noctalia renders the file at each change of the theme.
  xdg.configFile."noctalia/nix-config-overview.toml" = baseline.tree {
    text = ''
      [theme.templates.user.nix-config-overview]
      input_path = "${./theme.template}"
      output_path = "$XDG_STATE_HOME/nix-config/overview-theme.json"
    '';
  };
}
