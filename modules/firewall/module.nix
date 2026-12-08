# The firewall: one Nacre-generated nftables table that one unit loads, the
# same on Arch and NixOS. Features add their rules through the options.
{
  config,
  lib,
  ...
}:
let
  cfg = config.networking.firewall;
  arch = config.deployment.platform == "arch";
  nft = if arch then "/usr/bin/nft" else "/run/current-system/sw/bin/nft";
  # The unit and file names, and the nftables table that both rulesets replace.
  unit = "nacre-firewall";
  fallback = "${unit}-fallback";
  table = "inet nacre";
  rulesets = import ./ruleset.nix { inherit lib cfg table; };
  file = "/etc/${unit}.nft";
  fallbackFile = "/etc/${fallback}.nft";
  stop = "${nft} destroy table ${table}";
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
    after = [ "${fallback}.service" ];
    unitConfig = {
      DefaultDependencies = false;
      Conflicts = "${fallback}.service";
      OnFailure = "${fallback}.service";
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
    }
    (lib.mkIf cfg.enable {
      assertions = [
        {
          assertion = lib.all (r: r.toPort == null || r.toPort >= r.fromPort) (
            cfg.rules ++ cfg.serviceRules ++ cfg.interfaceRules
          );
          message = "invalid firewall port range";
        }
        {
          assertion = lib.all (rule: rule.input != null || rule.output != null) cfg.forwardRules;
          message = "a firewall forward rule needs an input or an output interface";
        }
      ];
      environment.etc."${unit}.nft".text = cfg.ruleset;
      environment.etc."${fallback}.nft".text = cfg.fallbackRuleset;
      systemd.services.${unit} = service // {
        # A change reloads the table in one transaction; it never restarts.
        restartIfChanged = false;
        reloadTriggers = [
          cfg.ruleset
          service
        ];
      };
      systemd.services.${fallback} = {
        description = "Nacre nftables firewall fallback that drops input and forwarding";
        unitConfig.DefaultDependencies = false;
        serviceConfig = oneshot // {
          ExecStart = "${nft} -f ${fallbackFile}";
        };
      };
      # Nacre owns the firewall: each boot disables UFW again, after the table loaded.
      systemd.services.nacre-ufw-disable = lib.mkIf arch {
        description = "Disable UFW in favor of the Nacre nftables firewall";
        after = [ "${unit}.service" ];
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
