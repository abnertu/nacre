# Neovim configuration projection into ~/.config/nvim.
{
  config,
  inputs,
  lib,
  user,
  ...
}:
let
  baseline = (import ../../lib/baseline.nix lib).tree;
  neovimPath = user.development.neovimPath;
  targets = if neovimPath != null then [ ] else [ "nvim" ];
in
{
  imports = [
    (import ../../lib/home/projection-safety.nix {
      inherit targets;
      activationName = "checkNvimProjection";
    })
  ];
  xdg.configFile."nvim" = baseline (
    if neovimPath != null then
      {
        source = config.lib.file.mkOutOfStoreSymlink neovimPath;
      }
    else
      {
        source = if user.sources.neovim != null then user.sources.neovim else inputs.nvim-config;
      }
  );

  programs.zsh.shellAliases.v = baseline "nvim";
}
