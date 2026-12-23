# The NixOS package: the patched source, built with the recipe of nixpkgs-unstable.
{ inputs }:
final: _prev:
let
  pkgs = inputs.nixpkgs-unstable.legacyPackages.${final.stdenv.hostPlatform.system};
  noctalia = import ./source.nix { inherit pkgs; };
in
{
  noctalia = pkgs.noctalia.overrideAttrs {
    inherit (noctalia) version;
    src = noctalia.source;
    # The recipe's own patches belong to its version; the pinned source holds
    # what the target version needs.
    patches = [ ];
  };
}
