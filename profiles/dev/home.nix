# The development profile: Neovim, GitHub CLI, Node.js and pass.
{ lib, pkgs, ... }:
{
  programs.password-store = (import ../../lib/baseline.nix lib).tree {
    enable = true;
    package = pkgs.pass;
  };
}
