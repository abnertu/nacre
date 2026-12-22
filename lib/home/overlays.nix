# The overlays of the homes' package set. The assertions also read them, to
# find the packages that Home Manager installs.
{ inputs, config }:
[ (import ../../modules/herdr/overlay.nix { inherit inputs; }) ]
++ inputs.nixpkgs.lib.optional config.programs.winboat.enable (
  import ../../modules/winboat/overlay.nix {
    inherit inputs;
    guestManifest = config.programs.winboat.guest.manifest;
  }
)
