# The logical names of the packages that Nacre installs into this home, with
# their owners (the operator command and the catalog's Home Manager packages),
# and the names of the packages that the home installs outside them. The
# generation carries both lists as nacre-packages.json and
# nacre-home-packages.json, so `nacre packages` compares names with the active
# generation, never store paths.
{ config, lib, ... }:
let
  listed = builtins.attrNames config.nacre.packages ++ map lib.getName config.nacre.installedPackages;
in
{
  options.nacre = {
    packages = lib.mkOption {
      type = lib.types.attrsOf lib.types.str;
      default = { };
      internal = true;
      description = "Logical names of the packages that Nacre installs into this home, with the owner of each.";
    };
    installedPackages = lib.mkOption {
      type = lib.types.listOf lib.types.package;
      internal = true;
      readOnly = true;
      description = "The derivations that Nacre's own package entries install into this home.";
    };
    homePackages = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      internal = true;
      readOnly = true;
      description = "Names of the packages in `home.packages` that no Nacre package entry installs, such as those of Home Manager programs.";
    };
  };
  config = {
    nacre.homePackages = lib.subtractLists listed (lib.unique (map lib.getName config.home.packages));
    home.extraBuilderCommands = ''
      cp ${builtins.toFile "nacre-packages.json" (builtins.toJSON (builtins.attrNames config.nacre.packages))} "$out/nacre-packages.json"
      cp ${builtins.toFile "nacre-home-packages.json" (builtins.toJSON config.nacre.homePackages)} "$out/nacre-home-packages.json"
    '';
  };
}
