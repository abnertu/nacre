# The packages of the Neovim configuration; the machine installs them while
# an account selects the dev profile.
{ config, lib, ... }:
{
  # Package inventory of logical names. modules/packages/catalog.nix maps them
  # and tells you how to change them. `required` lists the packages that a Nacre
  # unit, session, alias or configuration file starts or loads.
  config.packageInventory.neovim = {
    enable = lib.any (account: account.profiles.dev.enable) (builtins.attrValues config.users.users);
    required = [ "neovim" ];
    defaults = [
      "lazygit"
      "tree-sitter"
    ];
  };
}
