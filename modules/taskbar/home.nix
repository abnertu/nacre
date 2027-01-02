# The Noctalia plugin with the taskbar and workspaces widgets.
{
  lib,
  pkgs,
  formaConfig,
  ...
}:
let
  inherit (formaConfig.desktop) paths taskbar;
in
lib.mkIf taskbar.enable {
  workstation.noctalia.plugins.taskbar = pkgs.runCommand "noctalia-taskbar" { } ''
    cp -r --no-preserve=mode ${./plugin/taskbar} "$out"
    cat > "$out/paths.luau" <<'EOF'
    return {
      hyprctl = "${paths.bin}/hyprctl",
      python = "${lib.getExe pkgs.python3}",
      scene = "${./scene.py}",
      uwsm = "${paths.bin}/uwsm",
    }
    EOF
  '';
}
