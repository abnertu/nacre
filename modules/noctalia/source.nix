# The patched Noctalia source of both platforms. source.json holds the pin, and
# scripts/update_noctalia.py moves it to each release of Arch:
#
# - version, hash: the upstream tag and its source. Nacre pins them itself, so
#   the version does not wait for nixpkgs.
# - archRelease: the Arch package release that the patched package follows.
# - archPackaging: the digest of Arch's PKGBUILD that module.nix follows,
#   without its version, release, checksum and comments.
# - patchRevision: bump it with each change of the patches or the source. It
#   restarts at 1 with a new version or Arch release.
# - patches: an ordered series; each applies on the one before it. The untitled
#   rule of hyprland-untitled-xwayland-floats.patch is the fallback of the
#   toplevel rule in hyprland-xwayland-floats-need-toplevel.patch.
{ pkgs }:
let
  inherit (pkgs) lib;
  pin = lib.importJSON ./source.json;
in
{
  inherit (pin) version;
  release = "${pin.archRelease}.${toString pin.patchRevision}";
  source = pkgs.applyPatches {
    name = "noctalia-${pin.version}-patched-source";
    src = pkgs.fetchFromGitHub {
      owner = "noctalia-dev";
      repo = "noctalia";
      tag = "v${pin.version}";
      inherit (pin) hash;
    };
    patches = map (name: ./. + "/${name}") pin.patches;
    # Without fuzz, a hunk whose context changed fails instead of moving to a
    # similar place.
    patchFlags = [
      "-p1"
      "-F0"
    ];
    # Upstream adds tests to this list in most releases, so a patch hunk of it
    # would conflict often.
    postPatch = lib.optionalString (lib.elem "hyprland-xwayland-floats-need-toplevel.patch" pin.patches) ''
      substituteInPlace meson.build --replace-fail \
        "    'hyprland_workspace_backend',"$'\n' \
        "    'hyprland_toplevel_mapping',"$'\n'"    'hyprland_workspace_backend',"$'\n'
    '';
  };
}
