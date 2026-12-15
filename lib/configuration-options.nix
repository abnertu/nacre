# Shared options of every Nacre machine: host identity, native settings,
# packages, boot, initramfs and login accounts. Feature options
# live in each feature's module.nix; cross-field rules live in
# configuration-assertions.nix.
{ lib }:
let
  inherit (lib) mkOption types;

  profileRegistry = import ../profiles;
  # The per-account switches of the feature registry.
  featureSwitches = lib.foldl' (all: entry: all // entry.switches or { }) { } (
    builtins.attrValues (import ../modules)
  );

  named = types.strMatching "[a-z][a-z0-9_-]*";
  absolute = types.strMatching "/.*";
  packageName = types.strMatching "[a-z0-9@._+-]+";
  moduleName = types.strMatching "[a-zA-Z0-9_-]+";

  # An enable option that defaults to true.
  enabledByDefault =
    description:
    lib.mkEnableOption description
    // {
      default = true;
    };

  # One enable option for each registry entry, described by the registry.
  switches =
    registry:
    lib.mapAttrs (_: entry: {
      enable = lib.mkEnableOption entry.description // {
        default = entry.default or true;
      };
    }) registry;

  user = types.submodule {
    options = {
      description = mkOption {
        type = types.str;
        description = "Login account description (the GECOS field).";
      };
      homeDirectory = mkOption {
        type = types.strMatching "/home/[a-zA-Z0-9_-]+(/[a-zA-Z0-9_-]+)*";
        description = "Login home: named path segments under /home.";
      };
      stateVersion = mkOption {
        type = types.strMatching "[0-9]{2}\\.[0-9]{2}";
        description = "Home Manager compatibility version. Keep it fixed through routine updates.";
      };
      admin = mkOption {
        type = types.bool;
        default = false;
        description = "Whether this login account is an administrator.";
      };
      groups = mkOption {
        type = types.listOf named;
        default = [ ];
        description = "Additional native groups of the login account.";
      };
      profiles = switches profileRegistry;
      modules = switches featureSwitches;
      homeModules = mkOption {
        type = types.listOf types.path;
        default = [ ];
        description = "Additional Home Manager modules for this account.";
      };
      sources = mkOption {
        type = types.submodule {
          options = {
            neovim = mkOption {
              type = types.nullOr types.path;
              default = null;
              # Normalize sources to strings instead of traversing flake inputs.
              apply = source: if source == null then null else "${source}";
              description = "Neovim configuration source projected into ~/.config. Null uses Nacre's pinned input.";
            };
            hyprland = mkOption {
              type = types.nullOr types.path;
              default = null;
              apply = source: if source == null then null else "${source}";
              description = "Hyprland configuration source projected into ~/.config. Null uses Nacre's bundled configuration.";
            };
          };
        };
        default = { };
        description = "Configuration sources that replace Nacre's defaults for this account.";
      };
      development = mkOption {
        type = types.submodule {
          options = {
            neovimPath = mkOption {
              type = types.nullOr absolute;
              default = null;
              description = "Absolute path to a local Neovim configuration worktree, linked instead of a source.";
            };
            hyprlandPath = mkOption {
              type = types.nullOr absolute;
              default = null;
              description = "Absolute path to a writable Hyprland checkout with Nacre's bundled configuration layout.";
            };
            skillsPath = mkOption {
              type = types.nullOr absolute;
              default = null;
              description = "Absolute path to a local checkout of the abnertu skills repository. Each selected skill of the `abnertu` bundle links into it instead of the locked source.";
            };
            links = mkOption {
              type = types.attrsOf absolute;
              default = { };
              example = {
                ".p10k.zsh" = "/home/alice/src/nacre/files/home/.p10k.zsh";
                ".config/ghostty" = "/home/alice/src/dotfiles/ghostty";
              };
              description = "Home files linked to local paths, keyed by their path relative to the home directory. Each link replaces the declared source of its target, so an edit applies without a deployment.";
            };
          };
        };
        default = { };
        description = "Local worktrees that the account develops in place.";
      };
      home = mkOption {
        type = types.deferredModule;
        default = { };
        description = "Home Manager overrides merged after the reusable configuration.";
      };
    };
  };
