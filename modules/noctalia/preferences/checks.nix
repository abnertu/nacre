# Tests of the noctalia-config sync logic.
{ pkgs, adapterPython }:
let
  externalSnapshot =
    name:
    pkgs.writeText name ''
      [theme]
      mode = "dark"
    '';
in
pkgs.runCommand "noctalia-config-tests" { nativeBuildInputs = [ pkgs.bash ]; } ''
  ${adapterPython}/bin/python ${./tests/test_sync.py} ${./.}/sync.py \
    ${externalSnapshot "external-first.toml"} ${externalSnapshot "external-second.toml"} \
    ${pkgs.procps}/bin
  touch "$out"
''
