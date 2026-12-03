# Hyprland configuration projection and its UWSM entry point.
{
  config,
  lib,
  pkgs,
  nacreConfig,
  user ? { },
  ...
}:
let
  baseline = import ../../lib/home-baseline.nix lib;
  uwsm = "${nacreConfig.desktop.paths.bin}/uwsm";
  hyprlandPath = user.development.hyprlandPath or null;
  target = "${config.xdg.configHome}/hypr";
  files = [
    "application-style.conf"
    "hyprland.lua"
    "hyprtoolkit.conf"
  ];
  directories = [
    "lua"
    "profiles"
  ];
  runtimeFiles = [
    "noctalia.conf"
    "noctalia.lua"
  ];
  # lndir keeps these top-level links intact, including links to directories.
  # All source modes therefore have the same activation and withdrawal behavior.
  source =
    if hyprlandPath != null then
      pkgs.runCommand "hyprland-development" { entry = ./development-entry.lua; } ''
        mkdir -p "$out"
        cp -- "$entry" "$out/hyprland.lua"
        ln -s -- ${lib.escapeShellArg "${hyprlandPath}/hyprland.lua"} "$out/hyprland-source.lua"
        ln -s -- ${
          lib.escapeShellArgs (
            map (name: "${hyprlandPath}/${name}") (lib.remove "hyprland.lua" files ++ directories)
          )
        } "$out/"
      ''
    else
      pkgs.runCommand "hyprland-configuration"
        {
          src = if user.sources.hyprland or null != null then user.sources.hyprland else ./config;
        }
        ''
          mkdir -p "$out"
          shopt -s dotglob nullglob
          for entry in "$src"/*; do
            case "''${entry##*/}" in
              ${lib.concatStringsSep "|" runtimeFiles}) continue ;;
            esac
            ln -s -- "$entry" "$out/"
          done
        '';
in
{
  imports = [
    (import ../../lib/home/projection-safety.nix {
      targets = [ "hypr" ];
      activationName = "checkHyprProjection";
    })
  ];
  xdg.configFile."hypr" = baseline {
    inherit source;
    recursive = true;
  };

  home.activation.checkHyprRuntime = lib.hm.dag.entryBefore [ "checkLinkTargets" ] ''
    (
      target=${lib.escapeShellArg target}
      for path in "$target" ${lib.escapeShellArgs (map (name: "${target}/${name}") runtimeFiles)}; do
        if [[ -L "$path" ]]; then
          printf 'Refusing a Hyprland runtime symlink: %s\n' "$path" >&2
          exit 1
        fi
      done
      ${lib.optionalString (hyprlandPath != null) ''
        for path in ${lib.escapeShellArgs (map (name: "${hyprlandPath}/${name}") files)}; do
          if [[ ! -f "$path" ]]; then
            printf 'Missing Hyprland development file: %s\n' "$path" >&2
            exit 1
          fi
        done
        for path in ${lib.escapeShellArgs (map (name: "${hyprlandPath}/${name}") directories)}; do
          if [[ ! -d "$path" ]]; then
            printf 'Missing Hyprland development directory: %s\n' "$path" >&2
            exit 1
          fi
        done
      ''}
    )
  '';

  # Lines: a machine's .zprofile text adds to this start.
  home.file.".zprofile".text = ''
    if ${uwsm} check may-start; then
      exec ${uwsm} start hyprland.desktop
    fi
  '';
}
