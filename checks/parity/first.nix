# The parity scenario's first generation: one of each item that both
# platforms realize. The second generation leaves this module out, so it
# withdraws each item. checks/parity/assertions.py checks both states.
{
  environment.etc."nacre-parity.conf".text = "parity\n";
  systemd.services.nacre-parity = {
    description = "Nacre parity service";
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      ExecStart = "/bin/sh -c 'exit 0'";
    };
    wantedBy = [ "multi-user.target" ];
  };
  boot.kernel.sysctl."net.ipv4.tcp_fin_timeout" = 37;
  users.groups.nacre-parity = { };
  users.systemUsers.nacre-parity = {
    group = "nacre-parity";
    description = "Nacre parity";
  };
  networking.firewall.rules = [
    {
      protocol = "tcp";
      fromPort = 8090;
    }
  ];
}
