{
  inputs,
  # programs.winboat.guest.manifest; the default is an empty declaration.
  guestManifest ? {
    schemaVersion = 1;
    apps = [ ];
    registry = [ ];
  },
}:
final: _prev:
let
  pkgs = inputs.nixpkgs-unstable.legacyPackages.${final.stdenv.hostPlatform.system};
  inherit (pkgs) lib;
  # The Electron that nixpkgs builds WinBoat with, so that the pinned recipe
  # never holds one without support.
  electron = lib.head (
    lib.filter (lib.hasPrefix "electron") (
      lib.attrNames (
        lib.functionArgs (import "${inputs.nixpkgs-unstable}/pkgs/by-name/wi/winboat/package.nix")
      )
    )
  );
  recipe = pkgs.callPackage ./recipe/package.nix {
    inherit freerdp;
    electron = pkgs.${electron};
  };
  upstreamVersion = recipe.version;
  # WinBoat pushes its guest server to an existing guest when this version
  # changes, so the suffix follows the patch of that server.
  serverPatch = builtins.substring 0 8 (builtins.hashFile "sha256" ./guest-server-clock.patch);
  version = "${upstreamVersion}-nacre.p${serverPatch}";
  freerdp = pkgs.freerdp.overrideAttrs (old: {
    # WinBoat has no USB passthrough with Podman, so cameras reach Windows
    # through the [MS-RDPECAM] channel. Its V4L backend needs libv4l.
    buildInputs = old.buildInputs ++ [ pkgs.libv4l ];
    cmakeFlags = old.cmakeFlags ++ [ "-DCHANNEL_RDPECAM_CLIENT:BOOL=ON" ];
    patches = (old.patches or [ ]) ++ [
      ./freerdp-unfocused-remoteapp-move.patch
      ./freerdp-remoteapp-x11-ime.patch
      ./freerdp-remoteapp-style-before-map.patch
    ];
    postPatch = (old.postPatch or "") + ''
      cp ${./tests/remoteapp-move.c} client/X11/TestNacreRemoteAppMove.c
      cp ${./tests/remoteapp-ime.c} client/X11/TestNacreRemoteAppIme.c
      cp ${./tests/remoteapp-style.c} client/X11/TestNacreRemoteAppStyle.c
      cat >> client/X11/CMakeLists.txt <<'EOF'
      add_executable(TestNacreRemoteAppMove EXCLUDE_FROM_ALL TestNacreRemoteAppMove.c)
      target_link_libraries(TestNacreRemoteAppMove PRIVATE xfreerdp-client)
      add_executable(TestNacreRemoteAppStyle EXCLUDE_FROM_ALL TestNacreRemoteAppStyle.c)
      target_link_libraries(TestNacreRemoteAppStyle PRIVATE xfreerdp-client)
      add_executable(TestNacreRemoteAppIme EXCLUDE_FROM_ALL TestNacreRemoteAppIme.c)
      target_link_libraries(TestNacreRemoteAppIme PRIVATE xfreerdp-client)
      # Xlib frees a context when its input method exits, so a stale context
      # shows as a double free in this process's allocator.
      target_compile_options(TestNacreRemoteAppIme PRIVATE -fsanitize=address)
      target_link_options(TestNacreRemoteAppIme PRIVATE -fsanitize=address)
      EOF
    '';
    doCheck = true;
    nativeCheckInputs = (old.nativeCheckInputs or [ ]) ++ [
      (pkgs.qt6Packages.fcitx5-with-addons.override { addons = [ pkgs.fcitx5-chewing ]; })
      pkgs.dbus
      pkgs.xdotool
      pkgs.xvfb-run
    ];
    checkPhase = ''
      runHook preCheck
      cmake --build . --target TestNacreRemoteAppMove TestNacreRemoteAppStyle TestNacreRemoteAppIme
      # A hung X or input method test fails here with its output, instead of
      # holding the build until the CI job times out without a log.
      limit() { timeout --kill-after=10 300 "$@"; }
      limit xvfb-run -a -s '-screen 0 1280x800x24 -nolisten tcp' ./client/X11/TestNacreRemoteAppMove
      limit xvfb-run -a -s '-screen 0 1280x800x24 -nolisten tcp' ./client/X11/TestNacreRemoteAppStyle
      for scenario in compose absent restart unwatched; do
        limit bash ${./tests/remoteapp-ime.sh} ./client/X11/TestNacreRemoteAppIme "$scenario"
      done
      runHook postCheck
    '';
  });
  podmanCompose = pkgs.podman-compose.overrideAttrs (old: {
    patches = (old.patches or [ ]) ++ [
      ./podman-credentials.patch
      ./podman-usb.patch
    ];
  });
  # This version matches the Windows image in WinBoat's Podman template.
  dockurSource = pkgs.fetchFromGitHub {
    owner = "dockur";
    repo = "windows";
    tag = "v6.05";
    hash = "sha256-IyqDVXPQZzJpG865YLtqNbTFaDzNY+IXq/pIoo2R34c=";
  };
  cldrWindowsZones = pkgs.fetchurl {
    url = "https://raw.githubusercontent.com/unicode-org/cldr/release-48/common/supplemental/windowsZones.xml";
    hash = "sha256-nPPbajH7OC/uIbcL5v66HoJ2aw/NBuYmH7eTanPlN/8=";
  };
  windowsTimeZones =
    pkgs.runCommand "winboat-windows-time-zones.json" { nativeBuildInputs = [ pkgs.python3 ]; }
      ''
        python3 ${./windows-time-zones.py} ${cldrWindowsZones} ${pkgs.tzdata}/share/zoneinfo/tzdata.zi "$out"
      '';
  dockurAnswer =
    pkgs.runCommand "winboat-dockur-answer.sh"
      {
        nativeBuildInputs = [
          pkgs.iconv
          pkgs.libxml2
          pkgs.patch
          pkgs.python3
          pkgs.xmlstarlet
        ];
      }
      ''
        cp ${dockurSource}/src/answer.sh answer.sh
        chmod u+w answer.sh
        patch -p1 < ${./dockur-credentials.patch}
        patch -p1 < ${./dockur-time-zone.patch}
        cp answer.sh answer-reference.sh
        patch -p1 < ${./dockur-utc-clock.patch}
        bash -n answer.sh
        python3 ${./tests/guest-time-zone.py} answer.sh ${windowsTimeZones}
        python3 ${./tests/guest-utc-clock.py} answer.sh answer-reference.sh ${dockurSource}/assets
        install -m 0555 answer.sh "$out"
      '';
  guestProvision = import ./guest-provision.nix {
    inherit pkgs;
    manifest = guestManifest;
  };
