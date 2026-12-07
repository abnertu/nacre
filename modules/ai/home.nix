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
}).homeModule
