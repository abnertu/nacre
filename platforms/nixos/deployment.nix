# The NixOS deployment program: switch to the built system as
# `nixos-rebuild switch` does, or show its dry activation.
{
  pkgs,
  deploymentName,
  toplevel,
}:
pkgs.writeShellApplication {
  name = deploymentName;
  text = ''
    readonly deployment_name=${pkgs.lib.escapeShellArg deploymentName}
    readonly toplevel=${toplevel}
  ''
  + builtins.readFile ./deploy.sh;
}
