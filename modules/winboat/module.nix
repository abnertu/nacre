{ config, lib, ... }:
let
  inherit (lib) types;
  cfg = config.programs.winboat;
  registryValue = types.submodule {
    options = {
      type = lib.mkOption {
        type = types.enum [
          "dword"
          "qword"
          "string"
          "expandString"
          "multiString"
        ];
        description = "Registry type of the value.";
      };
      value = lib.mkOption {
        type = types.oneOf [
          types.int
          types.str
          (types.listOf types.str)
        ];
        description = "Data of the value: an integer for `dword` and `qword`, a string for `string` and `expandString`, a list of strings for `multiString`.";
      };
    };
  };
  app = types.submodule {
    options = {
      url = lib.mkOption {
        type = types.strMatching "https://[^[:space:]]+";
        description = "HTTPS URL of the installer file.";
      };
      verify = lib.mkOption {
        type = types.attrTag {
          sha256 = lib.mkOption {
            type = types.strMatching "[0-9A-Fa-f]{64}";
            description = "SHA-256 of the installer file, in hexadecimal.";
          };
          signer = lib.mkOption {
            type = types.nonEmptyStr;
            description = "Simple name of the certificate that must sign the installer file with a valid Authenticode signature.";
          };
        };
        description = "Check of the downloaded file before it runs: exactly one of `sha256` and `signer`.";
      };
      arguments = lib.mkOption {
        type = types.listOf types.str;
        default = [ ];
        example = [ "/S" ];
        description = "Arguments of the installer, each passed as one argument. Include the no-restart switch of the installer.";
      };
      installed = lib.mkOption {
        type = types.nonEmptyStr;
        example = "%LOCALAPPDATA%\\Example\\Data\\settings.ini";
        description = "Windows path that proves a complete installation. The launcher of an app can exist after an incomplete installation. It can hold `%VAR%` environment variable names.";
      };
    };
  };
in
{
  options.programs.winboat = {
    enable = lib.mkEnableOption "WinBoat Windows applications through Podman";
    guest = {
      apps = lib.mkOption {
        type = types.attrsOf app;
        default = { };
        example = lib.literalExpression ''
          {
            example-app = {
              url = "https://example.org/ExampleSetup.exe";
              verify.signer = "Example Corporation";
              arguments = [ "/S" ];
              installed = "%LOCALAPPDATA%\\Example\\Data\\settings.ini";
            };
          }
        '';
        description = "Apps that a new Windows installation in WinBoat installs at its first desktop, in name order. An existing guest does not change. Requires `programs.winboat.enable`.";
      };
      registry = lib.mkOption {
        type = types.attrsOf (types.attrsOf registryValue);
        default = { };
        example = lib.literalExpression ''
          {
            "HKCU\\Software\\Example".StartMinimized = {
              type = "dword";
              value = 1;
            };
          }
        '';
        description = "Registry values that a new Windows installation in WinBoat sets after the apps, by key and value name. Each key starts with `HKCU\\` or `HKLM\\`. The empty value name is the default value of the key.";
      };
      manifest = lib.mkOption {
        type = types.attrs;
        readOnly = true;
        internal = true;
        description = "The guest provisioning manifest that the WinBoat package carries.";
      };
    };
  };

  # Home Manager installs WinBoat (modules/packages/catalog.nix): the Nix
  # overlay patches it and its FreeRDP client.
  config = {
    packageInventory.winboat = {
      inherit (cfg) enable;
      required = [ "winboat" ];
    };
    # Lists keep Windows PowerShell 5.1 away from empty and case-equal
    # property names.
    programs.winboat.guest.manifest = {
      schemaVersion = 1;
      apps = lib.mapAttrsToList (name: app: {
        inherit name;
        inherit (app)
          url
          verify
          arguments
          installed
          ;
      }) cfg.guest.apps;
      registry = lib.concatLists (
        lib.mapAttrsToList (
          key: values:
          lib.mapAttrsToList (name: entry: {
            inherit key name;
            inherit (entry) type value;
          }) values
        ) cfg.guest.registry
      );
    };
  };
}
