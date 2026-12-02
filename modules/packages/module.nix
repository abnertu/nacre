# The package registry: the machine option `packages.<name>`, the feature
# inventories, the catalog and their platform-neutral resolution.
{ config, lib, ... }:
let
  inherit (lib) mkOption types;
  packageName = types.strMatching "[a-z0-9@._+-]+";
  source = types.enum [
    "native"
    "nix"
  ];
  # An Arch name: pacman, or the AUR package of a name or of the logical name.
  archName =
    extra:
    types.either packageName (
      types.attrTag (
        {
          aur = lib.mkOption {
            type = types.either packageName (types.enum [ true ]);
            description = "The AUR package. True means the logical name.";
          };
        }
        // extra
      )
    );
  catalogEntry = types.submodule {
    options = {
      arch = mkOption {
        type = types.nullOr (archName {
          lizardbyte = lib.mkOption {
            type = packageName;
            description = "The package in the managed LizardByte repository.";
          };
        });
        default = null;
        description = "The Arch package. Null means the pacman package of the logical name.";
      };
      nix = mkOption {
        type = types.nullOr (types.either types.str (types.enum [ false ]));
        default = null;
        description = "The nixpkgs attribute path. Null means the logical name. False marks an Arch-only package.";
      };
      distroOnly = mkOption {
        type = types.bool;
        default = false;
        description = "Whether only the distribution can install the package.";
      };
      nixOnly = mkOption {
        type = types.bool;
        default = false;
        description = "Whether no distribution package provides the package.";
      };
    };
  };
  inventoryEntry = types.coercedTo packageName (name: { inherit name; }) (
    types.submodule {
      options = {
        name = mkOption {
          type = packageName;
          description = "The logical package name.";
        };
        source = mkOption {
          type = types.nullOr source;
          default = null;
          description = "The default source. Null means native.";
        };
      };
    }
  );

  profileRegistry = import ../../profiles;
  accounts = builtins.attrValues config.users.users;
  # A profile inventory applies while an account selects the profile; the
  # workstation profile also needs the desktop.
  profileInventories = lib.mapAttrs' (
    name: profile:
    let
      list = import profile.packages;
      nix = map (entry: {
        name = entry;
        source = "nix";
      });
    in
    lib.nameValuePair "profile-${name}" {
      enable =
        lib.any (account: account.profiles.${name}.enable) accounts
        && (name != "workstation" || config.desktop.enable);
      profile = name;
      required = nix (list.required or [ ]);
      defaults = nix (list.defaults or [ ]);
    }
  ) (lib.filterAttrs (_: profile: profile ? packages) profileRegistry);
  catalog = config.packageCatalog;
  machine = config.packages;
  inventories = config.packageInventory;
  # Every inventory entry, with its owner and whether the owner requires it.
  offers = lib.concatLists (
    lib.mapAttrsToList (
      owner: inventory:
      map (entry: {
        inherit owner;
        inherit (entry) name;
        inherit (inventory) enable profile;
        required = true;
        source = if entry.source == null then "native" else entry.source;
      }) inventory.required
      ++ map (entry: {
        inherit owner;
        inherit (entry) name;
        inherit (inventory) enable profile;
        required = false;
        source = if entry.source == null then "native" else entry.source;
      }) inventory.defaults
    ) inventories
  );
  offersOf = lib.groupBy (offer: offer.name) offers;
  active = lib.filter (offer: offer.enable) offers;
  activeOf = lib.groupBy (offer: offer.name) active;
  names = lib.unique (map (offer: offer.name) active ++ builtins.attrNames machine);

  resolveArch =
    name: value:
    if value == null then
      {
        manager = "pacman";
        inherit name;
      }
    else if builtins.isString value then
      {
        manager = "pacman";
        name = value;
      }
    else if value ? aur then
      {
        manager = "aur";
        name = if value.aur == true then name else value.aur;
      }
    else
      {
        manager = "lizardbyte";
        name = value.lizardbyte;
      };

  resolve =
    name:
    let
      entry = machine.${name} or null;
      known = catalog.${name} or { };
      offered = offersOf.${name} or [ ];
      enabled = activeOf.${name} or [ ];
      requiredBy = map (offer: offer.owner) (lib.filter (offer: offer.required) enabled);
      # The inventory source: the enabled inventories first, then any other.
      inventorySource =
        if enabled != [ ] then
          (builtins.head enabled).source
        else if offered != [ ] then
          (builtins.head offered).source
        else
          "native";
      platform =
        field: if entry != null && entry.${field} != null then entry.${field} else known.${field} or null;
    in
    {
      inherit name requiredBy;
      owners = lib.unique (map (offer: offer.owner) enabled);
      offeredBy = lib.unique (map (offer: offer.owner) offered);
      inventorySources = lib.unique (map (offer: offer.source) offered);
      inherit inventorySource;
      kind =
        if entry != null && entry.hold && !(entry.enable && entry.manage) then
          "hold-only"
        else if requiredBy != [ ] then
          "required"
        else if enabled != [ ] then
          "default"
        else
          "machine";
      source = if entry != null && entry.source != null then entry.source else inventorySource;
      install = entry == null || (entry.enable && entry.manage);
      hold = entry != null && entry.hold;
      arch = resolveArch name (platform "arch");
      nix = if lib.isString (platform "nix") then platform "nix" else name;
      archOnly = platform "nix" == false;
      distroOnly = known.distroOnly or false;
      nixOnly = known.nixOnly or false;
      # The profiles whose homes receive a Nix package; null means every home.
      # Machine entries and feature inventories reach every home.
      profiles =
        if entry != null && enabled == [ ] || lib.any (offer: offer.profile == null) enabled then
          null
        else
          lib.unique (map (offer: offer.profile) enabled);
    };
