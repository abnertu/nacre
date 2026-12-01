# The logical names of this home's Nix packages, with their owners. The
# generation carries the names as nacre-packages.json, so `nacre packages`
# compares names with the active generation, never store paths.
{ config, lib, ... }:
{
  options.nacre.packages = lib.mkOption {
    type = lib.types.attrsOf lib.types.str;
    default = { };
    internal = true;
    description = "Logical names of the Nix packages that this home installs, with the owner of each.";
  };
  config.home.extraBuilderCommands = ''
    cp ${builtins.toFile "nacre-packages.json" (builtins.toJSON (builtins.attrNames config.nacre.packages))} "$out/nacre-packages.json"
  '';
}
