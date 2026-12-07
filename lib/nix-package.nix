# The Nix package of a resolved package entry, looked up in a package set such as pkgs.
lib: set: entry:
lib.getAttrFromPath (lib.splitString "." entry.nix) set
