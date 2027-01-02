# The noctalia-config command: capture and deploy reviewed preferences.
{
  pkgs,
  adapterPython,
  username,
  homeConfiguration,
  systemBin,
  platform,
  # workstation.noctalia.pluginIds
  plugins,
}:
pkgs.writeShellApplication {
  name = "noctalia-config";
  runtimeInputs = [
    pkgs.git
  ];
  text = ''
    exec ${adapterPython}/bin/python ${./.}/sync.py \
      --user ${pkgs.lib.escapeShellArg username} \
      --home-configuration ${pkgs.lib.escapeShellArg homeConfiguration} \
      --system-bin ${pkgs.lib.escapeShellArg systemBin} \
      --platform ${pkgs.lib.escapeShellArg platform} \
      ${pkgs.lib.concatMapStringsSep " " (id: "--plugin ${id}") plugins} "$@"
  '';
}
