# Render environment.etc entries and systemd.units into the entries that the
# engine converges (engine/schema.py Resources).
{ lib }:
{ files, units }:
let
  enabled = lib.filterAttrs (_: unit: unit.enable) units;
  dropin = unit: unit.overrideStrategy == "asDropin";
  unitPath =
    name: unit:
    if dropin unit then "systemd/system/${name}.d/overrides.conf" else "systemd/system/${name}";
  # Authored units and drop-ins become files beside environment.etc.
  unitFiles = lib.mapAttrsToList (name: unit: {
    name = unitPath name unit;
    path = "/etc/${unitPath name unit}";
    inherit (unit) text adopt restartIfChanged;
    replaces = [ ];
    source = null;
    target = null;
    mode = "0644";
    group = "root";
    unit = name;
    dropin = dropin unit;
  }) (lib.filterAttrs (_: unit: unit.text != null) enabled);
  etcFiles = lib.mapAttrsToList (name: entry: {
    inherit name;
    path = "/etc/${name}";
    text = entry.content;
    source = entry.sourcePath;
    target = if entry.kind == "target" then entry.target else null;
    inherit (entry) mode group adopt;
    replaces = entry.replaces or [ ];
    unit = null;
    dropin = false;
    restartIfChanged = false;
  }) (lib.filterAttrs (_: entry: entry.enable && entry.kind != null) files);
  hash =
    values: if values == [ ] then null else builtins.hashString "sha256" (builtins.toJSON values);
in
{
  etc = etcFiles ++ unitFiles;
  units = lib.mapAttrsToList (name: unit: {
    inherit name;
    package = if unit.text == null then unit.package else null;
    # A packaged unit always runs; an authored one only when a target wants it.
    start = unit.text == null || unit.wantedBy != [ ];
    triggers = hash unit.restartTriggers;
    reloads = hash unit.reloadTriggers;
    inherit (unit) restartIfChanged;
  }) (lib.filterAttrs (_: unit: !dropin unit) enabled);
}
