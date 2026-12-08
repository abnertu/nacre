# The packages of the dev profile; the machine installs them while an
# account selects the profile. Entries are logical names.
# modules/packages/catalog.nix maps them and tells you how to change them.
{
  defaults = [
    "gh"
    "git-credential-manager"
    "nodejs"
    "nix-output-monitor"
    "pnpm"
  ];
}
