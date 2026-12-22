# Herdr from nixos-unstable: the stable nixpkgs has no package.
{ inputs }:
final: _prev: {
  inherit (inputs.nixpkgs-unstable.legacyPackages.${final.stdenv.hostPlatform.system}) herdr;
}
