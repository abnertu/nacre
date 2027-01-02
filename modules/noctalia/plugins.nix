# The Noctalia plugins of Forma. The bar layout belongs to the operator, so Forma
# only installs and enables each plugin. A file of Noctalia that sets the list of
# enabled plugins replaces an earlier list, so one file holds all of them.
{ config, lib, ... }:
let
  baseline = import ../../lib/baseline.nix lib;
  cfg = config.workstation.noctalia;
  files = lib.mapAttrs' (name: source: {
    name = "noctalia/plugins/${name}";
    # Home Manager makes each link again at every activation. With `recursive`,
    # Noctalia would reload each script then, also an unchanged one.
    value.source = baseline.value source;
  }) cfg.plugins;
in
{
  options.workstation.noctalia = {
    plugins = lib.mkOption {
      type = lib.types.attrsOf lib.types.package;
      default = { };
      internal = true;
      description = "The plugins of the enabled features, by the name after `forma/` in the ID.";
    };
    pluginIds = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      readOnly = true;
      internal = true;
      default = map (name: "forma/${name}") (builtins.attrNames cfg.plugins);
      description = "The ID of each plugin in `plugins`.";
    };
  };
  config = lib.mkIf (cfg.plugins != { }) {
    xdg.dataFile = files;
    # Noctalia does not see a new target of the link to the directory.
    systemd.user.services.noctalia.Unit.X-Restart-Triggers = map (
      file: "${config.xdg.dataFile.${file}.source}"
    ) (builtins.attrNames files);
    # A [[plugins.source]] here would replace the two sources of Noctalia.
    xdg.configFile."noctalia/nix-config-plugins.toml" = baseline.tree {
      text = ''
        [plugins]
        enabled = ${builtins.toJSON cfg.pluginIds}
      '';
    };
  };
}
