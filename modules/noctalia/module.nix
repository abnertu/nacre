# The desktop session starts the native Noctalia shell, patched so that a
# taskbar click focuses a window that Hyprland names by its stableId, window
# titles follow Hyprland's title events, and the taskbar and workspaces skip
# hidden clients and floating XWayland clients without a foreign toplevel.
# Without Hyprland's toplevel mapping, they skip untitled floating XWayland
# clients instead.
{
  config,
  lib,
  inputs,
  ...
}:
let
  cfg = config.desktop.noctalia;
  archPatch = config.deployment.platform == "arch" && config.desktop.enable && cfg.patch;
  pkgs = inputs.nixpkgs.legacyPackages.${config.nixpkgs.hostPlatform};
  unstable = inputs.nixpkgs-unstable.legacyPackages.${config.nixpkgs.hostPlatform};
  # The Noctalia version that the patches target.
  version = "5.7.0";
  # The Arch package release that the patched package follows. Bump
  # patchRevision with each change of the patches or the source. It restarts
  # at 1 with a new version.
  archRelease = "1";
  patchRevision = 2;
  # The one patched source of both platforms. Nacre pins the Noctalia source,
  # so the target version does not wait for nixpkgs. plugin-file-cache-test.patch
  # is upstream's fix of a test that reads the host HOME; drop it with the
  # first release that contains it. The hyprland-* patches are an ordered
  # series; each applies on the one before it. The untitled rule of
  # hyprland-untitled-xwayland-floats.patch is the fallback of the toplevel
  # rule in hyprland-xwayland-floats-need-toplevel.patch.
  source = unstable.applyPatches {
    name = "noctalia-${version}-patched-source";
    src = unstable.fetchFromGitHub {
      owner = "noctalia-dev";
      repo = "noctalia";
      tag = "v${version}";
      hash = "sha256-cYii5OGvs1KscSM72T1zr0BuTxSM6OyaRiGtIzCTwxs=";
    };
    patches = [
      ./plugin-file-cache-test.patch
      ./hyprland-stable-id-focus.patch
      ./hyprland-hidden-clients.patch
      ./hyprland-window-title-event.patch
      ./hyprland-untitled-xwayland-floats.patch
      ./hyprland-xwayland-floats-need-toplevel.patch
    ];
  };
  release = "${archRelease}.${toString patchRevision}";
  # The PKGBUILD follows Arch's extra/noctalia, with the patched store source
  # in place of the signed Git tag, so the build needs no network or keyring.
  pkgbuild = pkgs.runCommand "noctalia-${version}-${release}-pkgbuild" { } ''
    mkdir "$out"
    cat > "$out/PKGBUILD" <<'EOF'
    pkgname=noctalia
    pkgver=${version}
    pkgrel=${release}
    pkgdesc='A sleek, customizable desktop shell crafted for Wayland (Nacre Hyprland taskbar patches)'
    arch=('x86_64')
    url='https://github.com/noctalia-dev/noctalia'
    license=('MIT')
    depends=(bash cairo curl fontconfig freetype2 git glib2 glibc harfbuzz
      hicolor-icon-theme jemalloc libgcc libglvnd libical libjxl libpipewire
      libqalculate librsvg libsecret libsndfile libsodium libstdc++ libwebp
      libwireplumber libxkbcommon libxml2 md4c pam polkit pango sdbus-cpp
      tomlplusplus wayland)
    makedepends=(meson nlohmann-json stb wayland-protocols)
    checkdepends=(pipewire ttf-dejavu)
    source=()

    prepare() {
      cp -r --no-preserve=mode ${source} "$srcdir/$pkgname"
    }

    build() {
      arch-meson "$pkgname" build -Dtests=enabled
      meson compile -C build
      for shell in bash fish zsh; do
        "./build/$pkgname" completions "$shell" > "$shell-completion"
      done
    }

    check() {
      export NOCTALIA_APP_ASSETS_DIR="$srcdir/$pkgname/assets"
      export NOCTALIA_LIBRARY_ASSETS_DIR="$srcdir/$pkgname/lib/assets"
      meson test -C build --print-errorlogs
    }

    package() {
      meson install -C build --destdir "$pkgdir"
      install -Dm 644 bash-completion "$pkgdir/usr/share/bash-completion/completions/$pkgname"
      install -Dm 644 fish-completion "$pkgdir/usr/share/fish/vendor_completions.d/$pkgname.fish"
      install -Dm 644 zsh-completion "$pkgdir/usr/share/zsh/site-functions/_$pkgname"
      install -Dm 644 "$pkgname/LICENSE" "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
      printf '%s\n' '${builtins.baseNameOf source}' > nacre-source
      install -Dm 644 nacre-source "$pkgdir/usr/share/noctalia/nacre-source"
    }
    EOF
    # Arch's flags stay; only the package options and checks change.
    cat > "$out/makepkg.conf" <<'EOF'
    source /etc/makepkg.conf
    for conf in /etc/makepkg.conf.d/*.conf; do
      [[ -f $conf ]] && source "$conf"
    done
    OPTIONS=(strip docs !libtool !staticlibs emptydirs zipman purge !debug !lto)
    BUILDENV=(!distcc color !ccache check !sign)
    PKGEXT='.pkg.tar.zst'
    EOF
  '';
in
{
  options.desktop.noctalia = {
    patch = lib.mkEnableOption "the Nacre patches of the Noctalia taskbar and workspaces" // {
      default = true;
    };
  };

  config = {
    # Package inventory of logical names. modules/packages/catalog.nix maps them
    # and tells you how to change them. `required` lists the packages that a Nacre
    # unit, session, alias or configuration file starts or loads.
    packageInventory.noctalia = {
      enable = config.desktop.enable;
      required = [ "noctalia" ];
    };
    # On Arch, `nacre upgrade system` builds the patched package. makepkg checks
    # the build tools first.
    packageInventory.noctalia-build = {
      enable = archPatch;
      required = [
        "base-devel"
        "meson"
        "nlohmann-json"
        "pipewire"
        "stb"
        "ttf-dejavu"
        "wayland-protocols"
      ];
    };
    arch.patched = lib.optional archPatch {
      name = "noctalia";
      version = "${version}-${release}";
      marker = builtins.baseNameOf source;
      pkgbuild = "${pkgbuild}";
    };
    # The NixOS package.
    nixos.modules = lib.optional config.desktop.enable {
      nixpkgs.overlays = [
        (_: _: {
          # The recipe's own patches belong to its version; the pinned source
          # holds what the target version needs.
          noctalia =
            if cfg.patch then
              unstable.noctalia.overrideAttrs {
                inherit version;
                src = source;
                patches = [ ];
              }
            else
              unstable.noctalia;
        })
      ];
    };
    assertions = [
      {
        assertion =
          !(config.desktop.enable && cfg.patch) || lib.versionAtLeast version unstable.noctalia.version;
        message = "desktop.noctalia.patch targets Noctalia ${version}, but nixpkgs-unstable has the newer ${unstable.noctalia.version}; rebase the patches in modules/noctalia/ onto it or set desktop.noctalia.patch = false";
      }
    ];
  };
}
