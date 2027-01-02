# The formatters and linters of scripts/source_files.py, and `program`, which
# runs it with some of them: source-files format|check-format|lint [path...].
{ lib, pkgs }:
rec {
  formatters = [
    pkgs.biome
    pkgs.clang-tools
    pkgs.just
    pkgs.nixfmt
    pkgs.qt6.qtdeclarative
    pkgs.ruff
    pkgs.rumdl
    pkgs.shfmt
    pkgs.stylua
    pkgs.taplo
    pkgs.yamlfmt
  ];

  linters = [
    pkgs.actionlint
    pkgs.biome
    pkgs.cppcheck
    pkgs.deadnix
    pkgs.glslang
    pkgs.luajitPackages.luacheck
    pkgs.luau
    pkgs.lychee
    pkgs.qt6.qtdeclarative
    pkgs.ruff
    pkgs.rumdl
    pkgs.shellcheck
    pkgs.statix
    pkgs.taplo
    pkgs.yamllint
    pkgs.zsh
  ];

  # The variables that the linters read.
  linterEnv = {
    # What the Quickshell configurations import.
    QML_IMPORT_PATH = lib.makeSearchPath "lib/qt-6/qml" [
      pkgs.qt6.qtdeclarative
      pkgs.quickshell
    ];
    # lychee builds an HTTP client even offline.
    SSL_CERT_FILE = "${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt";
  };

  powershell = [ pkgs.powershell ];

  powershellEnv = {
    FORMA_PSSCRIPTANALYZER = "${psscriptanalyzer}/PSScriptAnalyzer.psd1";
    POWERSHELL_TELEMETRY_OPTOUT = "1";
  };

  # The parts of the package that PowerShell 7 loads, and the cmdlet lists that
  # PSAvoidOverwritingBuiltInCmdlets reads.
  psscriptanalyzer =
    pkgs.runCommand "psscriptanalyzer-1.25.0"
      {
        nupkg = pkgs.fetchurl {
          url = "https://github.com/PowerShell/PSScriptAnalyzer/releases/download/1.25.0/PSScriptAnalyzer.1.25.0.nupkg";
          hash = "sha256-FOY0yCjrmO+59AspGLqQ8TntXszfZjoqdHc22ZaZXWA=";
        };
        nativeBuildInputs = [ pkgs.unzip ];
      }
      ''
        mkdir "$out"
        unzip -q "$nupkg" 'PSScriptAnalyzer.ps*1' 'ScriptAnalyzer.*.ps1xml' 'PSv7/*' 'Settings/*' \
          -d "$out"
        chmod -R u+rwX "$out"
      '';

  program =
    { tools, env }:
    pkgs.writeShellApplication {
      name = "source-files";
      runtimeInputs = [ pkgs.python3 ] ++ tools;
      runtimeEnv = env;
      # A check runs in a copy of the source, without Git.
      text = ''
        root=$(git rev-parse --show-toplevel 2>/dev/null) || root=$PWD
        exec python3 -B "$root/scripts/source_files.py" "$@"
      '';
    };
}
