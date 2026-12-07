# The hotspot-prepare package that creates the declared AP connection.
{
  pkgs,
  hotspot,
  adapterPython ? pkgs.python3,
}:
let
  inherit (pkgs) lib;
  # The program and the system adapter modules that it imports, without tests.
  # -E -s ignore the environment and user site-packages, like -I, but keep
  # the program's own store directory on the import path.
  source = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.difference (lib.fileset.fileFilter (file: file.hasExt "py") ./.) ./tests;
  };
in
pkgs.runCommand "hotspot-prepare"
  {
    nativeBuildInputs = [ pkgs.makeWrapper ];
    meta.mainProgram = "hotspot-prepare";
    config = builtins.toJSON {
      inherit hotspot;
      root = "/";
      tty = "/dev/tty";
      requireRoot = true;
      rootOwnership = true;
    };
    passAsFile = [ "config" ];
  }
  ''
    mkdir -p "$out/bin" "$out/share/hotspot-prepare"
    cp "$configPath" "$out/share/hotspot-prepare/config.json"
    makeWrapper ${adapterPython}/bin/python3 "$out/bin/hotspot-prepare" \
      --add-flags "-E -s ${source}/prepare_hotspot.py --config $out/share/hotspot-prepare/config.json"
  ''
