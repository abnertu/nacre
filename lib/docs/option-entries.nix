# The options that Nacre documents: visible machine options outside
# `_module`, and the `workstation.*` options of a home. Children of an
# internal option stay in the doc list with `internal = false`; drop them too.
{
  lib,
  nacreOptions,
  homeOptions,
}:
let
  isPrefix = prefix: loc: lib.take (builtins.length prefix) loc == prefix;
  documented =
    entries:
    let
      internal = map (entry: entry.loc) (builtins.filter (entry: entry.internal) entries);
    in
    builtins.filter (
      entry:
      entry.visible && !entry.internal && !(builtins.any (prefix: isPrefix prefix entry.loc) internal)
    ) entries;
in
{
  inherit isPrefix;
  machine = documented (
    builtins.filter (entry: builtins.head entry.loc != "_module") (
      lib.optionAttrSetToDocList nacreOptions
    )
  );
  home = documented (
    builtins.filter (entry: builtins.head entry.loc == "workstation") (
      lib.optionAttrSetToDocList homeOptions
    )
  );
}
