# OpenRazer runs only in a graphical session; homes and platforms read the
# derived value instead of repeating the rule.
{ config, lib, ... }:
{
  options.hardware.openrazer.active = lib.mkOption {
    type = lib.types.bool;
    readOnly = true;
    internal = true;
    description = "Whether OpenRazer is enabled with the desktop.";
  };
  config.hardware.openrazer.active = config.hardware.openrazer.enable && config.desktop.enable;
}
