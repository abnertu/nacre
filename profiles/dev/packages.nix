# The Nix packages of the dev profile; homes that select it receive them.
# Entries are plain logical names with source nix. modules/packages/catalog.nix
# maps them and tells you how to change them.
{
  defaults = [
    "gh"
    "git-credential-manager"
    "nodejs"
    "nix-output-monitor"
    "pnpm"
  ];
}
