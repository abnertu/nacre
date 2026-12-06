# Nacre configuration for @hostname@, written by `nacre install`.
# Plain definitions here override the role baseline and module defaults;
# docs/reference/options.md lists the options.
{ ... }:
{
  role = "@role@";
  # The Arch Linux Archive date of the repository packages; `nacre upgrade system` moves it.
  arch.snapshot = "@snapshot@";
  # Mirrors that serve package files first; the archive of that date serves the databases.
  arch.mirrors = [ "@mirrors@" ];
  # @runner@
  networking.hostname.name = "@hostname@";
  time.timeZone = "@timezone@";
  i18n = {
    generated = [ "@locale@" ];
    lang = "@locale@";
  };

  deployment.username = "@username@";
  users.users."@username@" = {
    description = "@description@";
    homeDirectory = "/home/@username@";
    stateVersion = "26.05";
    admin = true;
  };

  hardware = {
    graphics = "@graphics@";
    # @microcode@
    initramfs.images = [ "@images@" ];
  };

  # Packages by logical name. https://github.com/abnertu/nacre/blob/main/docs/packages.md
  # describes them.
  # Run `nacre packages` to see each package, its manager and its state.
  # packages = {
  #   remmina = { }; # add a distribution package
  #   onlyoffice.arch.aur = "onlyoffice-bin"; # add an AUR package
  #   yq.source = "nix"; # add a Nix package to every home
  #   ripgrep.source = "native"; # change the source of a Nix default to native
  #   yt-dlp.enable = false; # withdraw a default package
  #   ghostty.hold = true; # keep the installed version through upgrades
  #   linux = { manage = false; hold = true; }; # hold a package that Nacre does not install
  # };
}
