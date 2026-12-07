# Nacre's baseline priority, 1100: a machine's plain definition or lib.mkDefault
# (1000) replaces each baseline definition. Import order does not set precedence.
lib:
let
  value = lib.mkOverride 1100;
  # Each leaf of an attribute set. Lists keep normal priority, so a machine's list
  # adds to them. Derivations, flake inputs, paths and module-system values (mkIf,
  # mkMerge, overrides) stay whole: apply this inside a mkIf body.
  tree =
    attrs:
    if builtins.isList attrs then
      attrs
    # Derivations and flake inputs carry outPath: they are leaves too.
    else if builtins.isAttrs attrs && !(attrs ? outPath) && !(attrs ? _type) then
      lib.mapAttrs (_: tree) attrs
    else
      value attrs;
in
{
  inherit value tree;
}
