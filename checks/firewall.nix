# The generated firewall rulesets pass `nft --check` against a sandboxed
# kernel (LKL), as NixOS networking.nftables.checkRuleset does: the fixture's
# and one with every firewall option set, each with its fallback.
{
  lib,
  pkgs,
  inputs,
}:
let
  fixtures = import ./lib.nix { inherit inputs lib; };
  every = fixtures.evaluate [
    {
      networking.firewall = {
        logging = "refused";
        rules = [
          {
            protocol = "tcp";
            fromPort = 22;
          }
          {
            protocol = "udp";
            fromPort = 60000;
            toPort = 61000;
          }
        ];
        trustedInterfaces = [
          "trust0"
          "podman*"
        ];
        interfaceRules = [
          {
            interface = "wlan0";
            protocol = "udp";
            fromPort = 67;
          }
          {
            interface = "wlan0";
            protocol = "tcp";
            fromPort = 53;
            from = "10.42.0.0/24";
            to = "10.42.0.1";
          }
          {
            interface = "wlan0";
            protocol = "udp";
            fromPort = 53;
            from = "fd00::/64";
            to = "fd00::1";
          }
        ];
        forwardRules = [
          {
            input = "wlan0";
            output = "eth0";
            from = "10.42.0.0/24";
          }
          { input = "wlan0"; }
          {
            input = "wlan0";
            from = "fd00::/64";
          }
        ];
      };
    }
  ];
  quiet = fixtures.evaluate [ { networking.firewall.logging = "off"; } ];
  rulesets =
    lib.concatMap
      (evaluated: [
        evaluated.config.networking.firewall.ruleset
        evaluated.config.networking.firewall.fallbackRuleset
      ])
      [
        every
        quiet
      ];
  redirects = lib.concatStringsSep ":" [
    "/etc/protocols=${pkgs.iana-etc}/etc/protocols"
    "/etc/services=${pkgs.iana-etc}/etc/services"
  ];
in
pkgs.runCommand "firewall-ruleset" { } ''
  ${lib.concatImapStrings (index: text: ''
    file=${pkgs.writeText "ruleset-${toString index}.nft" text}
    echo "checking $file"
    NIX_REDIRECTS=${redirects} \
    LD_PRELOAD="${pkgs.libredirect}/lib/libredirect.so ${pkgs.lklWithFirewall.lib}/lib/liblkl-hijack.so" \
      ${pkgs.nftables}/bin/nft --check --file "$file"
  '') rulesets}
  touch "$out"
''
