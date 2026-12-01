# Declared hardware: CPU microcode and graphics packages.
{ config, lib, ... }:
let
  inherit (lib) mkOption types;
  microcode = config.hardware.cpu.microcode;
in
{
  options.hardware = {
    cpu.microcode = mkOption {
      type = types.nullOr (
        types.enum [
          "amd"
          "intel"
        ]
      );
      default = null;
      description = "CPU vendor for the native microcode package. Null leaves microcode unmanaged.";
    };
    graphics = mkOption {
      type = types.enum [
        "amd"
        "generic"
      ];
      default = "generic";
      description = "Declared graphics hardware. `amd` enables the ROCm and Vulkan paths.";
    };
  };
  # Package inventory of logical names. modules/packages/catalog.nix maps them
  # and tells you how to change them. `required` lists the packages that a Nacre
  # unit, session, alias or configuration file starts or loads.
  config.packageInventory = {
    cpu-microcode-amd = {
      enable = microcode == "amd";
      required = [ "amd-ucode" ];
    };
    cpu-microcode-intel = {
      enable = microcode == "intel";
      required = [ "intel-ucode" ];
    };
    amd-graphics = {
      enable = config.hardware.graphics == "amd";
      required = [
        "lib32-vulkan-radeon"
        "vulkan-radeon"
      ];
      defaults = [ "amdgpu_top" ];
    };
  };
}
