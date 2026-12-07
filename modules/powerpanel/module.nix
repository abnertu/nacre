# Arch contributions of PowerPanel: package, configuration and service.
{ config, lib, ... }:
let
  baseline = (import ../../lib/baseline.nix lib).value;
  enable = config.services.powerpanel.enable;
in
{
  options.services.powerpanel = import ./options.nix { inherit lib; };
  config.environment.etc."pwrstatd.conf" = lib.mkIf enable {
    text = import ./default.nix {
      inherit lib;
      config = config.services.powerpanel;
    };
    adopt = baseline true;
  };
  # pwrstatd reads its configuration only when it starts.
  config.systemd.services.pwrstatd = lib.mkIf enable {
    package = "powerpanel";
    restartTriggers = [ config.environment.etc."pwrstatd.conf".trigger ];
  };
  # Package inventory of logical names. modules/packages/catalog.nix maps them
  # and tells you how to change them. `required` lists the packages that a Nacre
  # unit, session, alias or configuration file starts or loads.
  config.packageInventory.powerpanel = {
    inherit enable;
    required = [ "powerpanel" ];
  };
  config.deployment.groups = lib.optional enable "power";
}
