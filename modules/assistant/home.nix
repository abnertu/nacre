# The files of the panel. The graphical-session switch starts its unit
# (modules/graphical-session/home.nix).
{
  lib,
  pkgs,
  formaConfig,
  ...
}:
let
  baseline = import ../../lib/baseline.nix lib;
  inherit (formaConfig.desktop) assistant paths;
in
lib.mkIf assistant.enable {
  xdg.configFile."quickshell/assistant".source = baseline.value (
    import ./configuration.nix {
      inherit pkgs;
      inherit (paths) bin;
      inherit (assistant) socket language voice;
    }
  );
  workstation.noctalia.plugins.assistant = pkgs.runCommand "noctalia-assistant" { } ''
    cp -r --no-preserve=mode ${./plugin/assistant} "$out"
    cp ${
      pkgs.writeText "settings.luau" (
        "return "
        + lib.generators.toLua { } {
          hyprctl = "${paths.bin}/hyprctl";
          texts = (lib.importJSON ./texts.json).${assistant.language};
        }
      )
    } "$out/settings.luau"
  '';
}
