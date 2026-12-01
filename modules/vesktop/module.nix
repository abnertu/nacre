# Vesktop: the Discord client of the desktop session.
{ config, lib, ... }:
{
  # Off by default; the workstation role enables it.
  options.programs.vesktop.enable = lib.mkEnableOption "the Vesktop Discord client";
  # Package inventory of logical names. modules/packages/catalog.nix maps them
  # and tells you how to change them. `required` lists the packages that a Nacre
  # unit, session, alias or configuration file starts or loads.
  config.packageInventory.vesktop = {
    enable = config.desktop.enable && config.programs.vesktop.enable;
    required = [ "vesktop" ];
  };
}
