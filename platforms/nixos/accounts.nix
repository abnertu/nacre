# Login and system accounts and system groups. userborn disables a removed
# account or group and never deletes it, so a UID is never reused.
{ checked }:
{ lib, ... }:
let
  inherit (checked.deployment) username;
in
{
  services.userborn.enable = true;
  users.users =
    lib.mapAttrs (name: user: {
      isNormalUser = true;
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
