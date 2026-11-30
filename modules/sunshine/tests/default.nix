{ pkgs, home-manager }:
let
  inherit (pkgs) lib;
  unit = "app-dev.lizardbyte.app.Sunshine";
  home =
    desktopOnly:
    (home-manager.lib.homeManagerConfiguration {
      inherit pkgs;
      extraSpecialArgs = {
        user.modules = [ ];
        capabilities = {
          desktop.enable = true;
          programs.sunshine = {
            enable = true;
            inherit desktopOnly;
          };
        };
      };
      modules = [
        ../home.nix
        {
          home = {
            username = "fixture";
            homeDirectory = "/home/fixture";
            stateVersion = "26.05";
          };
          systemd.user.startServices = "sd-switch";
        }
      ];
    }).activationPackage;
in
pkgs.testers.runNixOSTest {
  name = "sunshine-profiles";
  nodes.machine = {
    virtualisation.additionalPaths = [
      (home true)
      (home false)
    ];
    users.users.fixture = {
      isNormalUser = true;
      uid = 1000;
      linger = true;
    };
    environment.systemPackages = [
      pkgs.openssl
      pkgs.python3
    ];
    systemd.tmpfiles.rules = [ "L+ /usr/bin/sunshine - - - - ${lib.getExe pkgs.sunshine}" ];
    systemd.user.services.fixture-display = {
      description = "Disposable X server";
      serviceConfig.ExecStart = "${pkgs.xorg-server}/bin/Xvfb :99 -screen 0 1280x720x24 -ac -nolisten tcp";
    };
    systemd.user.services.${unit} = {
      description = "Native Sunshine service fixture";
      after = [ "fixture-display.service" ];
      wants = [ "fixture-display.service" ];
      environment.DISPLAY = ":99";
      serviceConfig = {
        ExecStart = lib.getExe pkgs.sunshine;
        Restart = "on-failure";
      };
    };
  };
  testScript = ''
    machine.start()
    machine.wait_for_unit("user@1000.service")
    prefix = "runuser -u fixture -- env HOME=/home/fixture USER=fixture XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus "
    def user(command):
        return machine.succeed(prefix + command)
    apps = "python3 ${./check_apps.py} "
    user(apps + "prepare")
    user("systemctl --user start ${unit}.service")
    user(apps + "'Fixture original'")
    paths = "/home/fixture/.config/sunshine/{sunshine.conf,apps.json,sunshine_state.json}"
    machine.succeed(f"sha256sum {paths} > /tmp/sunshine-originals")
    user("VERBOSE=1 ${home true}/activate --driver-version 0 2>&1")
    user(apps + "Desktop")
    user("${home false}/activate --driver-version 0 2>&1")
    user(apps + "'Fixture original'")
    machine.succeed("sha256sum -c /tmp/sunshine-originals")
  '';
}
