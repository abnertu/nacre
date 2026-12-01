# The option reference: one section per top-level namespace of the machine
# options, then the home options under their path in a machine configuration.
{
  lib,
  nacreOptions,
  homeOptions,
}:
let
  entries = import ./option-entries.nix { inherit lib nacreOptions homeOptions; };
  # A labeled value: an inline code span, or a code block for several lines.
  field =
    label: rendered:
    let
      text = rendered.text or (builtins.toJSON rendered);
      indent = line: if line == "" then "" else "  ${line}";
    in
    if lib.hasInfix "\n" text then
      "- ${label}:\n\n  ```nix\n${
        lib.concatMapStrings (line: "${indent line}\n") (lib.splitString "\n" text)
      }  ```\n"
    else
      "- ${label}: `${text}`\n";
  description =
    entry:
    if entry.description == null then
      ""
    else
      lib.replaceStrings [ "{option}" ] [ "" ] (lib.trim (entry.description.text or entry.description));
  render =
    name: entry:
    ''
      ### `${name}`

      ${description entry}

      - Type: `${entry.type}`
    ''
    + (if entry ? default then field "Default" entry.default else "- Default: none\n")
    + lib.optionalString (entry ? example) (field "Example" entry.example)
    + "\n";
  sections = lib.groupBy (entry: builtins.head entry.loc) entries.machine;
in
lib.removeSuffix "\n" (
  ''
    # Option reference

    Generated from the option declarations by `just docs`. Do not edit it.
    Set these options in the machine's `configuration.nix`.

  ''
  + lib.concatMapStrings (
    namespace:
    "## `${namespace}`\n\n"
    + lib.concatMapStrings (entry: render entry.name entry) sections.${namespace}
  ) (builtins.attrNames sections)
  + ''
    ## Home options

    Set these options in `users.users.<name>.home` of a login account.

  ''
  + lib.concatMapStrings (entry: render "users.users.<name>.home.${entry.name}" entry) entries.home
)
