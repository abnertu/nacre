# Reviewed Noctalia preferences and the noctalia-config sync tool.
{
  config,
  lib,
  pkgs,
  nacreConfig,
  user,
  inputs,
  ...
}:
let
  cfg = config.workstation.noctalia;
  adapterPython = inputs.nix-adapter.packages.${pkgs.stdenv.hostPlatform.system}.adapterPython;
  preferences = pkgs.runCommand "noctalia-preferences" { } ''
    mkdir -p "$out"
    ${adapterPython}/bin/python ${./policy.py} ${cfg.baselineFile} "$out/config.toml" \
      ${lib.optionalString (cfg.preferencesFile != null) (lib.escapeShellArg "${cfg.preferencesFile}")}
  '';
in
{
  options.workstation.noctalia = {
    baselineFile = lib.mkOption {
      type = lib.types.path;
      default = ./defaults.toml;
      readOnly = true;
      internal = true;
      description = "Public Noctalia baseline that comes with Nacre.";
    };
    preferencesFile = lib.mkOption {
      type = lib.types.nullOr lib.types.path;
      default = null;
      description = "Reviewed Noctalia preferences that override Nacre's public defaults. Null uses the defaults alone.";
    };
  };
  config = lib.mkIf (builtins.elem "noctalia-config" user.modules) {
    xdg.configFile."noctalia/config.toml".source = "${preferences}/config.toml";
    nacre.packages.noctalia-config = "noctalia";
    home.packages = [
      (import ./package.nix {
        inherit pkgs adapterPython;
        username = config.home.username;
        homeConfiguration = "${config.home.username}@${nacreConfig.networking.hostname.name}";
        systemBin = nacreConfig.desktop.paths.bin;
        inherit (nacreConfig.deployment) platform;
      })
    ];
  };
}
