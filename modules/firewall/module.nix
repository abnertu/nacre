# The firewall: one Nacre-generated nftables table that one unit loads, the
# same on Arch and NixOS. Features add their rules through the options.
{
  config,
  options,
  lib,
  ...
}:
let
  cfg = config.networking.firewall;
  arch = config.deployment.platform == "arch";
  nft = if arch then "/usr/bin/nft" else "/run/current-system/sw/bin/nft";
  rulesets = import ./ruleset.nix { inherit lib cfg; };
  file = "/etc/nacre-firewall.nft";
  fallbackFile = "/etc/nacre-firewall-fallback.nft";
  stop = "${nft} destroy table inet nacre";
  disableUfw = "if command -v ufw >/dev/null && ufw status | grep -qx \"Status: active\"; then ufw disable && echo \"disabled UFW: Nacre owns the host firewall\"; fi";
  # Started early and stopped only by withdrawal; OnFailure fails closed.
  oneshot = {
    Type = "oneshot";
    RemainAfterExit = true;
    ExecStop = stop;
  };
  service = {
    description = "Nacre nftables firewall";
    wants = [ "network-pre.target" ];
    before = [ "network-pre.target" ];
    after = [ "nacre-firewall-fallback.service" ];
    unitConfig = {
      DefaultDependencies = false;
      Conflicts = "nacre-firewall-fallback.service";
      OnFailure = "nacre-firewall-fallback.service";
    };
    serviceConfig = oneshot // {
      ExecStart = "${nft} -f ${file}";
      ExecReload = "${nft} -f ${file}";
    };
    wantedBy = [ "multi-user.target" ];
  };
in
{
  options.networking.firewall = import ./options.nix { inherit lib; } // {
    # Removed in 0.15. An assertion, not mkRemovedOptionModule, whose value
    # throws when the whole configuration is evaluated.
    provider = lib.mkOption {
      type = lib.types.unspecified;
      default = null;
      visible = false;
      description = "Removed: Nacre loads its own nftables ruleset in place of UFW.";
    };
    ruleset = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      internal = true;
      description = "The generated nftables ruleset.";
    };
    fallbackRuleset = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      internal = true;
      description = "The ruleset that loads when the generated one does not.";
    };
  };

  config = lib.mkMerge [
    {
      networking.firewall = {
        inherit (rulesets) ruleset;
        fallbackRuleset = rulesets.fallback;
      };
      assertions = [
        {
          assertion = options.networking.firewall.provider.highestPrio >= 1500;
          message = "networking.firewall.provider is removed: Nacre loads its own nftables ruleset in place of UFW; see docs/firewall.md";
        }
      ];
    }
    (lib.mkIf cfg.enable {
      assertions = [
        {
          assertion = lib.all (r: r.toPort == null || r.toPort >= r.fromPort) (
            cfg.rules ++ cfg.interfaceRules
          );
          message = "invalid firewall port range";
        }
        {
          assertion = lib.unique cfg.rules == cfg.rules;
          message = "duplicate firewall rules";
        }
        {
          assertion = lib.all (rule: rule.input != null || rule.output != null) cfg.forwardRules;
          message = "a firewall forward rule needs an input or an output interface";
        }
      ];
      environment.etc."nacre-firewall.nft".text = cfg.ruleset;
      environment.etc."nacre-firewall-fallback.nft".text = cfg.fallbackRuleset;
      systemd.services.nacre-firewall = service // {
        # A change reloads the table in one transaction; it never restarts.
        restartIfChanged = false;
        reloadTriggers = [
          cfg.ruleset
          service
        ];
      };
      systemd.services.nacre-firewall-fallback = {
        description = "Nacre nftables firewall fallback that drops input and forwarding";
        unitConfig.DefaultDependencies = false;
        serviceConfig = oneshot // {
          ExecStart = "${nft} -f ${fallbackFile}";
        };
      };
      # Nacre owns the firewall: each boot disables UFW again, after the table loaded.
      systemd.services.nacre-ufw-disable = lib.mkIf arch {
        description = "Disable UFW in favor of the Nacre nftables firewall";
        after = [ "nacre-firewall.service" ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          ExecStart = "/bin/sh -c '${disableUfw}'";
        };
        wantedBy = [ "multi-user.target" ];
      };
      # The kernel settings of UFW's sysctl.conf.
      boot.kernel.sysctl = lib.mapAttrs (_: lib.mkDefault) (
        {
          "net.ipv4.conf.all.rp_filter" = 1;
          "net.ipv4.conf.default.rp_filter" = 1;
          "net.ipv4.icmp_echo_ignore_broadcasts" = 1;
          "net.ipv4.icmp_ignore_bogus_error_responses" = 1;
          "net.ipv4.icmp_echo_ignore_all" = 0;
          "net.ipv4.conf.all.log_martians" = 0;
          "net.ipv4.conf.default.log_martians" = 0;
        }
        // lib.listToAttrs (
          lib.concatMap
            (
              ip:
              lib.concatMap
                (scope: [
                  (lib.nameValuePair "net.${ip}.conf.${scope}.accept_source_route" 0)
                  (lib.nameValuePair "net.${ip}.conf.${scope}.accept_redirects" 0)
                ])
                [
                  "all"
                  "default"
                ]
            )
            [
              "ipv4"
              "ipv6"
            ]
        )
      );
    })
    {
      # Package inventory of logical names. modules/packages/catalog.nix maps them
      # and tells you how to change them. `required` lists the packages that a Nacre
      # unit, session, alias or configuration file starts or loads.
      packageInventory.firewall = {
        inherit (cfg) enable;
        required = [ "nftables" ];
      };
    }
  ];
}
