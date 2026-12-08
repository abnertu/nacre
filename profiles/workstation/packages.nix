# The packages of the workstation profile; the machine installs them while
# an account selects the profile and the desktop is enabled. Entries are
# logical names. modules/packages/catalog.nix maps them and tells you how to
# change them.
{
  # The profile projects the cava configuration.
  required = [ "cava" ];
}
