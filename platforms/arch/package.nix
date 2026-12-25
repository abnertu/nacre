# The arch-switch package: the switch program and the configuration of every
# Arch adapter, built from the merged `arch` contributions.
{
  lib,
  pkgs,
  # The checked configuration; `arch` holds the merged native contributions.
  config,
  systemSettings,
  aiConfig,
  aiArtifacts,
  llamaSwap,
  adapterPython ? pkgs.python3,
}:
let
  inherit (config) arch;
  inherit (config.deployment) username;
  # The adapters and the engine that they share, without tests.
  source = lib.fileset.toSource {
    root = ./.;
    fileset =
      lib.fileset.difference
        (lib.fileset.unions (
          map (lib.fileset.fileFilter (file: file.hasExt "py")) [
            ./core
            ./engine
            ./system
          ]
        ))
        (
          lib.fileset.unions [
            ./core/tests
            ./engine/tests
            ./system/tests
          ]
        );
  };
  core = import ./core {
    inherit lib pkgs config;
    # What each extension ran with, so core can run its purge phase after it goes away.
    extensions = lib.mapAttrsToList (name: extension: {
      inherit name;
      inherit (extension) purge;
      adapter = "${extension.adapter}";
      manifest = "${manifests.${name}}";
      python = "${adapterPython}/bin/python3";
    }) arch.extensions;
  };
  ai = import ./ai {
    inherit lib pkgs llamaSwap;
    config = aiConfig;
    artifacts = aiArtifacts;
    tailscale = config.services.tailscale.enable;
  };
  # One manifest per adapter; checks validate them against the Python schemas.
  manifests = {
    core = core.manifestFile;
    system = systemSettings.manifest;
    ai = ai.manifest;
  }
  // lib.mapAttrs (
    name: extension: pkgs.writeText "arch-${name}.json" (builtins.toJSON extension.manifest)
  ) arch.extensions;
in
(pkgs.runCommand "arch-switch"
  {
    nativeBuildInputs = [ pkgs.makeWrapper ];
    meta.mainProgram = "arch-switch";
    config = builtins.toJSON {
      fsRoot = "";
      nativeBin = "/usr/bin";
      adapterPython = "${adapterPython}/bin/python3";
      adapters = {
        core = {
          adapter = "${source}/core/adapter.py";
          manifest = manifests.core;
        };
        system = {
          adapter = "${source}/system/adapter.py";
          manifest = manifests.system;
        };
        ai = {
          adapter = "${source}/engine/adapter.py";
          manifest = manifests.ai;
        };
      }
      // lib.mapAttrs (name: extension: {
        adapter = "${extension.adapter}";
        manifest = manifests.${name};
      }) arch.extensions;
      # Resource groups, each with an adapter of its name. An undeclared one is
      # empty: it only withdraws what an earlier deployment left.
      groups = [
        {
          name = "ai";
          label = "AI";
          declared = ai.llama;
          notReady = "llama.cpp build/model is not prepared; run 'nacre ai prepare'";
        }
      ];
      # Feature and machine adapters converge after built-in optional modules.
      extensions = lib.mapAttrsToList (name: extension: {
        inherit name;
        inherit (extension)
          label
          requires
          notReady
          purge
          ;
      }) arch.extensions;
      lizardbyteConf = "${./files/pacman-lizardbyte.conf}";
      curl = "${pkgs.curl}/bin/curl";
      tar = "${pkgs.libarchive}/bin/bsdtar";
      expectedUser = username;
      inherit (arch)
        pacman
        lizardbyte
        aur
        hold
        patched
        ;
      userServices = config.systemd.user.enabledUnits;
      inherit (arch) snapshot;
      aurLock = arch.aurLocked;
      makepkgAgents = arch.makepkgDownload.agents;
      makepkgDropin = arch.makepkgDownload.dropin;
      # Seconds between renewals of the sudo timestamp during a deployment.
      sudoRefresh = 60;
    };
    passAsFile = [ "config" ];
  }
  ''
    mkdir -p "$out/bin" "$out/share/arch-switch"
    cp "$configPath" "$out/share/arch-switch/config.json"
    makeWrapper ${adapterPython}/bin/python3 "$out/bin/arch-switch" \
      --add-flags "-I ${./switch.py} --config $out/share/arch-switch/config.json"
  ''
)
// {
  inherit manifests;
}
