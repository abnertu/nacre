# Profiles that a login account selects by name. A native-only profile has no
# Home Manager module. `packages` names the inventory of the packages that the
# profile's configuration uses; the machine installs them.
{
  base = {
    module = ./base/home.nix;
    packages = ./base/packages.nix;
    description = "the base shell, Git and command-line tools";
  };
  dev = {
    module = ./dev/home.nix;
    packages = ./dev/packages.nix;
    description = "the development tools: Neovim, Herdr, GitHub CLI, Node.js and pass";
  };
  workstation = {
    module = ./workstation/home.nix;
    packages = ./workstation/packages.nix;
    description = "the desktop application settings. They apply only when the desktop is enabled";
  };
  workstation-tools = {
    module = null;
    default = false;
    description = "extra workstation apps for image editing, recording, calculation, and media playback";
  };
}
