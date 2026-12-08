# The home files of Codex, Claude and agent skills.
{
  lib,
  pkgs,
  inputs,
  config,
  nacreConfig,
  user,
  ...
}:
let
  feature = import ./default.nix {
    inherit lib;
    config = nacreConfig.ai.resolved;
    skillSources = {
      inherit (inputs)
        matt-pocock-skills
        obsidian-skills
        vercel-skills
        abnertu-skills
        ;
      gh = pkgs.gh.src;
    };
  };
  inherit (user.development) skillsPath;
  # The abnertu skills that link into the account's checkout.
  localSkills = lib.optionalAttrs (skillsPath != null) (
    lib.mapAttrs (_: path: "${skillsPath}/${path}") feature.localSkillBundle.skills
  );
in
{
  imports = [ feature.homeModule ];
  home.file = lib.mkMerge (
    map (
      directory:
      lib.mapAttrs' (
        name: path:
        lib.nameValuePair "${directory}/${name}" {
          source = lib.mkForce (config.lib.file.mkOutOfStoreSymlink path);
        }
      ) localSkills
    ) feature.localSkillBundle.directories
  );
  home.activation.checkSkillsCheckout = lib.mkIf (localSkills != { }) (
    lib.hm.dag.entryBefore [ "checkLinkTargets" ] ''
      for path in ${
        lib.escapeShellArgs (map (path: "${path}/SKILL.md") (builtins.attrValues localSkills))
      }; do
        if [[ ! -f "$path" ]]; then
          printf 'Missing skill development file: %s\n' "$path" >&2
          exit 1
        fi
      done
    ''
  );
}
