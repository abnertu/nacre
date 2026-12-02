# The NixOS fixture machine: the minimal role on the nixos platform.
{ lib, ... }:
{
  role = "minimal";
  deployment.platform = "nixos";
  networking.hostname.name = lib.mkDefault "nixfixture";
  deployment.username = "fixture";
  time.timeZone = "Europe/Berlin";
  hardware.graphics = "amd";
  hardware.cpu.microcode = "amd";
  users.users.fixture = {
    description = "Fixture";
    homeDirectory = "/home/fixture";
    stateVersion = "26.05";
    admin = true;
  };
}