in
{
  winboat = recipe.overrideAttrs (old: {
    # WinBoat pushes the guest server payload when its version differs from the
    # app's package.json version, so the suffix reaches the existing guest once.
    inherit version;
    # The recipe derives the source tag from `version`.
    inherit (recipe) src;
    # `patches` does not reach this separate Go build.
    guest-server = old.guest-server.overrideAttrs (server: {
      patches = (server.patches or [ ]) ++ [ ./guest-server-clock.patch ];
    });
    patches = (old.patches or [ ]) ++ [
      ./guest-credentials.patch
      ./enable-remoteapp-xim.patch
      ./guest-start.patch
      ./guest-time-zone.patch
    ];
    postPatch = (old.postPatch or "") + ''
      # Without fuzz, a changed install.bat fails the hook patch instead of moving it.
      patch -p1 -F0 < ${./guest-provision.patch}
      substituteInPlace package.json \
        --replace-fail '"version": "${upstreamVersion}"' '"version": "${version}"'
      substituteInPlace src/renderer/utils/getFreeRDP.ts \
        --replace-fail 'new FreeRDPInstallation("xfreerdp3")' 'new FreeRDPInstallation("${freerdp}/bin/xfreerdp")'
      substituteInPlace src/renderer/lib/winboat.ts \
        --replace-fail '"/microphone:sys:pulse",' '"/microphone:sys:pulse", "/dvc:rdpecam",'
      substituteInPlace src/renderer/lib/containers/podman.ts \
        --replace-fail '"podman-compose"' '"${lib.getExe podmanCompose}"'
      substituteInPlace src/renderer/data/podman.ts \
        --replace-fail '@nacreDockurAnswer@' '${dockurAnswer}' \
        --replace-fail '@nacreWindowsTimeZones@' '${windowsTimeZones}'
    '';
    # WinBoat copies guest_server to the guest's C:\OEM at each installation.
    # installPhase has made the update archive, so no existing guest gets
    # the payload.
    postInstall = (old.postInstall or "") + ''
      cp -r ${guestProvision} $out/share/winboat/resources/guest_server/nix-config
    '';
    doInstallCheck = true;
    nativeInstallCheckInputs = (old.nativeInstallCheckInputs or [ ]) ++ [ pkgs.unzip ];
    installCheckPhase = ''
      runHook preInstallCheck
      server=$out/share/winboat/resources/guest_server
      cmp ${guestProvision}/provision.ps1 "$server/nix-config/provision.ps1"
      cmp ${guestProvision}/manifest.json "$server/nix-config/manifest.json"
      # A missing or unreadable archive fails here, not in a pipeline.
      entries=$(unzip -Z1 "$server/winboat_guest_server.zip")
      if grep '^nix-config' <<<"$entries"; then
        echo "winboat_guest_server.zip holds the guest provisioning payload" >&2
        exit 1
      fi
      runHook postInstallCheck
    '';
  });
}
