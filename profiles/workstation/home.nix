# The workstation profile: desktop application settings.
{ pkgs, ... }:
{
  imports = [
    ../../modules/home/config-files.nix
    ../../modules/vesktop/home.nix
  ];

  home.packages = [ pkgs.cava ];
}
