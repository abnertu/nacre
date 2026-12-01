# The Nix packages of the Neovim configuration; homes with the dev profile
# receive them.
{ config, lib, ... }:
let
  nix = map (name: {
    inherit name;
    source = "nix";
  });
in
{
  # Package inventory of logical names. modules/packages/catalog.nix maps them
  # and tells you how to change them. `required` lists the packages that a Nacre
  # unit, session, alias or configuration file starts or loads.
  config.packageInventory.neovim = {
    enable = lib.any (account: account.profiles.dev.enable) (builtins.attrValues config.users.users);
    profile = "dev";
    required = nix [ "neovim" ];
    defaults = nix [
      "lazygit"
      "tree-sitter"
    ];
  };
}
