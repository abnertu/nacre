{ inputs }:
final: _prev:
let
  pkgs = inputs.nixpkgs-unstable.legacyPackages.${final.stdenv.hostPlatform.system};
  podmanCompose = pkgs.podman-compose.overrideAttrs (old: {
    patches = (old.patches or [ ]) ++ [ ./podman-credentials.patch ];
  });
  # This version matches the Windows image in WinBoat's Podman template.
  dockurAnswerSource = pkgs.fetchurl {
    url = "https://raw.githubusercontent.com/dockur/windows/v6.05/src/answer.sh";
    hash = "sha256-wJ+uxQqlYFdyUUuqgUOZ5htqqJDptM94C8+3ezDGRS4=";
  };
  dockurAnswer = pkgs.runCommand "winboat-dockur-answer.sh" { nativeBuildInputs = [ pkgs.patch ]; } ''
    cp ${dockurAnswerSource} answer.sh
    patch -p1 < ${./dockur-credentials.patch}
    bash -n answer.sh
    install -m 0555 answer.sh "$out"
  '';
in
{
  winboat = pkgs.winboat.overrideAttrs (old: {
    patches = (old.patches or [ ]) ++ [ ./guest-credentials.patch ];
    postPatch = (old.postPatch or "") + ''
      substituteInPlace src/renderer/lib/containers/podman.ts \
        --replace-fail '"podman-compose"' '"${pkgs.lib.getExe podmanCompose}"'
      substituteInPlace src/renderer/data/podman.ts \
        --replace-fail '@nacreDockurAnswer@' '${dockurAnswer}'
    '';
  });
}
