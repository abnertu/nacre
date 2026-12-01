# Build fixtures through the same entry points as the real deployment.
{ inputs, lib }:
rec {
  modules = extra: [ ./fixtures/configuration.nix ] ++ extra;
  evaluate =
    extra:
    import ../lib/eval-configuration.nix {
      inherit lib inputs;
      modules = modules extra;
    };
  # The machine flake outputs of the fixture with extra modules.
  flake = extra: (import ../lib/mk-flake.nix { inherit inputs; }) { modules = modules extra; };
  home = extra: username: (flake extra).homeConfigurations."${username}@fixture";
  # A second login account with only the named profiles and home modules.
  login =
    {
      homeDirectory,
      profiles ? [ ],
      modules ? [ ],
      development ? { },
      sources ? { },
    }:
    {
      description = "Fixture login";
      inherit homeDirectory development sources;
      stateVersion = "26.05";
      profiles = lib.genAttrs (builtins.attrNames (import ../profiles)) (name: {
        enable = builtins.elem name profiles;
      });
      modules =
        lib.genAttrs
          (builtins.attrNames (lib.concatMapAttrs (_: entry: entry.switches or { }) (import ../modules)))
          (name: {
            enable = builtins.elem name modules;
          });
    };
}
