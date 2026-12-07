# SSH remote login: an OpenSSH server with key authentication and the same
# hardened settings on Arch and NixOS, its keys and its firewall port.
{ config, lib, ... }:
let
  inherit (lib) mkOption types;
  cfg = config.services.ssh.remote;
  arch = config.deployment.platform == "arch";
  # Both platforms read the same key files: the operator's own file in the
  # home, then the file that Nacre writes.
  keyFiles = [
    ".ssh/authorized_keys"
    "/etc/ssh/authorized_keys.d/%u"
  ];
  keyFile = account: "ssh/authorized_keys.d/${account}";
  keyText = keys: lib.concatMapStrings (key: "${key}\n") keys;
  # sshd keeps the first value that it reads, so this drop-in sorts first.
  dropin = ''
    # Nacre: services.ssh.remote
    Port ${toString cfg.port}
    PermitRootLogin no
    PasswordAuthentication ${if cfg.passwordAuthentication then "yes" else "no"}
    KbdInteractiveAuthentication no
    AuthorizedKeysFile ${toString keyFiles}
  '';
  keys = lib.filterAttrs (_: list: list != [ ]) cfg.authorizedKeys;
in
{
  options.services.ssh.remote = {
    enable = lib.mkEnableOption "the OpenSSH server for remote login";
    port = mkOption {
      type = types.ints.between 1 65535;
      default = 22;
      example = 2222;
      description = "TCP port that sshd listens on. The firewall allows it.";
    };
    passwordAuthentication = mkOption {
      type = types.bool;
      default = false;
      description = "Whether sshd accepts passwords. Keyboard-interactive login stays off.";
    };
    authorizedKeys = mkOption {
      # One non-empty line: options and `cert-authority` lines work.
      type = types.attrsOf (types.listOf (types.strMatching "[^\n\r]*[^\n\r[:space:]][^\n\r]*"));
      default = { };
      example = {
        alice = [ "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExample alice@laptop" ];
      };
      description = ''
        Public keys that may log in, by login account. Each key is one
        `authorized_keys` line. Nacre writes them to `/etc/ssh/authorized_keys.d/<account>`.
        Keys in `~/.ssh/authorized_keys` work too.
      '';
    };
  };

  config = lib.mkMerge [
    (lib.mkIf cfg.enable {
      networking.firewall.rules = [
        {
          protocol = "tcp";
          fromPort = cfg.port;
        }
      ];
      environment.etc = lib.mkIf arch (
        {
          "ssh/sshd_config.d/00-nix-config.conf".text = dropin;
        }
        // lib.mapAttrs' (
          account: list:
          lib.nameValuePair (keyFile account) {
            text = keyText list;
            adopt = true;
          }
        ) keys
      );
      # A change reloads sshd; open sessions stay.
      systemd.services.sshd = lib.mkIf arch {
        package = "openssh";
        reloadTriggers = map (name: config.environment.etc.${name}.trigger) (
          [ "ssh/sshd_config.d/00-nix-config.conf" ] ++ map keyFile (builtins.attrNames keys)
        );
      };
      nixos.modules = [
        {
          services.openssh = {
            enable = true;
            ports = [ cfg.port ];
            openFirewall = false;
            authorizedKeysInHomedir = false;
            authorizedKeysFiles = lib.mkForce keyFiles;
            settings = {
              PermitRootLogin = "no";
              PasswordAuthentication = cfg.passwordAuthentication;
              KbdInteractiveAuthentication = false;
            };
          };
          users.users = lib.mapAttrs (_: list: { openssh.authorizedKeys.keys = list; }) keys;
        }
      ];
    })
    {
      # Package inventory of logical names. modules/packages/catalog.nix maps them
      # and tells you how to change them. `required` lists the packages that a Nacre
      # unit, session, alias or configuration file starts or loads.
      packageInventory.ssh = {
        inherit (cfg) enable;
        required = [ "openssh" ];
      };
    }
  ];
}
