# Build the real Home Manager configuration with and without preferences.
{
  pkgs,
  fixtures,
  adapterPython,
}:
let
  inherit (pkgs) lib;
  home = extra: (fixtures.home [ { users.users.fixture = extra; } ] "fixture").activationPackage;
  baseline = home {
    home.workstation.noctalia.preferencesFile = lib.mkForce null;
  };
  overlay = home { };
  disabled = home {
    modules.noctalia-config.enable = false;
  };
in
pkgs.runCommand "noctalia-preferences-check" { } ''
  ${adapterPython}/bin/python ${./tests/test_policy.py} ${./policy.py}
  ${adapterPython}/bin/python - <<'PY'
  from pathlib import Path
  import tomllib

  def projected(home):
      return Path(home) / "home-files/.config/noctalia/config.toml"

  baseline = tomllib.loads(projected("${baseline}").read_text())
  merged = tomllib.loads(projected("${overlay}").read_text())
  assert baseline and merged.keys() >= baseline.keys(), (baseline, merged)
  assert merged["bar"]["default"]["position"] == "bottom"
  assert merged["theme"] == baseline["theme"]
  assert not projected("${disabled}").is_symlink()
  PY
  touch "$out"
''
