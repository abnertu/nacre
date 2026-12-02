# The second generation: it drops each item of the first and adds new ones.
{
  packages.tree = { };
  systemd.services.fixture-second = {
    description = "Fixture service of the second generation";
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      ExecStart = "/run/current-system/sw/bin/true";
    };
    wantedBy = [ "multi-user.target" ];
  };
  environment.etc."nacre-fixture/second.conf".text = "generation = 2\n";
  boot.kernel.sysctl."vm.dirty_ratio" = 17;
  users.users.fixture.homeModules = [
    ./home.nix
    ./home-2.nix
  ];
}