in
{
  networking = {
    hostname = {
      enable = enabledByDefault "native hostname management";
      name = mkOption {
        type = named;
        description = "Host identity and deployment output prefix.";
      };
    };
  };

  boot = {
    grub.kernelParams = mkOption {
      type = types.listOf (types.strMatching "[A-Za-z0-9_][A-Za-z0-9_.-]*(=[A-Za-z0-9_.,:/+@%=-]+)?");
      default = [ ];
      example = [ "fbcon=nodefer" ];
      description = "Arguments added to the normal Linux entries of an installed Arch GRUB menu.";
    };
    kernelModules = mkOption {
      type = types.listOf moduleName;
      default = [ ];
      apply = lib.unique;
      description = "Kernel modules loaded at boot and, when absent, at runtime.";
    };
    kernel.sysctl = mkOption {
      type = types.attrsOf (types.nullOr (types.either types.str types.int));
      default = { };
      # A null value withdraws a lower-priority definition and leaves no key.
      apply = lib.filterAttrs (_: value: value != null);
      example = {
        "vm.swappiness" = 10;
      };
      description = "Kernel parameters applied at boot and at runtime. Null withdraws a default.";
    };
    kernel.sysctlModules = mkOption {
      type = types.attrsOf moduleName;
      default = { };
      example = {
        "net.bridge.bridge-nf-call-iptables" = "br_netfilter";
      };
      description = "The kernel module that supplies each declared sysctl key.";
    };
  };

  security.fileCapabilities = mkOption {
    type = types.listOf (
      types.submodule {
        options = {
          path = mkOption {
            type = absolute;
            description = "Absolute path of the native executable.";
          };
          capability = mkOption {
            type = types.str;
            example = "cap_sys_admin=p";
            description = "Capability set in `setcap` syntax.";
          };
          package = mkOption {
            type = packageName;
            description = "Native package that installs the executable.";
          };
        };
      }
    );
    default = [ ];
    description = "File capabilities that deployment sets on native executables.";
  };

  nix.settings = mkOption {
    type = types.attrsOf (
      types.oneOf [
        types.bool
        types.int
        types.str
        (types.listOf types.str)
      ]
    );
    default = { };
    description = ''
      Settings of the managed block in /etc/nix/nix.conf. Each key overrides its baseline alone:
      `experimental-features` (`nix-command`, `flakes`), `max-jobs = "auto"`, `cores = 0`,
      `max-substitution-jobs = 64`, `http-connections = 50` and `http2 = false`. Nacre sets `trusted-users` to
      root, `@wheel` and the deployment user.
    '';
  };

  nixpkgs.hostPlatform = mkOption {
    type = types.enum [ "x86_64-linux" ];
    default = "x86_64-linux";
    description = "Platform that Nix builds for, such as `x86_64-linux`.";
  };

  # Each feature with a NixOS module states it here; the NixOS platform imports the list.
  nixos.modules = mkOption {
    type = types.listOf types.deferredModule;
    default = [ ];
    internal = true;
    description = "NixOS modules that features contribute to the NixOS platform.";
  };

  # A NixOS module, not the system packages, installs these packages.
  nixos.modulePackages = mkOption {
    type = types.listOf types.str;
    default = [ ];
    internal = true;
    description = "Logical names of the installed packages that a feature's NixOS module loads. The NixOS platform keeps them out of the system packages.";
  };

  deployment = {
    platform = mkOption {
      type = types.enum [
        "arch"
        "nixos"
      ];
      default = "arch";
      description = "Platform that realizes the configuration on the host.";
    };
    username = mkOption {
      type = named;
      description = "Administrator account that runs the deployment. On Arch it must exist before deployment.";
    };
    groups = mkOption {
      type = types.listOf named;
      default = [ ];
      apply = lib.unique;
      description = "Groups that the deployment user joins for features.";
    };
  };

  hardware = {
    initramfs = {
      enable = enabledByDefault "managed initramfs module addition";
      modules = mkOption {
        type = types.listOf moduleName;
        default = [ ];
        description = "Modules that the host must load early, added to the initramfs.";
      };
      images = mkOption {
        type = types.listOf (types.strMatching "/boot/[^/]+(/[^/]+)*");
        default = [ ];
        description = "Expected native /boot initramfs images. Arch needs at least one.";
      };
    };
  };

  users.users = mkOption {
    type = types.attrsOf user;
    default = { };
    description = "Human login accounts, keyed by user name. On Arch they must exist before deployment. NixOS creates them.";
  };

  users.groups = mkOption {
    type = types.attrsOf (types.submodule { });
    default = { };
    description = "System groups that systemd-sysusers creates, keyed by name. Withdrawal keeps the group.";
  };

  users.systemUsers = mkOption {
    type = types.attrsOf (
      types.submodule {
        options = {
          group = mkOption {
            type = types.str;
            description = "Primary group of the system account. It must be a `users.groups` entry.";
          };
          description = mkOption {
            # No character that ends or extends a sysusers.d field.
            type = types.strMatching "[^:%\"\\\\[:cntrl:]]*";
            default = "";
            description = "The GECOS field of the system account.";
          };
          home = mkOption {
            type = types.strMatching "/|(/[A-Za-z0-9_+-][A-Za-z0-9._+-]*)+";
            default = "/";
            description = "Home directory of the system account: `/` or a normalized absolute path.";
          };
        };
      }
    );
    default = { };
    description = "System accounts that systemd-sysusers creates, keyed by name. They get no home composition. Withdrawal disables an account and keeps it.";
  };

  assertions = mkOption {
    type = types.listOf (
      types.submodule {
        options = {
          assertion = mkOption { type = types.bool; };
          message = mkOption { type = types.str; };
        };
      }
    );
    default = [ ];
    internal = true;
    description = "Cross-field invariants checked after evaluation.";
  };
}
