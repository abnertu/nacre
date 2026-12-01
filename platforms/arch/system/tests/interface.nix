# Interface tests of the system settings: type errors in the managed settings
# options, and the manifest files they produce. The cross-field rules are
# message cases in checks/configuration.nix.
{
  lib,
  pkgs,
  inputs,
}:
let
  fixtures = import ../../../../checks/lib.nix { inherit inputs lib; };
  evaluate = module: fixtures.evaluate [ module ];
  valid = module: (builtins.tryEval (evaluate module).checked).success;
  optional = import ../default.nix {
    inherit lib pkgs;
    hostName = "fixture";
    config =
      (evaluate {
        services.timesyncd.servers = [ "ntp.example.test" ];
        services.journald = {
          storage = "persistent";
          systemMaxUseMiB = 1024;
          maxRetentionDays = 30;
        };
        services.logind = {
          powerKey = "ignore";
          lidSwitch = null;
        };
      }).checked.system.settings;
  };
in
assert optional.files.timesyncd == "[Time]\nNTP=ntp.example.test\n";
assert
  optional.files.journald
  == "[Journal]\nMaxRetentionSec=30day\nStorage=persistent\nSystemMaxUse=1024M\n";
assert optional.files.logind == "[Login]\nHandlePowerKey=ignore\n";
assert optional.trimDropin == "[Timer]\nPersistent=false\n";
assert valid { };
assert valid {
  i18n = {
    generated = [ "en_US.UTF-8" ];
    lang = "en_US.UTF-8";
  };
};
assert lib.all (override: !(valid { networking.hotspot = override; })) [
  { password = "forbidden-fixture-field"; }
  { address = "999.0.2.1/24"; }
  { address = "192.0.2.1/32"; }
  { interface = "../bad"; }
];
assert lib.all (value: !(valid value)) [
  {
    i18n = {
      generated = [ "C" ];
      lang = "C";
    };
  }
  { time.timeZone = "../../secret"; }
  { time.timeZone = "/etc/localtime"; }
  { time.timeZone = "Asia/Taipei\n"; }
  { services.timesyncd.provider = "chrony"; }
  { services.timesyncd.servers = [ "$(secret)" ]; }
  { services.journald.systemMaxUseMiB = 0; }
  { services.journald.maxRetentionDays = -1; }
  { console.keymap = "../us"; }
  {
    networking.firewall.rules = [
      {
        protocol = "tcp";
        fromPort = 0;
      }
    ];
  }
  { networking.firewall.incoming = "allow"; }
  { networking.firewall.command = "ufw reset"; }
];
true
