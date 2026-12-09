# The NixOS fixture machine: the minimal role on the nixos platform.
{ lib, ... }:
{
  role = "minimal";
  deployment.platform = "nixos";
  networking.hostname.name = lib.mkDefault "nixfixture";
  deployment.username = "fixture";
  time.timeZone = "Europe/Berlin";
  # A suffix, no suffix, and a modifier.
  i18n.generated = [
    "en_US.UTF-8"
    "ur_PK"
    "sr_RS@latin"
  ];
  hardware.graphics = "amd";
  hardware.cpu.microcode = "amd";
  # The lifecycle test probes these from its client node and a trusted veth.
  networking.firewall.rules = [
    {
      protocol = "tcp";
      fromPort = 8080;
    }
  ];
  networking.firewall.trustedInterfaces = [ "trust0" ];
  users.users.fixture = {
    description = "Fixture";
    homeDirectory = "/home/fixture";
    stateVersion = "26.05";
    admin = true;
  };
}
