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
      description = "Declared graphics hardware; amd enables the ROCm and Vulkan paths.";
    };
  };
  config.arch.inventory = {
    cpu-microcode = {
      enable = microcode != null;
      pacman.required = lib.optional (microcode != null) "${microcode}-ucode";
    };
    amd-graphics = {
      enable = config.hardware.graphics == "amd";
      pacman.required = [
        "lib32-vulkan-radeon"
        "vulkan-radeon"
      ];
      pacman.defaults = [ "amdgpu_top" ];
    };
  };
}
