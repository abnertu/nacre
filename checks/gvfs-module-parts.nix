# nixpkgs' gvfs module against the desktop module's own gvfs wiring on NixOS.
# Each definition that services/desktops/gvfs.nix makes must also come from
# the desktop fixture's system, so a nixpkgs change cannot leave it behind.
{
  lib,
  pkgs,
  inputs,
}:
let
  mkFlake = import ../lib/mk-flake.nix { inherit inputs; };
  desktop = mkFlake { modules = [ ./fixtures/nixos-desktop/configuration.nix ]; };
  system =
    modules:
    inputs.nixpkgs.lib.nixosSystem {
      system = pkgs.stdenv.hostPlatform.system;
      modules = [ ./fixtures/nixos/hardware.nix ] ++ modules;
    };
  stock = system [ { services.gvfs.enable = true; } ];
  nacre = system [ desktop.nixosModules.default ];

  # A definition's value without its mkIf, mkOverride and mkOrder wrappers.
  unwrap =
    value:
    if builtins.isAttrs value && value ? _type then
      if value._type == "if" then
        (if value.condition then unwrap value.content else null)
      else if value._type == "override" || value._type == "order" then
        unwrap value.content
      else
        value
    else
      value;
  norm = value: if lib.isDerivation value then value.outPath else value;
  # Whether `value` appears among the definition values `others`: a list
  # element by element, an attribute set key by key, other values whole.
  contained =
    value: others:
    if builtins.isList value then
      lib.all (
        element:
        lib.any (other: builtins.isList other && builtins.elem (norm element) (map norm other)) others
      ) value
    else if builtins.isAttrs value && !lib.isDerivation value then
      lib.all (
        name:
        contained value.${name} (map (other: other.${name}) (lib.filter (other: other ? ${name}) others))
      ) (builtins.attrNames value)
    else
      lib.any (other: norm other == norm value) others;

  gvfsFile = inputs.nixpkgs + "/nixos/modules/services/desktops/gvfs.nix";
  fromGvfs = definition: definition.file == toString gvfsFile;
  values =
    definitions:
    lib.filter (value: value != null) (map (definition: unwrap definition.value) definitions);
  # The option paths that the gvfs module's config tree reaches.
  paths =
    prefix: tree:
    let
      option = lib.attrByPath prefix null stock.options;
      node = unwrap tree;
    in
    if prefix != [ ] && lib.isOption option then
      [ prefix ]
    else
      lib.concatMap (name: paths (prefix ++ [ name ]) node.${name}) (builtins.attrNames node);
  gvfsConfig =
    (import gvfsFile {
      inherit lib pkgs;
      inherit (stock) config;
    }).config;
  # Each option that the gvfs module defines, with its definitions there.
  options = map (
    loc:
    let
      option = lib.getAttrFromPath loc stock.options;
    in
    {
      name = lib.showOption loc;
      definitions = values (lib.filter fromGvfs option.definitionsWithLocations);
      nacre = values (lib.getAttrFromPath loc nacre.options).definitionsWithLocations;
    }
  ) (paths [ ] gvfsConfig);
  missing = map (option: option.name) (
    lib.filter (
      option: !lib.all (definition: contained definition option.nacre) option.definitions
    ) options
  );
in
pkgs.runCommand "gvfs-module-parts" { } (
  if options == [ ] || lib.any (option: option.definitions == [ ]) options then
    ''
      echo "the check found no definitions of nixpkgs' services/desktops/gvfs.nix to compare" >&2
      exit 1
    ''
  else if missing != [ ] then
    ''
      echo "the desktop module's gvfs wiring lacks definitions of nixpkgs' gvfs module:" >&2
      printf '  %s\n' ${lib.escapeShellArgs missing} >&2
      exit 1
    ''
  else
    ''
      printf '%s\n' ${lib.escapeShellArgs (map (option: option.name) options)} > "$out"
    ''
)
