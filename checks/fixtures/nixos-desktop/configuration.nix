# The NixOS desktop fixture: the workstation role on the nixos platform.
{ lib, ... }:
{
  imports = [ ../nixos/configuration.nix ];
  role = lib.mkForce "workstation";
  networking.hostname.name = "nixdesktop";
  # Sunshine is not supported on NixOS.
  programs.sunshine.enable = false;
  # The VM test would compile the patched Noctalia; its evaluation stays covered.
  desktop.noctalia.patch = false;
  users.users.fixture.homeModules = [ ./home.nix ];
  # A font and a fcitx5 addon that no Nacre inventory or catalog entry names.
  packages.ttf-hack.nix = "hack-font";
  packages.fcitx5-hangul = { };
}
