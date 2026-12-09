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
        (fixture + "/configuration.nix")
        extra
      ];
    };
  first = generation (fixture + "/generation-1.nix");
  second = generation (fixture + "/generation-2.nix");
  # A local image for the Podman forwarding checks: busybox's wget and httpd.
  image = pkgs.dockerTools.buildImage {
    name = "nacre-probe";
    tag = "latest";
    copyToRoot = pkgs.buildEnv {
      name = "nacre-probe-root";
      paths = [ pkgs.busybox ];
      pathsToLink = [ "/bin" ];
    };
  };
  # The private half of the parity fixture's SSH key.
  sshKeys = import (pkgs.path + "/nixos/tests/ssh-keys.nix") pkgs;
  # An HTTP server on one port, for the firewall probes.
  server = port: {
    wantedBy = [ "multi-user.target" ];
    serviceConfig.ExecStart = "${pkgs.python3}/bin/python3 -m http.server ${toString port} --directory /var/empty";
  };
in
pkgs.testers.runNixOSTest {
  name = "nixos-lifecycle";
  node.pkgsReadOnly = false;
  node.specialArgs.nacreGeneration = 1;
  nodes.client = {
    environment.systemPackages = [ pkgs.curl ];
    systemd.services.probe-8000 = server 8000;
    networking.firewall.enable = false;
  };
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
      # Firewall probes: a declared, an undeclared and a later declared port.
      systemd.services = lib.genAttrs [ "probe-8080" "probe-8081" "probe-8082" ] (
        name: server (lib.toInt (lib.removePrefix "probe-" name))
      );
      environment.systemPackages = [ pkgs.curl ];
      virtualisation.diskSize = 4096;
      system.build.nacreSecond = import ../deployment.nix {
        inherit pkgs;
        deploymentName = "nixfixture-minimal";
        toplevel = (extendModules { specialArgs.nacreGeneration = 2; }).config.system.build.toplevel;
      };
      virtualisation.additionalPaths = [
        image
      ]
      ++ lib.optional (nacreGeneration == 1) config.system.build.nacreSecond;
    };

  testScript =
    { nodes, ... }:
    let
      deploy = "${nodes.machine.system.build.nacreSecond}/bin/nixfixture-minimal";
      machineIP = nodes.machine.networking.primaryIPAddress;
      clientIP = nodes.client.networking.primaryIPAddress;
    in
    ''
      start_all()
      machine.wait_for_unit("multi-user.target")
      client.wait_for_unit("probe-8000.service")
      client.wait_for_open_port(8000)

      parity = {}
      exec(open("${../../../checks/parity/assertions.py}").read(), parity)

      def refused_lines(prefix):
          return machine.succeed(f"dmesg | grep -cF '[nacre {prefix}]' || true").strip()

      def netns(name, interface, subnet):
          """A namespace behind a veth named `interface`, on subnet 10.<subnet>.0.0/24."""
          machine.succeed(
              f"ip netns add {name}",
              f"ip link add {interface} type veth peer name {name}-peer netns {name}",
              f"nmcli device set {interface} managed no || true",
              f"ip addr add 10.{subnet}.0.1/24 dev {interface}",
              f"ip link set {interface} up",
              f"ip -n {name} addr add 10.{subnet}.0.2/24 dev {name}-peer",
              f"ip -n {name} link set {name}-peer up",
              f"ip -n {name} link set lo up",
              f"ip -n {name} route add default via 10.{subnet}.0.1",
          )
          client.succeed(f"ip route add 10.{subnet}.0.0/24 via ${machineIP}")

      with subtest("firewall: declared ports open, others refused and logged"):
          machine.wait_for_unit("nacre-firewall.service")
          for port in (8080, 8081, 8082):
              machine.wait_for_open_port(port)
          client.succeed("curl -sf --max-time 5 http://${machineIP}:8080/")
          client.fail("curl -sf --max-time 3 http://${machineIP}:8081/")
          machine.wait_until_succeeds("dmesg | grep -qF '[nacre in]'")
          table = machine.succeed("nft list table inet nacre")
          machine.succeed("nft -f /etc/nacre-firewall.nft")
          assert machine.succeed("nft list table inet nacre") == table, "a second load changed the table"

      with subtest("firewall: a trusted interface passes input and forwarding"):
          netns("trusted", "trust0", 50)
          machine.succeed("ip netns exec trusted curl -sf --max-time 5 http://10.50.0.1:8081/")
          machine.succeed("ip netns exec trusted curl -sf --max-time 5 http://${clientIP}:8000/")
          machine.succeed(
              "systemd-run --unit trusted-http ip netns exec trusted "
              "${pkgs.python3}/bin/python3 -m http.server 8000 --directory /var/empty"
          )
          machine.wait_until_succeeds("ip netns exec trusted curl -sf http://127.0.0.1:8000/")
          client.succeed("curl -sf --max-time 5 http://10.50.0.2:8000/")

      with subtest("firewall: forwarding from an undeclared interface is refused and logged"):
          netns("other", "other0", 60)
          before = refused_lines("fwd")
          machine.fail("ip netns exec other curl -sf --max-time 3 http://${clientIP}:8000/")
          machine.wait_until_succeeds(f"test \"$(dmesg | grep -cF '[nacre fwd]')\" -gt {before}")

      with subtest("firewall: Podman containers connect out and publish ports"):
          machine.succeed("podman load -i ${image}")
          machine.succeed("podman run --rm nacre-probe:latest wget -q -O /dev/null -T 5 http://${clientIP}:8000/")
          machine.succeed("podman run -d --name published -p 9090:8000 nacre-probe:latest httpd -f -p 8000 -h /")
          client.wait_until_succeeds("curl -s -o /dev/null --max-time 5 http://${machineIP}:9090/")

      with subtest("firewall: Tailscale is trusted and writes nftables rules"):
          machine.succeed("nft list chain inet nacre input | grep -qF '\"tailscale0\"'")
          machine.succeed(
              "tr '\\0' '\\n' </proc/$(systemctl show -P MainPID tailscaled.service)/environ"
              " | grep -qx TS_DEBUG_FIREWALL_MODE=nftables"
          )

      with subtest("ssh: a declared key logs in, and the server offers only publickey"):
          machine.wait_for_unit("sshd.service")
          machine.wait_for_open_port(2222)
          client.succeed("install -m 600 ${sshKeys.snakeOilPrivateKey} /root/id_ecdsa")
          # -n keeps ssh off the driver's command stream, which it would otherwise
          # read as its own input and hang on; timeout turns any other hang into a failure.
          ssh = (
              "timeout 60 ssh -n -i /root/id_ecdsa -o StrictHostKeyChecking=no"
              " -o UserKnownHostsFile=/dev/null -o BatchMode=yes -o ConnectTimeout=10"
              " -p 2222 fixture@${machineIP}"
          )
          assert client.succeed(f"{ssh} id -un").strip() == "fixture"
          offered = client.fail(f"{ssh} -o PreferredAuthentications=none true 2>&1")
          assert "Permission denied (publickey)." in offered, offered

      with subtest("parity: the first generation's items exist"):
          machine.wait_for_unit("nacre-parity.service")
          parity["check"]("first", machine.execute)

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
          # A profile package is a system package, not a home package.
          lsd = machine.succeed("su - fixture -c 'command -v lsd'").strip()
          assert lsd == "/run/current-system/sw/bin/lsd", lsd

      with subtest("native settings match the configuration"):
          machine.succeed("test \"$(hostname)\" = nixfixture")
          machine.succeed("readlink /etc/localtime | grep -q Europe/Berlin")
          machine.succeed("grep -q '^LANG=en_US.UTF-8' /etc/locale.conf")
          locales = machine.succeed("locale -a").split()
          assert {"ur_PK", "sr_RS@latin"} <= set(locales), locales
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
          first_system = before.strip()
          system_uid = machine.succeed("id -u fixture-sys").strip()
          plan = machine.succeed("${deploy} --plan 2>&1")
          assert "would" in plan, plan
          for line in ["sysctl vm.swappiness: 13 -> 60", "unload kernel module dummy"]:
              assert line in plan, plan
          assert machine.succeed("readlink -f /run/current-system") == before

      with subtest("switch activates the second generation"):
          firewall_invocation = machine.succeed("systemctl show -P InvocationID nacre-firewall.service")
          # The booted test system is not registered; register it as the first generation.
          machine.succeed("nix-env -p /nix/var/nix/profiles/system --set $(readlink -f /run/current-system)")
          # switch-to-configuration activates the units of each user that logind lists. A user
          # manager that still stops after the ssh logout fails that activation (exit 4) or drops
          # the user before its GID is read. Switch only after logind lists no user.
          machine.wait_until_succeeds("test -z \"$(loginctl list-users --no-legend)\"")
          machine.succeed("${deploy}")
          current = machine.succeed("readlink -f /run/current-system").strip()
          assert current != before.strip()
          assert machine.succeed("readlink -f /nix/var/nix/profiles/system").strip() == current

      with subtest("parity: the second generation withdraws each item"):
          parity["check"]("second", machine.execute)

      with subtest("the second generation withdraws and adds items"):
          machine.fail("systemctl is-active fixture-hello.service")
          machine.fail("test -e /etc/systemd/system/fixture-hello.service")
          machine.succeed("systemctl is-active fixture-second.service")
          machine.fail("test -e /etc/nacre-fixture/text.conf")
          machine.succeed("grep -qx 'generation = 2' /etc/nacre-fixture/second.conf")
          machine.fail("command -v htop")
          machine.succeed("command -v tree")
          machine.succeed("test \"$(sysctl -n vm.dirty_ratio)\" = 17")
          machine.succeed("test \"$(sysctl -n vm.swappiness)\" = 60")
          machine.fail("lsmod | grep -qw dummy")
          assert machine.succeed("id -u fixture-sys").strip() == system_uid
          machine.succeed("grep '^fixture-sys:' /etc/shadow | cut -d: -f2 | grep -q '^!'")
          machine.wait_for_unit("nacre-home-fixture.service")
          machine.succeed("grep -qx 2 /home/fixture/nacre-generation")
          machine.succeed("grep -qx 'Fixture@nixfixture' /home/fixture/nacre-identity")

      with subtest("firewall: a rule change reloads the table without a restart"):
          assert machine.succeed("systemctl show -P InvocationID nacre-firewall.service") == firewall_invocation
          client.succeed("curl -sf --max-time 5 http://${machineIP}:8082/")
          before = refused_lines("in")
          client.fail("curl -sf --max-time 3 http://${machineIP}:8081/")
          assert refused_lines("in") == before, "logging = off still logs"

      with subtest("firewall: the fallback table fails closed"):
          machine.succeed(
              "mkdir -p /run/systemd/system/nacre-firewall.service.d",
              "printf '[Service]\\nExecStart=\\nExecStart=/run/current-system/sw/bin/nft -f /nonexistent\\n'"
              " >/run/systemd/system/nacre-firewall.service.d/broken.conf",
              "systemctl daemon-reload",
          )
          machine.fail("systemctl restart nacre-firewall.service")
          machine.wait_until_succeeds("systemctl is-active nacre-firewall-fallback.service")
          client.fail("curl -sf --max-time 3 http://${machineIP}:8082/")
          machine.succeed("curl -sf --max-time 5 http://127.0.0.1:8082/")
          machine.succeed(
              "rm -r /run/systemd/system/nacre-firewall.service.d",
              "systemctl daemon-reload",
              "systemctl restart nacre-firewall.service",
          )
          machine.fail("systemctl is-active nacre-firewall-fallback.service")
          client.succeed("curl -sf --max-time 5 http://${machineIP}:8082/")

      with subtest("rollback switches the whole system to the first generation"):
          machine.succeed("mkdir -p /tmp/checkout && echo '{}' > /tmp/checkout/flake.nix")
          nacre = machine.succeed("su - fixture -c 'command -v nacre'").strip()
          listing = machine.succeed(f"{nacre} --dir /tmp/checkout generations")
          assert len(listing.splitlines()) == 2, listing
          machine.succeed(f"{nacre} --dir /tmp/checkout rollback")
          assert machine.succeed("readlink -f /run/current-system").strip() == first_system
          machine.succeed("systemctl is-active fixture-hello.service")
          machine.wait_for_unit("nacre-home-fixture.service")
          machine.fail("test -e /home/fixture/nacre-generation")
    '';
}
