# Invariants that read the Arch realization: reserved and text paths under
# /etc, the package inventory of packaged units and package exclusions.
{ config, lib, ... }:
let
  etcNames = builtins.attrNames (lib.filterAttrs (_: entry: entry.enable) config.environment.etc);
  reserved = config.arch.etcReserved;
  isReserved =
    name:
    lib.any (
      path: if lib.hasSuffix "/" path then lib.hasPrefix path name || name + "/" == path else name == path
    ) reserved;
  badName =
    name:
    name == ""
    || lib.hasPrefix "/" name
    || lib.hasSuffix "/" name
    || lib.any (part: part == "" || part == "." || part == "..") (lib.splitString "/" name);
  # Paths that authored units and drop-ins render to, relative to /etc.
  unitPath =
    name: unit:
    if unit.overrideStrategy == "asDropin" then
      "systemd/system/${name}.d/overrides.conf"
    else
      "systemd/system/${name}";
  authoredUnits = lib.filterAttrs (_: unit: unit.enable && unit.text != null) config.systemd.units;
  underTextPath =
    name: lib.any (path: name == path || lib.hasPrefix "${path}/" name) config.arch.textPaths;
  etcAssertions = lib.concatMap (
    name:
    [
      {
        assertion = badName name || !isReserved name;
        message = "environment.etc.\"${name}\" names a path that another Nacre owner writes";
      }
    ]
    ++
      lib.optionals
        (builtins.elem config.environment.etc.${name}.kind [
          "source"
          "target"
        ])
        [
          {
            assertion = !underTextPath name;
            message = "environment.etc.\"${name}\" is at or under a path that an adapter reads as text; declare it with text";
          }
        ]
  ) etcNames;
  unitAssertions =
    lib.mapAttrsToList (name: unit: {
      assertion = !isReserved (unitPath name unit);
      message = "systemd.units.\"${name}\" renders a path that another Nacre owner writes";
    }) authoredUnits
    ++
      lib.mapAttrsToList
        (name: unit: {
          assertion = builtins.elem unit.package (
            config.arch.pacman ++ config.arch.aur ++ config.arch.lizardbyte
          );
          message = "systemd.units.\"${name}\".package must be in the Arch package inventory";
        })
        (
          lib.filterAttrs (
            _: unit:
            unit.enable && unit.text == null && unit.overrideStrategy != "asDropin" && unit.package != null
          ) config.systemd.units
        );
  inventories = builtins.attrValues config.arch.inventory;
  requiredBy =
    name:
    lib.attrNames (
      lib.filterAttrs (
        _: inventory:
        inventory.enable && builtins.elem name (inventory.pacman.required ++ inventory.aur.required)
      ) config.arch.inventory
    );
  offered = lib.concatMap (
    inventory: inventory.pacman.defaults ++ inventory.aur.defaults
  ) inventories;
  extra = config.packages.extra.pacman ++ config.packages.extra.aur;
  excludeAssertions = lib.concatMap (name: [
    {
      assertion = requiredBy name == [ ];
      message = "packages.exclude names ${name}, which ${lib.concatStringsSep ", " (requiredBy name)} requires";
    }
    {
      assertion = requiredBy name != [ ] || builtins.elem name offered;
      message = "packages.exclude names ${name}, which no Nacre inventory offers as a default";
    }
    {
      assertion = !builtins.elem name extra;
      message = "packages.exclude and packages.extra both name ${name}";
    }
  ]) config.packages.exclude;
in
{
  config = lib.mkIf (config.deployment.platform == "arch") {
    assertions = etcAssertions ++ unitAssertions ++ excludeAssertions;
  };
}
