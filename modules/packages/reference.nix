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
    "`${arch.name}`${repository.${arch.manager}}";
  flag = value: if value then "yes" else "";
  row = name: owner: kind: {
    inherit name owner;
    cells = [
      "`${name}`"
      owner
      kind
      (archName name)
      (flag (catalog.${name}.home or false))
    ];
  };
  entries =
    kind: owner: list:
    map (name: row name owner kind) list;
  inventoryRows = lib.concatLists (
    lib.mapAttrsToList (
      owner: inventory:
      entries "required" owner inventory.required ++ entries "default" owner inventory.defaults
    ) config.packageInventory
  );
  offered = map (entry: entry.name) inventoryRows;
  catalogRows = map (name: row name "-" "-") (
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
  A machine can withdraw a `default` entry, but not a `required` one.
  The Arch name is a pacman package unless it names the AUR or LizardByte.
  Home Manager installs a package with `yes` into every home, on Arch and on NixOS.
  Its Arch name is the pacman package that `nacre packages` reports as a duplicate.

''
+ line [
  "Name"
  "Owner"
  "Kind"
  "Arch name"
  "Home Manager"
]
+ line [
  "---"
  "---"
  "---"
  "---"
  "---"
]
+ lib.concatMapStrings (entry: line entry.cells) sorted
