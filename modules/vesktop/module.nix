# Vesktop: the Discord client of the desktop session.
{ config, lib, ... }:
{
  # Off by default; the workstation role enables it.
  options.programs.vesktop.enable = lib.mkEnableOption "the Vesktop Discord client";
  config.arch.inventory.vesktop = {
    enable = config.desktop.enable && config.programs.vesktop.enable;
    aur.required = [ "vesktop-bin" ];
  };
}
