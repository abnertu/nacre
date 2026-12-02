# Each login account's standalone Home Manager generation, embedded in the
# system and activated at boot and at each switch, as the Home Manager NixOS
# module does. The homes evaluate exactly as on Arch, and a system rollback
# rolls them back.
{ homeConfigurations, hostName }:
{
  config,
  lib,
  pkgs,
  ...
}:
let
  homes = lib.mapAttrs' (
    name: home: lib.nameValuePair (lib.removeSuffix "@${hostName}" name) home
  ) homeConfigurations;
  # Activation sees the user's systemd session when one runs.
  activate = pkgs.writeShellScript "nacre-home-activate" ''
    systemctl="${pkgs.systemd}/bin/systemctl"
    export XDG_RUNTIME_DIR=''${XDG_RUNTIME_DIR:-/run/user/$UID}
    eval "$(
      "$systemctl" --user show-environment 2>/dev/null \
        | ${pkgs.gnused}/bin/sed -En '/^(DBUS_SESSION_BUS_ADDRESS|DISPLAY|WAYLAND_DISPLAY|XAUTHORITY|XDG_RUNTIME_DIR)=/s/^/export /p'
    )"
    exec "$1/activate" --driver-version 0
  '';
in
{
  systemd.services = lib.mapAttrs' (
    username: home:
    let
      inherit (home) activationPackage;
    in
    lib.nameValuePair "nacre-home-${username}" {
      description = "Home Manager generation of ${username}";
      wantedBy = [ "multi-user.target" ];
      # Activation builds and links its profile with the Nix commands.
      path = [ config.nix.package ];
      wants = [ "nix-daemon.socket" ];
      after = [ "nix-daemon.socket" ];
      before = [ "systemd-user-sessions.service" ];
      # A new generation restarts the unit, which activates it.
      stopIfChanged = false;
      restartTriggers = [ activationPackage ];
      unitConfig.RequiresMountsFor = home.config.home.homeDirectory;
      environment.QT_QPA_PLATFORM = "offscreen";
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        TimeoutStartSec = "5m";
        User = username;
        ExecStart = "${activate} ${activationPackage}";
      };
    }
  ) homes;
}
