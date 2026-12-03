# The NixOS desktop fixture: the workstation role on the nixos platform.
{ lib, ... }:
{
  imports = [ ../nixos/configuration.nix ];
  role = lib.mkForce "workstation";
  networking.hostname.name = "nixdesktop";
  # Sunshine is not supported on NixOS.
  programs.sunshine.enable = false;
  users.users.fixture.homeModules = [ ./home.nix ];
}
