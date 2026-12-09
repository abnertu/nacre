# Packages that only the full container generation declares. The withdrawal
# generation leaves this module out, so its update removes them.
{ lib, ... }:
let
  fixtureLock = builtins.fromJSON (builtins.readFile ../fixtures/aur.lock);
in
{
  packages.tree = { };
  # The update replaces the repository tree with this build; the withdrawal
  # generation drops both, so its update removes the package.
  arch.patched = [
    {
      name = "tree";
      version = "0.0.1-1";
      marker = "nacre-fixture-1";
      pkgbuild = "${./patched-tree}";
    }
  ];
  # A synthetic AUR split base (aur-fixture), which the script seeds as the
  # clone of the base. The commit is the first one that the script makes.
  packages.nacre-aur-fixture-a.arch.aur = true;
  arch.aurLock = lib.mkForce (
    builtins.toFile "aur.lock" (
      builtins.toJSON (
        lib.recursiveUpdate fixtureLock {
          packages.nacre-aur-fixture-a = {
            base = "nacre-aur-fixture";
            commit = "cc69ed76e56d365e513ad43ddd42c186ef8d68d8";
            maintainer = null;
            version = "0.0.1-1";
          };
        }
      )
    )
  );
}
