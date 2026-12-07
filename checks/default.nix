# Repository checks: projected assets, workflows, the nacre CLI, deployment
# ordering, the arch-switch interface and the Justfile.
{
  pkgs,
  lib,
  arch-switch,
  archDeployment,
  deploymentName,
  # The fixture's package manifest and home generation, for the nacre CLI.
  packageManifest,
  homeGeneration,
}:
{
  home-source-assets = import ./assets.nix { inherit pkgs; };
  # actionlint also runs shellcheck on each workflow `run` script.
  workflow =
    pkgs.runCommand "github-workflow-check"
      {
        nativeBuildInputs = [
          pkgs.actionlint
          pkgs.shellcheck
        ];
      }
      ''
            actionlint ${../.github/workflows}/*.yml
        touch "$out"
      '';
  nacre-cli =
    let
      nacre = import ../lib/cli/nacre { inherit lib pkgs; };
    in
    pkgs.runCommand "nacre-cli"
      {
        nativeBuildInputs = [
          pkgs.python3
          pkgs.bash
          pkgs.git
          pkgs.zsh
          pkgs.nix
        ];
      }
      ''
        NACRE_FIXTURE_MANIFEST=${packageManifest} NACRE_FIXTURE_GENERATION=${homeGeneration} \
          python ${../lib/cli/nacre/tests/test_nacre.py} ${nacre}/bin/nacre ${../lib/cli/nacre/nacre}
        python ${../lib/cli/nacre/tests}/test_completions.py ${nacre}
        touch "$out"
      '';
  install-iso-guard =
    pkgs.runCommand "install-iso-guard"
      {
        nativeBuildInputs = [
          pkgs.bash
          pkgs.git
          pkgs.python3
        ];
      }
      ''
        python ${../scripts}/tests/test_install_iso.py ${../scripts}/install.sh
        touch "$out"
      '';
  deployment-ordering =
    pkgs.runCommand "deployment-ordering"
      {
        nativeBuildInputs = [
          pkgs.python3
          pkgs.bash
          pkgs.coreutils
        ];
      }
      ''
        python ${../lib/deployment/tests/test_deployment.py} ${../lib/deployment/deploy.sh} ${../lib/deployment/home/switch.sh}
        touch "$out"
      '';
  arch-switch-interface = pkgs.runCommand "arch-switch-interface-check" { } ''
    # Packaged wrappers must preserve argument rejection before touching live state.
    status=0
    ${arch-switch}/bin/arch-switch --check --update >out 2>err || status=$?
    test "$status" -eq 2
    status=0
    ${archDeployment}/bin/${deploymentName} --plan --update >out 2>err || status=$?
    test "$status" -eq 2
    touch "$out"
  '';
  justfile =
    let
      source = lib.fileset.toSource {
        root = ../.;
        fileset = lib.fileset.unions [
          ../Justfile
          ../lib/cli/nix.sh
          ./tests/test_cli.py
        ];
      };
    in
    pkgs.runCommand "justfile-check"
      {
        nativeBuildInputs = [
          pkgs.bash
          pkgs.coreutils
          pkgs.just
          pkgs.python3
        ];
      }
      ''
        python ${source}/checks/tests/test_cli.py ${source}
        touch "$out"
      '';
}
