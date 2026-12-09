# The guest provisioning payload: the provisioner and the manifest that a new
# Windows installation in WinBoat applies at its first desktop.
{ pkgs, manifest }:
pkgs.runCommand "winboat-guest-provision" { } ''
  mkdir -p "$out"
  cp ${./guest-provision.ps1} "$out/provision.ps1"
  cp ${pkgs.writeText "manifest.json" (builtins.toJSON manifest)} "$out/manifest.json"
''
