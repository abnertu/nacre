# The workstation profile: desktop application settings.
{ pkgs, ... }:
{
  imports = [ ../../lib/home/config-files.nix ];

  home.packages = [ pkgs.cava ];
}
