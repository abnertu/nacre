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
  arch = extra: (fixtures.flake [ extra ]).lib.configuration;
  tailscalePort = 46217;
  workstationPort = 46218;
  inputChain =
    text:
    let
      parts = lib.splitString "\n  chain input {" text;
    in
    if builtins.length parts == 2 then lib.head (lib.splitString "\n  }" (lib.last parts)) else "";
  allow =
    port: protocol: text:
    lib.hasInfix "\n    ${protocol} dport ${toString port} accept\n" (inputChain text + "\n");
  default = arch { };
  changed = arch {
    services.tailscale.port = tailscalePort;
    networking.firewall.rules = lib.mkDefault [
      {
        protocol = "tcp";
        fromPort = workstationPort;
      }
    ];
  };
  closed = arch {
    services.tailscale = {
      port = tailscalePort;
      openFirewall = false;
    };
  };
  disabled = arch { services.tailscale.enable = false; };
  trust = text: lib.hasInfix ''iifname "tailscale0" accept'' (inputChain text);
  archEnvironmentHasPort =
    cfg: port:
    lib.hasInfix ''PORT="${toString port}"'' cfg.environment.etc."default/tailscaled".trigger;
  nixos =
    extra: native:
    ((import ../lib/mk-flake.nix { inherit inputs; }) {
      modules = [
        ./fixtures/nixos/configuration.nix
        extra
      ];
      nixosModules = [
        ./fixtures/nixos/hardware.nix
        native
      ];
    }).nixosConfigurations.nixfixture.config;
  nixosChanged = nixos { services.tailscale.port = tailscalePort; } { };
  nixosOverride = nixos { services.tailscale.openFirewall = false; } {
    services.tailscale.port = lib.mkDefault tailscalePort;
  };
  nixosEnvironmentHasPort =
    cfg: port:
    builtins.elem "PORT=${toString port}" cfg.systemd.services.tailscaled.serviceConfig.Environment;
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
assert lib.assertMsg (allow default.services.tailscale.port "udp"
  default.networking.firewall.ruleset
) "The Arch fixture does not allow incoming UDP on its Tailscale listener";
assert lib.assertMsg (
  archEnvironmentHasPort changed tailscalePort
  && allow tailscalePort "udp" changed.networking.firewall.ruleset
  && allow workstationPort "tcp" changed.networking.firewall.ruleset
  && !(allow default.services.tailscale.port "udp" changed.networking.firewall.ruleset)
) "Changing the Arch Tailscale port did not move its rule and preserve the machine rule";
assert lib.assertMsg (nixosEnvironmentHasPort nixosChanged tailscalePort)
  "The NixOS Tailscale listener does not use the declared port";
assert lib.assertMsg (nixosEnvironmentHasPort nixosOverride tailscalePort)
  "The native NixOS Tailscale listener override is ineffective";
assert lib.assertMsg (
  archEnvironmentHasPort closed tailscalePort
  && trust closed.networking.firewall.ruleset
  && !(allow tailscalePort "udp" closed.networking.firewall.ruleset)
  && lib.any (unit: unit.name == "tailscaled.service") closed.arch.units
) "Closing the Tailscale firewall port did not preserve the Arch listener and tunnel trust";
assert lib.assertMsg (
  !(allow default.services.tailscale.port "udp" disabled.networking.firewall.ruleset)
  && !(trust disabled.networking.firewall.ruleset)
) "The Arch firewall kept a disabled Tailscale feature's listener rule or tunnel trust";
pkgs.runCommand "firewall-ruleset" { } ''
  if ! sed -n '/^  chain input {$/,/^  }$/p' ${
    nixosChanged.environment.etc."nacre-firewall.nft".source
  } | grep -qxF '    udp dport ${toString tailscalePort} accept'; then
    echo 'The NixOS firewall does not allow incoming UDP on its Tailscale listener' >&2
    exit 1
  fi
  ${lib.concatImapStrings (index: text: ''
    file=${pkgs.writeText "ruleset-${toString index}.nft" text}
    echo "checking $file"
    NIX_REDIRECTS=${redirects} \
    LD_PRELOAD="${pkgs.libredirect}/lib/libredirect.so ${pkgs.lklWithFirewall.lib}/lib/liblkl-hijack.so" \
      ${pkgs.nftables}/bin/nft --check --file "$file"
  '') rulesets}
  touch "$out"
''
