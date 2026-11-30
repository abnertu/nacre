# Profiles that a login account selects by name. A native-only profile has no
# Home Manager module.
{
  base = {
    module = ./base/home.nix;
    description = "the base shell, Git and command-line tools";
  };
  dev = {
    module = ./dev/home.nix;
    description = "the development tools: Neovim, GitHub CLI, Node.js and pass";
  };
  workstation = {
    module = ./workstation/home.nix;
    description = "the desktop application settings; it applies only when the desktop is enabled";
  };
  workstation-tools = {
    module = null;
    default = false;
    description = "extra workstation apps for image editing, recording, calculation, and media playback";
  };
}
