# The development profile: Neovim, GitHub CLI, Node.js and pass.
{ lib, pkgs, ... }:
{
  programs.password-store = import ../../lib/home-baseline.nix lib {
    enable = true;
    package = pkgs.pass;
  };
}
