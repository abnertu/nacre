{ config, lib, ... }:
{
  options.programs.sunshine = {
    enable = lib.mkEnableOption "the Sunshine game-streaming host";
    desktopOnly = lib.mkEnableOption "a Sunshine app list with only the desktop";
  };

  config = lib.mkIf (config.desktop.enable && config.programs.sunshine.enable) {
    arch.lizardbyte = [ "sunshine" ];
    arch.userServices = [ "app-dev.lizardbyte.app.Sunshine.service" ];
  };
}
