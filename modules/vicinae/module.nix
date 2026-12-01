# Vicinae: the launcher of the desktop session.
{ config, lib, ... }:
{
  # Off by default; the workstation role enables it.
  options.programs.vicinae.enable = lib.mkEnableOption "the Vicinae launcher";
  config.arch.inventory.vicinae = {
    enable = config.desktop.enable && config.programs.vicinae.enable;
    aur.required = [ "vicinae-bin" ];
  };
}
