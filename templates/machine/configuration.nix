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
  # The AUR commit of each AUR package; `nacre upgrade aur` and `nacre upgrade system` move it after a review.
  arch.aurLock = ./aur.lock;
  # Each week, remove generations older than 30 days and unused store paths.
  nix.gc.enable = true;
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
  #   remmina = { }; # add a package
  #   onlyoffice.arch.aur = "onlyoffice-bin"; # add an AUR package
  #   yt-dlp.enable = false; # withdraw a default package
  #   ghostty.hold = true; # keep the installed version through upgrades
  #   linux = { manage = false; hold = true; }; # hold a package that Nacre does not install
  # };
}
