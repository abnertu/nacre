# The Nix packages of the workstation profile; desktop homes that select it
# receive them.
# Entries are plain logical names with source nix. modules/packages/catalog.nix
# maps them and tells you how to change them.
{
  # The profile projects the cava configuration.
  required = [ "cava" ];
}
