# The nftables rulesets of the firewall. Each replaces `table inet nacre` in
# one transaction and touches no other table. The default accepts follow UFW's
# before.rules and before6.rules.
{
  lib,
  cfg,
  # The table, such as `inet nacre`.
  table,
}:
let
  inherit (lib) concatStringsSep concatMapStrings optionalString;
  quote = name: "\"${name}\"";
  family = address: if lib.hasInfix ":" address then "ip6" else "ip";
  portMatch =
    rule:
    "${rule.protocol} dport ${toString rule.fromPort}"
    + optionalString (rule.toPort != null && rule.toPort != rule.fromPort) "-${toString rule.toPort}";
  address = direction: value: optionalString (value != null) "${family value} ${direction} ${value} ";
  line = text: "    ${text}\n";
  logged =
    prefix:
    optionalString (cfg.logging == "refused") (
      line "ct state new limit rate 5/minute burst 10 packets log prefix ${quote prefix} level info"
    );
  # One transaction: drop the old table, if any, then define the new one.
  replace = chains: ''
    destroy table ${table}
    table ${table} {
    ${chains}}
  '';
  chain = name: hook: policy: body: ''
      chain ${name} {
        type filter hook ${hook} priority filter; policy ${policy};
    ${body}  }
  '';
  icmp = line "icmp type { destination-unreachable, time-exceeded, parameter-problem, echo-request } accept";
  icmpv6 = line "icmpv6 type { 1, 2, 3, 4, 128, 129 } accept";
  input = concatStringsSep "" [
    (line "ct state invalid drop")
    (line "ct state established,related accept")
    (line "iif \"lo\" accept")
    icmp
    icmpv6
    (line "icmpv6 type { 133, 134, 135, 136, 141, 142, 148, 149 } ip6 hoplimit 255 accept")
    (line "ip6 saddr fe80::/10 icmpv6 type { 130, 131, 132, 143 } accept")
    (line "ip6 saddr fe80::/10 icmpv6 type { 151, 152, 153 } ip6 hoplimit 1 accept")
    (line "udp sport 67 udp dport 68 accept")
    (line "ip6 saddr fe80::/10 ip6 daddr fe80::/10 udp sport 547 udp dport 546 accept")
    (line "ip daddr 224.0.0.251 udp dport 5353 accept")
    (line "ip6 daddr ff02::fb udp dport 5353 accept")
    (line "ip daddr 239.255.255.250 udp dport 1900 accept")
    (line "ip6 daddr ff02::f udp dport 1900 accept")
    (concatMapStrings (name: line "iifname ${quote name} accept") cfg.trustedInterfaces)
    (concatMapStrings (rule: line "${portMatch rule} accept") (
      lib.unique (cfg.rules ++ cfg.serviceRules)
    ))
    (concatMapStrings (
      rule:
      line "iifname ${quote rule.interface} ${address "saddr" rule.from}${address "daddr" rule.to}${portMatch rule} accept"
    ) cfg.interfaceRules)
    (line "meta pkttype { broadcast, multicast } drop")
    (logged "[nacre in] ")
  ];
  forward = concatStringsSep "" [
    (line "ct state invalid drop")
    (line "ct state established,related accept")
    # Published container ports.
    (line "ct status dnat accept")
    icmp
    icmpv6
    (concatMapStrings (
      name: line "iifname ${quote name} accept" + line "oifname ${quote name} accept"
    ) cfg.trustedInterfaces)
    (concatMapStrings (
      rule:
      line (
        optionalString (rule.input != null) "iifname ${quote rule.input} "
        + optionalString (rule.output != null) "oifname ${quote rule.output} "
        + address "saddr" rule.from
        + "accept"
      )
    ) cfg.forwardRules)
    (logged "[nacre fwd] ")
  ];
in
{
  ruleset = replace (
    chain "input" "input" "drop" input
    + chain "forward" "forward" "drop" forward
    + chain "output" "output" "accept" ""
  );
  # Loaded when the ruleset does not load: the host fails closed.
  fallback = replace (
    chain "input" "input" "drop" (line "iif \"lo\" accept" + line "ct state established,related accept")
    + chain "forward" "forward" "drop" (line "ct state established,related accept")
  );
}
