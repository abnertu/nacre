# The desktop session starts the native Noctalia shell.
{ config, ... }:
{
  # Package inventory of logical names. modules/packages/catalog.nix maps them
  # and tells you how to change them. `required` lists the packages that a Nacre
  # unit, session, alias or configuration file starts or loads.
  config.packageInventory.noctalia = {
    enable = config.desktop.enable;
    required = [ "noctalia" ];
  };
}
