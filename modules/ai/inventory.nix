# Every known model: the inventory of artifacts.nix and the artifacts that the
# machine declares in programs.ai.llama.artifacts, in one structure.
{ lib, llama }:
let
  inventory = import ./artifacts.nix;
  declared = lib.mapAttrs (
    name: artifact:
    let
      directory = "/var/lib/llama/models/${name}";
    in
    {
      inherit (artifact) preserveThinkingSupported;
      artifact = {
        inherit (artifact) id repository revision;
        path = "${directory}/${artifact.file}";
        files = lib.mapAttrsToList (file: sha256: {
          inherit file sha256;
          path = "${directory}/${file}";
        }) artifact.files;
      };
      runtime =
        inventory.runtime
        // lib.optionalAttrs (artifact.chatTemplateFile != null) { inherit (artifact) chatTemplateFile; };
    }
  ) llama.artifacts;
in
{
  # Names that both sources define; validation rejects them.
  duplicates = builtins.attrNames (builtins.intersectAttrs inventory.models declared);
  models = declared // inventory.models;
}
