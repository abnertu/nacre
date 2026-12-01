# Vicinae: the launcher of the desktop session.
{ config, lib, ... }:
{
  # Off by default; the workstation role enables it.
  options.programs.vicinae.enable = lib.mkEnableOption "the Vicinae launcher";
  # Package inventory of logical names. modules/packages/catalog.nix maps them
  # and tells you how to change them. `required` lists the packages that a Nacre
  # unit, session, alias or configuration file starts or loads.
  config.packageInventory.vicinae = {
    enable = config.desktop.enable && config.programs.vicinae.enable;
    required = [ "vicinae" ];
  };
}
