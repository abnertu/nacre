# Nacre inputs, public machine-flake API, fixture outputs and repository checks.
{
  description = "Nacre: declarative installation and deployment of Arch Linux and NixOS machines from one typed Nix policy";
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";
    # The NixOS desktop stack, at the versions that the bundled configuration targets.
    nixpkgs-unstable.url = "github:NixOS/nixpkgs/nixos-unstable";

    home-manager = {
      url = "github:nix-community/home-manager/release-26.05";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    nvim-config = {
      url = "github:abnertu/orbit.nvim";
      flake = false;
    };

    herdr-compose = {
      url = "github:abnertu/herdr-compose";
      flake = false;
    };

    matt-pocock-skills = {
      url = "github:mattpocock/skills";
      flake = false;
    };

    obsidian-skills = {
      url = "github:kepano/obsidian-skills";
      flake = false;
    };

    vercel-skills = {
      url = "github:vercel-labs/skills";
      flake = false;
    };

    abnertu-skills = {
      url = "github:abnertu/skills";
      flake = false;
    };

    nix-adapter = {
      url = "github:abnertu/nix-adapter?ref=v0.10.1";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    gitlab-runner = {
      url = "github:abnertu/gitlab-runnerctl?ref=v0.8.0";
      inputs.nixpkgs.follows = "nixpkgs";
      inputs.nix-adapter.follows = "nix-adapter";
    };
  };

  outputs =
    inputs:
    let
      mkFlake = import ./lib/mk-flake.nix { inherit inputs; };
      inherit (inputs.nixpkgs) lib;
      system = "x86_64-linux";
      pkgs = inputs.nixpkgs.legacyPackages.${system};
      nixAdapter = inputs.nix-adapter.packages.${system}.nix-adapter;
      adapterPython = inputs.nix-adapter.packages.${system}.adapterPython;
      # Checks and the container test use the fixture machine, which enables
      # every feature, so they never depend on any real machine's configuration.
      fixture = ./checks/fixtures/configuration.nix;
      # The fixture also supplies this flake's machine outputs (#nacre,
      # #deployment): the shape every machine flake has, and what CI builds.
      machine = mkFlake { modules = [ fixture ]; };
      machinePackages = machine.packages.${system};
      home = machine.homeConfigurations."fixture@fixture";
      # Nacre's own nacre embeds its source revision, so install can tell a
      # release build; machine flakes keep the revision-free home package.
      nacre = import ./lib/cli/nacre {
        inherit lib pkgs;
        revision = inputs.self.rev or "";
      };
      runnerFixture = import ./modules/gitlab-runner/tests/integration.nix {
        inherit inputs pkgs adapterPython;
      };
      # Synthetic guest apps and registry values for the provisioner test.
      guestFixture =
        (import ./lib/eval-configuration.nix {
          inherit lib inputs;
          modules = [
            fixture
            ./checks/fixtures/winboat-guest.nix
          ];
        }).checked;
      # Disables hardware and kernel features a rootless container cannot provide.
      container = mkFlake {
        modules = [
          fixture
          ./checks/container/configuration.nix
          ./checks/container/arch.nix
          ./checks/container/package.nix
          ./checks/parity/first.nix
        ];
      };
      containerConfiguration = container.lib.configuration;
      # The container configuration with some declarations withdrawn.
      containerWithdrawn = mkFlake {
        modules = [
          fixture
          ./checks/container/configuration.nix
          ./checks/container/arch.nix
          ./checks/container/withdrawn.nix
        ];
      };
      # Generated references; `just docs` copies them under docs/.
      docs = pkgs.runCommand "nacre-docs" { } ''
        mkdir -p "$out/reference"
        cp ${
          pkgs.writeText "options.md" (
            import ./lib/docs/options.nix {
              inherit lib;
              nacreOptions = machine.lib.options;
              homeOptions = home.options;
            }
          )
        } "$out/reference/options.md"
        cp ${
          import ./lib/docs/cli.nix {
            inherit pkgs;
            inherit (machinePackages) nacre;
          }
        } "$out/reference/cli.md"
        cp ${
          pkgs.writeText "packages.md" (
            import ./modules/packages/reference.nix {
              inherit lib;
              # The WinBoat inventory registers only while enabled.
              inherit
                (import ./lib/eval-configuration.nix {
                  inherit lib inputs;
                  modules = [
                    fixture
                    { programs.winboat.enable = true; }
                  ];
                })
                config
                ;
            }
          )
        } "$out/reference/packages.md"
      '';
      # The NixOS fixture machine, built through the same entry point.
      nixosMachine = mkFlake {
        modules = [
          ./checks/fixtures/nixos/configuration.nix
          ./checks/fixtures/nixos/generation-1.nix
        ];
        nixosModules = [ ./checks/fixtures/nixos/hardware.nix ];
      };
      extensionPurge = mkFlake {
        modules = [
          fixture
          { arch.extensions.fixture.purge = true; }
        ];
      };
      # The AI group of the fixture with `llama` in place of its own settings.
      aiGroup =
        llama:
        (mkFlake {
          modules = [
            fixture
            { programs.ai = { inherit llama; }; }
          ];
        }).packages.${system}.arch-switch.manifests.ai;
      # The checks, by the job that runs them: CI reads these groups.
      vmChecks = {
        runner-native = import ./modules/gitlab-runner/tests/native-vm.nix { inherit inputs; };
        sunshine-profiles = import ./modules/sunshine/tests {
          inherit pkgs;
          inherit (inputs) home-manager;
        };
        nixos-lifecycle = import ./platforms/nixos/tests/lifecycle.nix { inherit inputs pkgs; };
        nixos-desktop = import ./platforms/nixos/tests/desktop.nix { inherit inputs pkgs; };
      };
      packageChecks = {
        # Its build runs the FreeRDP, answer-file and podman-compose tests, and
        # checks where the fixture's guest provisioning payload lands.
        winboat-package =
          (import ./modules/winboat/overlay.nix {
            inherit inputs;
            guestManifest = guestFixture.programs.winboat.guest.manifest;
          } pkgs pkgs).winboat;
        # The patched source with the recipe of nixpkgs, which no NixOS check
        # builds. Build Patched Noctalia runs the tests of the source.
        noctalia-package = (import ./modules/noctalia/overlay.nix { inherit inputs; } pkgs pkgs).noctalia;
      };
      otherChecks = {
        configuration = import ./checks/configuration.nix { inherit lib pkgs inputs; };
        runner-public-files = import ./modules/gitlab-runner/tests/public-files.nix { inherit lib pkgs; };
        runner-integration = runnerFixture.check;
        capabilities = import ./checks/capabilities.nix { inherit lib pkgs inputs; };
        firewall-ruleset = import ./checks/firewall.nix { inherit lib pkgs inputs; };
        gvfs-module-parts = import ./checks/gvfs-module-parts.nix { inherit lib pkgs inputs; };
        source-format = import ./checks/format.nix { inherit lib pkgs; };
        # A committed reference that differs from its generator is stale.
        docs-reference = pkgs.runCommand "docs-reference" { } ''
          if ! diff -ru ${./docs/reference} ${docs}/reference; then
            echo "docs/reference is stale; run just docs" >&2
            exit 1
          fi
          touch "$out"
        '';
        source-lint = import ./checks/lint.nix { inherit lib pkgs; };
        option-descriptions = import ./checks/option-descriptions.nix {
          inherit lib pkgs;
          nacreOptions = machine.lib.options;
          homeOptions = home.options;
        };
        python-types = import ./checks/python-types.nix {
          inherit lib pkgs;
          inherit nixAdapter;
        };
        arch-home = home.activationPackage;
        nixos-policy = import ./checks/nixos.nix { inherit lib pkgs inputs; };
        nixos-system = nixosMachine.nixosConfigurations.nixfixture.config.system.build.toplevel;
        nixos-deployment = nixosMachine.packages.${system}.deployment;
      }
      // (import ./checks {
        inherit lib pkgs;
        inherit (machine.lib) deploymentName;
        archDeployment = machinePackages.deployment;
        packageManifest = pkgs.writeText "package-manifest.json" (
          builtins.toJSON machine.lib.packageManifest
        );
        homeGeneration = home.activationPackage;
      })
      // (import ./platforms/arch/checks.nix {
        inherit pkgs adapterPython inputs;
        inherit (machinePackages)
          arch-switch
          llama-prepare
          hotspot-prepare
          ;
        aiChanged = aiGroup {
          hostCacheMiB = 173;
          proxy.httpsPort = 8443;
        };
        aiWithoutProxy = aiGroup { proxy.enable = false; };
        aiUndeclared = aiGroup { enable = false; };
        extensionPurgeSwitch = extensionPurge.packages.${system}.arch-switch;
        runnerManifest = runnerFixture.enabled.packages.${system}.arch-switch.manifests.gitlab-runner;
        etcPaths = pkgs.writeText "etc-paths.json" (
          builtins.toJSON {
            inherit (machine.lib.configuration.arch) etcReserved textPaths;
          }
        );
      })
      // (import ./lib/home/checks.nix {
        inherit
          pkgs
          inputs
          adapterPython
          home
          ;
      });
      checks = vmChecks // packageChecks // otherChecks;
    in
    lib.recursiveUpdate machine {
      lib = {
        inherit mkFlake;
        # CI builds each group in its own job.
        checkGroups = builtins.mapAttrs (_: builtins.attrNames) {
          vm = vmChecks;
          package = packageChecks;
          other = otherChecks;
        };
        # The guest provisioning payload of the fixture; the Windows workflow runs it.
        guestProvisionFixture = import ./modules/winboat/guest-provision.nix {
          inherit pkgs;
          inherit (guestFixture.programs.winboat.guest) manifest;
        };
        # What scripts/container-test.sh deploys, built by one Nix process:
        # both generations, the account attributes and the SSH test key.
        container =
          let
            inherit (containerConfiguration.deployment) username;
            inherit
              (import ./modules/ai {
                inherit lib;
                config = containerConfiguration.ai.resolved;
              })
              artifacts
              ;
          in
          pkgs.linkFarm "nacre-container-test" {
            deployment = container.packages.${system}.deployment;
            withdrawn = containerWithdrawn.packages.${system}.deployment;
            "attributes.json" = pkgs.writeText "nacre-container-attributes.json" (
              builtins.toJSON {
                inherit username;
                inherit (containerConfiguration.users.users.${username}) homeDirectory;
                hostname = containerConfiguration.networking.hostname.name;
                # What the generated Codex profile must request.
                codex = {
                  inherit (artifacts.server) port;
                  model = artifacts.models.${artifacts.profiles.default.model}.id;
                };
              }
            );
            # nixpkgs' snakeoil test key, which the container configuration declares.
            id_ecdsa = (import "${inputs.nixpkgs}/nixos/tests/ssh-keys.nix" pkgs).snakeOilPrivateKey;
          };
      };

      packages.${system} = {
        inherit nacre docs;
      };
      apps.${system} = {
        # `nix run github:abnertu/nacre/<tag>#nacre -- install` runs this app.
        nacre = {
          type = "app";
          program = "${nacre}/bin/nacre";
          meta.description = "Install, plan, switch and inspect this machine";
        };
        just = {
          type = "app";
          program = "${pkgs.just}/bin/just";
          meta.description = "Run development recipes before Home Manager is active";
        };
      };

      devShells.${system}.default = pkgs.mkShell {
        packages = [
          (pkgs.python3.withPackages (pythonPackages: [
            pythonPackages.jinja2
            pythonPackages.rich
            nixAdapter
          ]))
          pkgs.pyright
          pkgs.ruff
          pkgs.just
          pkgs.nix-output-monitor
          pkgs.nixfmt
          pkgs.shellcheck
          pkgs.shfmt
        ];
      };

      checks.${system} = checks;

      formatter.${system} = pkgs.nixfmt;
    };
}
