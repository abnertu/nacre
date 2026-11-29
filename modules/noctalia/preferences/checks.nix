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
pkgs.runCommand "noctalia-config-tests" { } ''
  ${adapterPython}/bin/python ${./tests/test_sync.py} ${./.}/sync.py     ${externalSnapshot "external-first.toml"} ${externalSnapshot "external-second.toml"}
  touch "$out"
''
