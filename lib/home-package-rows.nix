# The package manifest rows that come from the homes, shared by both
# platforms: `homesOf` for the registry's Home Manager rows, Nacre's own home
# packages as required rows, and the packages that a home installs outside
# Nacre's entries, such as those of Home Manager programs, as `home` rows.
{
  lib,
  homeConfigurations,
  hostName,
  users,
  resolvedPackages,
}:
let
  homeOf = username: homeConfigurations."${username}@${hostName}".config.nacre;
  listed = lib.mapAttrs (username: _: (homeOf username).packages) users;
  unlisted = lib.mapAttrs (username: _: (homeOf username).homePackages) users;
  nixRow = name: owner: kind: homes: {
    inherit
      name
      owner
      kind
      homes
      ;
    native = null;
    manager = "home-manager";
    hold = false;
  };
in
rec {
  homesOf = name: builtins.attrNames (lib.filterAttrs (_: names: names ? ${name}) listed);
  ownRows = lib.mapAttrsToList (name: owner: nixRow name owner "required" (homesOf name)) (
    removeAttrs (lib.foldl' (a: b: a // b) { } (builtins.attrValues listed)) (
      builtins.attrNames resolvedPackages
    )
  );
  # A name can also have a registry row, such as the native login shell zsh.
  homeRows = map (
    name:
    nixRow name "home-manager" "home" (
      builtins.attrNames (lib.filterAttrs (_: names: builtins.elem name names) unlisted)
    )
  ) (lib.unique (lib.concatLists (builtins.attrValues unlisted)));
}
