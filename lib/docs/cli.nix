# The CLI reference: the output of `nacre --help`.
{ pkgs, nacre }:
pkgs.runCommand "cli.md" { } ''
  {
    printf '# CLI reference\n\n'
    printf 'Generated from `nacre --help` by `just docs`. Do not edit it.\n\n'
    printf '```text\n'
    NO_COLOR=1 HOME="$TMPDIR" ${nacre}/bin/nacre --help
    printf '```\n'
  } > "$out"
''
