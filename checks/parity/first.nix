# The parity scenario's first generation: one of each item that both
# platforms realize. The second generation leaves this module out, so it
# withdraws each item. checks/parity/assertions.py checks both states.
{ config, ... }:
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
  nix.gc = {
    enable = true;
    keepDays = 21;
  };
  users.groups.nacre-parity = { };
  users.systemUsers.nacre-parity = {
    group = "nacre-parity";
    description = "Nacre parity";
  };
  # nixpkgs' snakeoil test key (nixos/tests/ssh-keys.nix): a public key, not a secret.
  services.ssh.remote = {
    enable = true;
    port = 2222;
    authorizedKeys.${config.deployment.username} = [
      "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBEIlSPiPt4L/teyjdERSxyoeVY+9b3O+XkjpMjLMRcWxbEzRDEy41bihcTnpSILImSVymTQl9BQZq36QpCpJQnI= snakeoil"
    ];
  };
  networking.firewall.rules = [
    {
      protocol = "tcp";
      fromPort = 8090;
    }
  ];
}
