# The desktop session starts the native Noctalia shell.
{ config, ... }:
{
  config.arch.inventory.noctalia = {
    enable = config.desktop.enable;
    pacman.required = [ "noctalia" ];
  };
}
