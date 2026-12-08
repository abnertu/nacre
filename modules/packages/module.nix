# The package registry: the machine option `packages.<name>`, the feature
# inventories, the catalog and their platform-neutral resolution.
{ config, lib, ... }:
let
  inherit (lib) mkOption types;
  packageName = types.strMatching "[a-z0-9@._+-]+";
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
      home = mkOption {
        type = types.bool;
        default = false;
        description = "Whether Home Manager installs the package into every home, on both platforms.";
      };
    };
  };

  profileRegistry = import ../../profiles;
  accounts = builtins.attrValues config.users.users;
  # A profile inventory applies while an account selects the profile; the
  # workstation profile also needs the desktop. The machine installs it.
  profileInventories = lib.mapAttrs' (
    name: profile:
    lib.nameValuePair "profile-${name}" (
      {
        enable =
          lib.any (account: account.profiles.${name}.enable) accounts
          && (name != "workstation" || config.desktop.enable);
      }
      // import profile.packages
    )
  ) (lib.filterAttrs (_: profile: profile ? packages) profileRegistry);
  catalog = config.packageCatalog;
  machine = config.packages;
  inventories = config.packageInventory;
  # Every inventory entry, with its owner and whether the owner requires it.
  offers = lib.concatLists (
    lib.mapAttrsToList (
      owner: inventory:
      map (name: {
        inherit owner name;
        inherit (inventory) enable;
        required = true;
      }) inventory.required
      ++ map (name: {
        inherit owner name;
        inherit (inventory) enable;
        required = false;
      }) inventory.defaults
    ) inventories
  );
  offersOf = lib.groupBy (offer: offer.name) offers;
  active = lib.filter (offer: offer.enable) offers;
  activeOf = lib.groupBy (offer: offer.name) active;
  names = lib.unique (map (offer: offer.name) active ++ builtins.attrNames machine);

  resolveArch = import ./resolve-arch.nix;

  resolve =
    name:
    let
      entry = machine.${name} or null;
      known = catalog.${name} or { };
      offered = offersOf.${name} or [ ];
      enabled = activeOf.${name} or [ ];
      requiredBy = map (offer: offer.owner) (lib.filter (offer: offer.required) enabled);
      platform =
        field: if entry != null && entry.${field} != null then entry.${field} else known.${field} or null;
    in
    {
      inherit name requiredBy;
      owners = lib.unique (map (offer: offer.owner) enabled);
      offeredBy = lib.unique (map (offer: offer.owner) offered);
      kind =
        if entry != null && entry.hold && !(entry.enable && entry.manage) then
          "hold-only"
        else if requiredBy != [ ] then
          "required"
        else if enabled != [ ] then
          "default"
        else
          "machine";
      install = entry == null || (entry.enable && entry.manage);
      hold = entry != null && entry.hold;
      arch = resolveArch name (platform "arch");
      nix = if lib.isString (platform "nix") then platform "nix" else name;
      archOnly = platform "nix" == false;
      # Home Manager installs the package into every home; else the platform does.
      home = known.home or false;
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
            hold = mkOption {
              type = types.bool;
              default = false;
              description = "Whether `nacre upgrade system` leaves the installed package at its version, as with pacman's --ignore.";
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
              description = "The nixpkgs attribute path, which NixOS installs. It replaces the catalog's mapping. Null uses the catalog's mapping, else the logical name.";
            };
          };
        }
      );
      default = { };
      example = {
        meld = { };
        yt-dlp.enable = false;
        linux = {
          manage = false;
          hold = true;
        };
      };
      description = ''
        Packages by logical name. An entry adds a package or changes a Nacre default.
        The platform installs each package: pacman, LizardByte or the AUR on Arch, the system on NixOS.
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
            required = mkOption {
              type = types.listOf packageName;
              default = [ ];
              description = "Logical names of the packages that the owner starts or loads. A machine cannot withdraw them.";
            };
            defaults = mkOption {
              type = types.listOf packageName;
              default = [ ];
              description = "Logical names of the packages that a machine may withdraw.";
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
      description = "Each declared package with its owners, kind, platform names and whether Home Manager installs it.";
    };
  };

  config = {
    packageInventory = profileInventories;
    resolvedPackages = lib.genAttrs names resolve;
  };
}
