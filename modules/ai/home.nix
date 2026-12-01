# The home files of Codex, Claude and agent skills.
{
  lib,
  pkgs,
  inputs,
  nacreConfig,
  ...
}:
(import ./default.nix {
  inherit lib;
  config = import ./interface.nix {
    inherit lib;
    raw = nacreConfig.programs.ai;
  };
  skillSources = {
    inherit (inputs)
      matt-pocock-skills
      obsidian-skills
      vercel-skills
      abnertu-skills
      ;
    gh = pkgs.gh.src;
  };
}).homeModule
