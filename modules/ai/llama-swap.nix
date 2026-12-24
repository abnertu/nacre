# The model router. A request that arrived while llama-swap 224 stopped an idle
# model blocked that model until a restart. Version 242 fixed this, and the
# stable release still has 224.
{ inputs, pkgs }:
inputs.nixpkgs-unstable.legacyPackages.${pkgs.stdenv.hostPlatform.system}.llama-swap
