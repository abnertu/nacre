# Login and system accounts and system groups. userborn disables a removed
# account or group and never deletes it, so a UID is never reused.
{ checked }:
{ lib, pkgs, ... }:
let
  inherit (checked.deployment) username;
in
{
  services.userborn.enable = true;
  # The deployment user's home configures zsh and starts the desktop from
  # .zprofile. Other accounts get no home and keep the NixOS default shell.
  # /etc/zshenv loads the NixOS environment; the home owns completion and prompt,
  # as Arch's /etc/zsh leaves them to the user.
  programs.zsh = {
    enable = true;
    enableGlobalCompInit = false;
    promptInit = "";
  };
  users.users =
    lib.mapAttrs (name: user: {
      isNormalUser = true;
      # Above NixOS's mkDefault bash, below a machine's own definition.
      shell = lib.mkIf (name == username) (lib.mkOverride 900 pkgs.zsh);
      home = user.homeDirectory;
      inherit (user) description;
      # As on Arch, only the deployment user gets the declared groups.
      extraGroups = lib.optionals (name == username) (
        lib.optional user.admin "wheel" ++ user.groups ++ checked.deployment.groups
      );
    }) checked.users.users
    // lib.mapAttrs (_: user: {
      isSystemUser = true;
      inherit (user) group description home;
    }) checked.users.systemUsers;
  users.groups = lib.mapAttrs (_: _: { }) checked.users.groups;
}
