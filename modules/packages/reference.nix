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
      arch = import ./resolve-arch.nix name (catalog.${name}.arch or null);
      repository = {
        pacman = "";
        aur = " (AUR)";
        lizardbyte = " (LizardByte)";
      };
    in
    if (catalog.${name}.nixOnly or false) then "-" else "`${arch.name}`${repository.${arch.manager}}";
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
    map (entry: row entry.name owner kind entry.source) list;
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
