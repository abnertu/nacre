{ config, lib, ... }:
{
  options.programs.sunshine = {
    enable = lib.mkEnableOption "the Sunshine game-streaming host";
    desktopOnly = lib.mkEnableOption "a Sunshine app list with only the desktop";
  };

  config = lib.mkIf (config.desktop.enable && config.programs.sunshine.enable) {
    arch.lizardbyte = [ "sunshine" ];
    systemd.user.enabledUnits = [ "app-dev.lizardbyte.app.Sunshine.service" ];
    # Sunshine captures the display through KMS.
    security.fileCapabilities = [
      {
        path = "/usr/bin/sunshine";
        capability = "cap_sys_admin=p";
        package = "sunshine";
      }
    ];
  };
}
