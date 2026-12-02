# The managed native settings. An unmanaged setting keeps the NixOS default.
# The firewall comes from .blueprints/nftables-firewall.md.
{ checked, hostName }:
{ lib, ... }:
let
  settings = checked.system.settings;
  present = value: value != null;
  inherit (settings) journal power;
  mib = value: if value == null then null else "${toString value}M";
in
lib.mkMerge [
  { networking.hostName = lib.mkIf settings.hostname.enable hostName; }
  (lib.mkIf (present settings.timeZone) { time.timeZone = settings.timeZone; })
  (lib.mkIf (present settings.locale) {
    i18n.defaultLocale = settings.locale.lang;
    i18n.supportedLocales = map (
      locale: "${locale}/${lib.last (lib.splitString "." locale)}"
    ) settings.locale.generated;
  })
  (lib.mkIf (present settings.console) {
    console.keyMap = settings.console.keymap;
    console.font = lib.mkIf (present settings.console.font) settings.console.font;
  })
  (lib.mkIf (present settings.timeSync) {
    services.timesyncd.enable = true;
    services.timesyncd.servers = lib.mkIf (settings.timeSync.servers != [ ]) settings.timeSync.servers;
  })
  (lib.mkIf (present journal) {
    services.journald.storage = journal.storage;
    services.journald.extraConfig = lib.concatStrings (
      lib.mapAttrsToList (key: value: "${key}=${value}\n") (
        lib.filterAttrs (_: present) {
          SystemMaxUse = mib journal.systemMaxUseMiB;
          SystemKeepFree = mib journal.systemKeepFreeMiB;
          RuntimeMaxUse = mib journal.runtimeMaxUseMiB;
          MaxRetentionSec =
            if journal.maxRetentionDays == null then null else "${toString journal.maxRetentionDays}day";
        }
      )
    );
  })
  (lib.mkIf (present power) {
    services.logind.settings.Login = lib.filterAttrs (_: present) {
      HandlePowerKey = power.powerKey;
      HandleLidSwitch = power.lidSwitch;
    };
  })
  (lib.mkIf (present settings.trim) {
    services.fstrim.enable = true;
    # As on Arch: no catch-up run after a missed interval.
    systemd.timers.fstrim.timerConfig.Persistent = false;
  })
]