in
{
  options = {
    packages = mkOption {
      type = types.attrsOf (
        types.submodule {
          options = {
            enable = mkOption {
              type = types.bool;
              default = true;
              description = "Whether to install the package. False withdraws a default package.";
            };
            manage = mkOption {
              type = types.bool;
              default = true;
              description = "Whether Nacre installs the package. False keeps only `hold`.";
            };
            source = mkOption {
              type = types.nullOr source;
              default = null;
              description = "The manager: `native` (the distribution) or `nix` (every home). Null keeps the inventory's source, else native.";
            };
            hold = mkOption {
              type = types.bool;
              default = false;
              description = "Whether `nacre upgrade system` leaves the installed native package at its version, as with pacman's --ignore.";
            };
            arch = mkOption {
              type = types.nullOr (archName { });
              default = null;
              example = {
                aur = "onlyoffice-bin";
              };
              description = "The Arch package: a pacman name or `{ aur = <name> | true; }`. It replaces the catalog's mapping. Null uses the catalog's mapping, else the logical name.";
            };
            nix = mkOption {
              type = types.nullOr types.str;
              default = null;
              example = "python3Packages.ipython";
              description = "The nixpkgs attribute path. It replaces the catalog's mapping. Null uses the catalog's mapping, else the logical name.";
            };
          };
        }
      );
      default = { };
      example = {
        remmina = { };
        yt-dlp.enable = false;
        ripgrep.source = "native";
        linux = {
          manage = false;
          hold = true;
        };
      };
      description = ''
        Packages by logical name. An entry adds a package or changes a Nacre default.
        Disabling or switching a package never removes an installed one.
      '';
    };

    packageInventory = mkOption {
      type = types.attrsOf (
        types.submodule {
          options = {
            enable = mkOption {
              type = types.bool;
              description = "Whether the owner of this inventory is enabled.";
            };
            profile = mkOption {
              type = types.nullOr types.str;
              default = null;
              description = "The profile whose homes receive the Nix entries. Null means every home.";
            };
            required = mkOption {
              type = types.listOf inventoryEntry;
              default = [ ];
              description = "Packages that the owner starts or loads. A machine cannot withdraw or switch them.";
            };
            defaults = mkOption {
              type = types.listOf inventoryEntry;
              default = [ ];
              description = "Packages that a machine may withdraw or switch.";
            };
          };
        }
      );
      default = { };
      internal = true;
      description = ''
        Package inventories by owner, registered whether or not they are enabled.
        A required package is one that a Nacre unit, session, alias or configuration file starts or loads.
      '';
    };

    packageCatalog = mkOption {
      type = types.attrsOf catalogEntry;
      default = import ./catalog.nix;
      readOnly = true;
      internal = true;
      description = "The platform names of logical packages.";
    };

    resolvedPackages = mkOption {
      type = types.attrsOf types.attrs;
      readOnly = true;
      internal = true;
      description = "Each declared package with its owners, kind, source and platform names.";
    };
  };

  config = {
    packageInventory = profileInventories;
    resolvedPackages = lib.genAttrs names resolve;
  };
}
