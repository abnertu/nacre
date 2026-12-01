# The Nix packages of the base profile; homes that select it receive them.
# Entries are plain logical names with source nix. modules/packages/catalog.nix
# maps them and tells you how to change them.
{
  # The shell aliases call lsd. The profile projects the btop and fastfetch
  # configuration.
  required = [
    "btop"
    "fastfetch"
    "lsd"
  ];
  defaults = [
    "bat"
    "bc"
    "chafa"
    "fd"
    "gum"
    "jq"
    "just"
    "p7zip"
    "ripgrep"
    "rsync"
    "tldr"
    "unzip"
    "wget"
  ];
}
