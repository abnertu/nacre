# Every option that Nacre declares carries its own description: no option is
# undocumented, and no two different options share one text (a copied or
# placeholder description). It reads the option doc lists only; a recursive
# walk through `type.getSubOptions` does not terminate on the Home Manager tree.
{
  lib,
  pkgs,
  nacreOptions,
  homeOptions,
}:
let
  # Option sets that one declaration reuses under several paths. A field of
  # such a set may repeat its text across the prefixes of one group.
  reusedSets = [
    # The typed unit kinds share the unit fields of systemd.units and each other.
    [
      [
        "systemd"
        "units"
        "<name>"
      ]
      [
        "systemd"
        "services"
        "<name>"
      ]
      [
        "systemd"
        "timers"
        "<name>"
      ]
      [
        "systemd"
        "sockets"
        "<name>"
      ]
      [
        "systemd"
        "paths"
        "<name>"
      ]
    ]
    [
      [
        "programs"
        "ai"
        "llama"
        "model"
      ]
      [
        "programs"
        "ai"
        "llama"
        "models"
        "<name>"
      ]
      [
        "programs"
        "ai"
        "llama"
        "profiles"
        "<name>"
      ]
    ]
  ];

  documented = import ../lib/docs/option-entries.nix { inherit lib nacreOptions homeOptions; };
  inherit (documented) isPrefix;
  entries = documented.machine ++ documented.home;

  text = entry: if entry.description == null then "" else lib.trim entry.description;

  undocumented = map (entry: entry.name) (builtins.filter (entry: text entry == "") entries);

  # The field path of `loc` below the reused set that contains it, if any.
  reusedField =
    loc:
    let
      matches = lib.concatMap (
        group:
        map (prefix: lib.drop (builtins.length prefix) loc) (
          builtins.filter (prefix: isPrefix prefix loc) group
        )
      ) reusedSets;
    in
    if matches == [ ] then null else builtins.head matches;

  sameOption =
    left: right:
    left.loc == right.loc
    || reusedField left.loc == reusedField right.loc && reusedField left.loc != null;

  byText = lib.groupBy text (builtins.filter (entry: text entry != "") entries);
  shared = lib.concatMap (
    group:
    let
      first = builtins.head group;
    in
    lib.optional (builtins.any (entry: !sameOption first entry) group) (
      "\"${text first}\": " + lib.concatMapStringsSep ", " (entry: entry.name) group
    )
  ) (builtins.attrValues byText);

  report = lib.concatStringsSep "\n" (
    lib.optionals (undocumented != [ ]) ([ "Options without a description:" ] ++ undocumented)
    ++ lib.optionals (shared != [ ]) ([ "One description on different options:" ] ++ shared)
  );
in
pkgs.runCommand "option-descriptions"
  {
    passAsFile = [ "report" ];
    inherit report;
  }
  ''
    if [ -s "$reportPath" ]; then
      cat "$reportPath" >&2
      exit 1
    fi
    touch "$out"
  ''
