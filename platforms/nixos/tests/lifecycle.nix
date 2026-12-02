# The NixOS lifecycle: the machine boots the first generation of the fixture,
# then the second generation's deployment program switches it. The second
# generation extends the machine node itself, so it keeps the node's address
# and test instrumentation.
{ inputs, pkgs }:
let
  inherit (pkgs) lib;
  mkFlake = import ../../../lib/mk-flake.nix { inherit inputs; };
  fixture = ../../../checks/fixtures/nixos;
  generation =
    extra:
    mkFlake {
      modules = [
        "${fixture}/configuration.nix"
        extra
      ];
    };
  first = generation "${fixture}/generation-1.nix";
  second = generation "${fixture}/generation-2.nix";
in
pkgs.testers.runNixOSTest {
  name = "nixos-lifecycle";
  node.pkgsReadOnly = false;
  node.specialArgs.nacreGeneration = 1;
  nodes.machine =
    {
      config,
      extendModules,
      nacreGeneration,
      ...
    }:
    {
      imports = [
        (if nacreGeneration == 1 then first else second).nixosModules.default
      ];
      # The test VM turns timesyncd off; the fixture checks Nacre's timesyncd settings.
      services.timesyncd.enable = lib.mkForce true;
      # Test VMs leave switch-to-configuration out; the deployment needs it.
      system.switch.enable = true;
      # The test VM boots its kernel directly; it has no boot loader to install.
      boot.loader.grub.enable = lib.mkForce false;
      virtualisation.memorySize = 3072;
      virtualisation.diskSize = 4096;
      system.build.nacreSecond = import ../deployment.nix {
        inherit pkgs;
        deploymentName = "nixfixture-minimal";
        toplevel = (extendModules { specialArgs.nacreGeneration = 2; }).config.system.build.toplevel;
      };
      virtualisation.additionalPaths = lib.optional (
        nacreGeneration == 1
      ) config.system.build.nacreSecond;
    };

  testScript =
    { nodes, ... }:
    let
      deploy = "${nodes.machine.system.build.nacreSecond}/bin/nixfixture-minimal";
    in
    ''
      start_all()
      machine.wait_for_unit("multi-user.target")

      with subtest("homes: the first generation's home is active"):
          machine.wait_for_unit("nacre-home-fixture.service")
          machine.succeed("grep -qx 'Fixture@nixfixture' /home/fixture/nacre-identity")

      with subtest("accounts and native items exist as declared"):
          machine.succeed("test \"$(getent passwd fixture | cut -d: -f5,6)\" = Fixture:/home/fixture")
          machine.succeed("id -nG fixture | grep -qw wheel")
          machine.succeed("id -nG fixture | grep -qw kvm")
          machine.succeed("getent group fixture-sys")
          machine.succeed("getent passwd fixture-sys | grep -q 'Fixture service'")
          machine.succeed("systemctl is-active fixture-hello.service")
          machine.succeed("systemctl is-active cups.socket")
          machine.succeed("systemctl cat cups.service | grep -q NACRE_DROPIN=1")
          machine.succeed("grep -qx 'generation = 1' /etc/nacre-fixture/text.conf")
          machine.succeed("grep -qx 'fixture = \"source\"' /etc/nacre-fixture/source.conf")
          machine.succeed("test \"$(readlink /etc/nacre-fixture/link)\" = /run/current-system")
          machine.succeed("test \"$(sysctl -n vm.swappiness)\" = 13")
          machine.succeed("lsmod | grep -qw dummy")
          machine.succeed("grep -E '^trusted-users' /etc/nix/nix.conf | grep -qw fixture")
          machine.succeed("command -v htop")

      with subtest("native settings match the configuration"):
          machine.succeed("test \"$(hostname)\" = nixfixture")
          machine.succeed("readlink /etc/localtime | grep -q Europe/Berlin")
          machine.succeed("grep -q '^LANG=en_US.UTF-8' /etc/locale.conf")
          machine.succeed("grep -qx 'KEYMAP=de' /etc/vconsole.conf")
          machine.succeed("grep -q 'time.example.org' /etc/systemd/timesyncd.conf")
          machine.succeed("grep -qx 'SystemMaxUse=64M' /etc/systemd/journald.conf")
          machine.succeed("grep -qx 'HandleLidSwitch=ignore' /etc/systemd/logind.conf")
          machine.succeed("systemctl is-enabled fstrim.timer")
          machine.succeed("systemctl show fstrim.timer -p Persistent | grep -qx Persistent=no")

      with subtest("minimal-role features run through their NixOS modules"):
          for unit in ["NetworkManager.service", "tailscaled.service", "power-profiles-daemon.service", "libvirtd.socket"]:
              machine.wait_for_unit(unit)
          machine.succeed("systemctl is-enabled bluetooth.service")
          config = machine.succeed("NetworkManager --print-config")
          for line in ["dns=dnsmasq", "ignore-carrier=true", "wifi.powersave=2", "unmanaged-devices=interface-name:tailscale0"]:
              assert line in config.replace(" ", ""), line
          machine.succeed("podman --version")
          machine.succeed("command -v claude && command -v codex")
          machine.succeed("ls /home/fixture/.agents/skills/*/SKILL.md")

      with subtest("plan changes nothing"):
          before = machine.succeed("readlink -f /run/current-system")
          system_uid = machine.succeed("id -u fixture-sys").strip()
          plan = machine.succeed("${deploy} --plan 2>&1")
          assert "would" in plan, plan
          assert machine.succeed("readlink -f /run/current-system") == before

      with subtest("switch activates the second generation"):
          machine.succeed("${deploy}")
          current = machine.succeed("readlink -f /run/current-system").strip()
          assert current != before.strip()
          assert machine.succeed("readlink -f /nix/var/nix/profiles/system").strip() == current

      with subtest("the second generation withdraws and adds items"):
          machine.fail("systemctl is-active fixture-hello.service")
          machine.fail("test -e /etc/systemd/system/fixture-hello.service")
          machine.succeed("systemctl is-active fixture-second.service")
          machine.fail("test -e /etc/nacre-fixture/text.conf")
          machine.succeed("grep -qx 'generation = 2' /etc/nacre-fixture/second.conf")
          machine.fail("command -v htop")
          machine.succeed("command -v tree")
          machine.succeed("test \"$(sysctl -n vm.dirty_ratio)\" = 17")
          assert machine.succeed("id -u fixture-sys").strip() == system_uid
          machine.succeed("grep '^fixture-sys:' /etc/shadow | cut -d: -f2 | grep -q '^!'")
          machine.wait_for_unit("nacre-home-fixture.service")
          machine.succeed("grep -qx 2 /home/fixture/nacre-generation")
          machine.succeed("grep -qx 'Fixture@nixfixture' /home/fixture/nacre-identity")
    '';
}
