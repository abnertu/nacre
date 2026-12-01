# Runner owns native instance state; this module owns only its Arch wiring.
{
  config,
  lib,
  pkgs,
  inputs,
  ...
}:
let
  cfg = config.services.gitlabRunner;
  public = import ./interface.nix {
    inherit lib;
    inherit (cfg) configFiles;
  };
in
{
  options.services.gitlabRunner = {
    enable = lib.mkEnableOption "deployment of the declared GitLab Runner instances";
    configFiles = lib.mkOption {
      type = lib.types.listOf lib.types.path;
      default = [ ];
      description = ''
        Public instance TOML files, named after their instances.
        The first file's directory bounds all selected files, shared bases and relative CA certificates.
        Declared files expose the configured runnerctl output independently of deployment enablement.
      '';
    };
    package = lib.mkOption {
      type = lib.types.package;
      readOnly = true;
      internal = true;
      description = "The runnerctl controller configured with the declared files.";
    };
  };

  config.services.gitlabRunner.package = import ./configured-controller.nix {
    inherit lib pkgs;
    inherit (public) root configFiles;
    controller =
      (inputs.gitlab-runner
        or (throw "Runner controller input is unavailable; complete compatible controller input adoption")
      ).packages.${pkgs.stdenv.hostPlatform.system}.runnerctl;
  };

  # Package inventory of logical names. modules/packages/catalog.nix maps them
  # and tells you how to change them. `required` lists the packages that a Nacre
  # unit, session, alias or configuration file starts or loads.
  # Shared container packages remain with virtualization.
  config.packageInventory.gitlab-runner = {
    inherit (cfg) enable;
    required = [ "slirp4netns" ];
  };
  config.arch = lib.mkIf cfg.enable {
    extensions.gitlab-runner = {
      label = "GitLab Runner";
      adapter = ./adapter.py;
      manifest = {
        executable = "${cfg.package}/bin/runnerctl";
        inherit (public) instances;
      };
      purge = true;
    };
  };
}
