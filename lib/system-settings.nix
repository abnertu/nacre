# Evaluate raw native settings against system-settings-options.nix. A
# configuration supplies them from its managed settings.
{
  lib,
  config ? null,
  raw ? null,
}:
let
  setting = value: if value.enable then builtins.removeAttrs value [ "enable" ] else null;
  fromConfiguration = cfg: {
    hostname.enable = cfg.networking.hostname.enable;
    firewall = setting cfg.networking.firewall;
    hotspot = if cfg.networking.networkmanager.enable then setting cfg.networking.hotspot else null;
    locale = setting cfg.i18n;
    timeZone = if cfg.time.enable then cfg.time.timeZone else null;
    console = setting cfg.console;
    timeSync = setting cfg.services.timesyncd;
    journal = setting cfg.services.journald;
    power = setting cfg.services.logind;
    trim = if cfg.services.fstrim.enable then { enable = true; } else null;
  };
  result =
    (lib.evalModules {
      modules = [
        { options = import ./system-settings-options.nix { inherit lib; }; }
        (
          if raw != null then
            raw
          else if config != null then
            fromConfiguration config
          else
            { }
        )
      ];
    }).config;
  hotspotAddressValid =
    if result.hotspot == null then
      true
    else
      let
        parts = lib.splitString "/" result.hotspot.address;
        prefix = builtins.fromJSON (builtins.elemAt parts 1);
        address = lib.foldl' (acc: value: acc * 256 + builtins.fromJSON value) 0 (
          lib.splitString "." (builtins.head parts)
        );
        size = lib.foldl' (acc: _: acc * 2) 1 (lib.range 1 (32 - prefix));
        offset = lib.mod address size;
      in
      offset != 0 && offset != size - 1;
in
assert lib.assertMsg hotspotAddressValid "hotspot requires a usable host address";
assert lib.assertMsg (
  result.hotspot == null || result.hotspot.interface != result.hotspot.uplink
) "hotspot and uplink must differ";
assert lib.assertMsg (
  result.hotspot == null
  || (
    if result.hotspot.band == "bg" then result.hotspot.channel <= 14 else result.hotspot.channel > 14
  )
) "hotspot channel does not match band";
assert lib.assertMsg (
  result.locale == null || builtins.elem result.locale.lang result.locale.generated
) "LANG must be generated";
assert lib.assertMsg (
  result.locale == null || lib.unique result.locale.generated == result.locale.generated
) "duplicate generated locales";
assert lib.assertMsg (
  result.power == null || result.power.powerKey != null || result.power.lidSwitch != null
) "power must select an event";
assert lib.assertMsg (
  result.firewall == null
  || lib.all (r: r.toPort == null || r.toPort >= r.fromPort) result.firewall.rules
) "invalid firewall port range";
assert lib.assertMsg (
  result.firewall == null || lib.unique result.firewall.rules == result.firewall.rules
) "duplicate firewall rules";
builtins.deepSeq result result
