# Herdr, with herdr-compose: the pcw command and the Herdr plugin that run
# separate services for each Git worktree.
{
  config,
  inputs,
  lib,
  pkgs,
  user,
  ...
}:
let
  baseline = (import ../../lib/baseline.nix lib).value;
  checkout = "${config.xdg.dataHome}/herdr-compose";
  herdr = lib.getExe pkgs.herdr;
in
{
  # Herdr keeps its plugin registry in the same directory, so link only the file.
  xdg.configFile."herdr/config.toml".source = baseline ../../files/home/.config/herdr/config.toml;

  # The command and the plugin use this one directory, so a development link
  # replaces both.
  xdg.dataFile."herdr-compose".source = baseline inputs.herdr-compose;
  home.file.".local/bin/pcw".source = baseline (
    config.lib.file.mkOutOfStoreSymlink "${checkout}/pcw"
  );

  # The base profile supplies this entry already.
  home.sessionPath = lib.mkIf (!builtins.elem "base" user.profiles) [ "$HOME/.local/bin" ];

  # Herdr stores the resolved store path, so each generation links the plugin
  # again. A plain link also enables the plugin, against the operator's choice.
  home.activation.linkHerdrPlugin = lib.hm.dag.entryAfter [ "linkGeneration" ] ''
    linkHerdrPlugin() {
      local -x XDG_CONFIG_HOME=${lib.escapeShellArg config.xdg.configHome}
      local plugins state=--enabled
      plugins=$(${herdr} plugin list --json)
      if ${lib.getExe pkgs.jq} --exit-status '
        any(.result.plugins[]; .plugin_id == "herdr-compose" and (.enabled | not))
      ' <<<"$plugins" >/dev/null; then
        state=--disabled
      fi
      run --quiet ${herdr} plugin link ${lib.escapeShellArg checkout} "$state"
    }
    linkHerdrPlugin
  '';
}
