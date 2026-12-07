# The programs.ai options and the AUR packages of the enabled AI tools.
{ config, lib, ... }:
let
  cfg = config.programs.ai;
  packages = import ./packages.nix;
in
{
  imports = [
  ];
  options.programs.ai = import ./options.nix { inherit lib; };
  # interface.nix evaluates programs.ai as a module, so the result lives outside it.
  options.ai.resolved = lib.mkOption {
    type = lib.types.attrs;
    readOnly = true;
    internal = true;
    default = import ./interface.nix {
      inherit lib;
      raw = cfg;
    };
    description = "The typed AI configuration: programs.ai validated, with profile presets from the model inventory.";
  };
  # Package inventory of logical names. modules/packages/catalog.nix maps them
  # and tells you how to change them. `required` lists the packages that a Nacre
  # unit, session, alias or configuration file starts or loads.
  config.packageInventory = {
    codex = {
      enable = cfg.enable && cfg.codex.enable;
      required = packages.codex;
    };
    claude = {
      enable = cfg.enable && cfg.claude.enable;
      required = packages.claude;
    };
    claude-desktop = {
      enable = cfg.enable && cfg.claudeDesktop.enable && config.desktop.enable;
      required = packages.claudeDesktop;
    };
  };
}
