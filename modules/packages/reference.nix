# The package reference: each inventory entry, enabled or not, and each
# catalog entry that no inventory offers, as one Markdown table.
{
  lib,
  # An evaluated configuration; every inventory registers whatever it enables.
  config,
}:
let
  catalog = config.packageCatalog;
  archName =
    name:
    let
      value = catalog.${name}.arch or null;
    in
    if (catalog.${name}.nixOnly or false) then
      "-"
    else if value == null then
      "`${name}`"
    else if builtins.isString value then
      "`${value}`"
    else if value ? aur then
      "`${if value.aur == true then name else value.aur}` (AUR)"
    else
      "`${value.lizardbyte}` (LizardByte)";
  flag = value: if value then "yes" else "";
  row = name: owner: kind: source: {
    inherit name owner;
    cells = [
      "`${name}`"
      owner
      kind
      source
      (archName name)
      (flag (catalog.${name}.distroOnly or false))
      (flag (catalog.${name}.nixOnly or false))
    ];
  };
  entries =
    kind: owner: list:
    map (
      entry: row entry.name owner kind (if entry.source == null then "native" else entry.source)
    ) list;
  inventoryRows = lib.concatLists (
    lib.mapAttrsToList (
      owner: inventory:
      entries "required" owner inventory.required ++ entries "default" owner inventory.defaults
    ) config.packageInventory
  );
  offered = map (entry: entry.name) inventoryRows;
  catalogRows = map (name: row name "-" "-" "-") (
    builtins.filter (name: !builtins.elem name offered) (builtins.attrNames catalog)
  );
  sorted = lib.sort (a: b: if a.name == b.name then a.owner < b.owner else a.name < b.name) (
    inventoryRows ++ catalogRows
  );
  line = cells: "| ${lib.concatStringsSep " | " cells} |\n";
in
''
  # Package reference

  Generated from `modules/packages` by `just docs`. Do not edit it.
  Each row is one inventory entry, or a catalog entry that no inventory offers.
  A machine can withdraw or switch a `default` entry, but not a `required` one.
  The Arch name is a pacman package unless it names the AUR or LizardByte.

''
+ line [
  "Name"
  "Owner"
  "Kind"
  "Default source"
  "Arch name"
  "Distro-only"
  "Nix-only"
]
+ line [
  "---"
  "---"
  "---"
  "---"
  "---"
  "---"
  "---"
]
+ lib.concatMapStrings (entry: line entry.cells) sorted
