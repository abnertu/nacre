# One file and one service. Remove this module to withdraw both.
{
  environment.etc."nacre-demo".text = "declared in demo.nix\n";
  systemd.services.nacre-demo = {
    description = "Nacre demo";
    serviceConfig.ExecStart = "/usr/bin/sleep infinity";
    wantedBy = [ "multi-user.target" ];
  };
}
