# The packages of the Herdr workflow; the machine installs them while an
# account selects the dev profile.
{ config, lib, ... }:
{
  # Package inventory of logical names. modules/packages/catalog.nix maps them
  # and tells you how to change them. `required` lists the packages that a Nacre
  # unit, session, alias or configuration file starts or loads.
  config.packageInventory.herdr = {
    enable = lib.any (account: account.profiles.dev.enable) (builtins.attrValues config.users.users);
    # pcw is a Python script that starts Process Compose.
    required = [
      "herdr"
      "process-compose"
      "python"
    ];
  };
}
