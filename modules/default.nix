# The feature registry. Each entry may have a policy `module`, per-account
# `switches` (`users.users.<name>.modules.<switch>.enable`) and `home` parts.
# A home part has one gate:
# - `always`: always imported; the module checks its own condition.
# - `switch`: imported with that switch of the account and the desktop.
# - `profile`: imported with that profile of the account.
# Policy modules merge in entry name order; list merges follow it.
{
  ai = {
    module = ./ai/module.nix;
    home = [ { always = ./ai/home.nix; } ];
  };
  assistant = {
    module = ./assistant/module.nix;
    home = [
      {
        switch = "graphical-session";
        module = ./assistant/home.nix;
      }
    ];
  };
  bluetooth.module = ./bluetooth/module.nix;
  cifra = {
    module = ./cifra/module.nix;
    home = [ { always = ./cifra/home.nix; } ];
  };
  desktop.module = ./desktop/module.nix;
  firewall.module = ./firewall/module.nix;
  fcitx5.home = [ { always = ./fcitx5/home.nix; } ];
  git-credentials.module = ./git-credentials/module.nix;
  gitlab-runner.module = ./gitlab-runner/module.nix;
  graphical-session = {
    switches.graphical-session.description = "the systemd user services of the Hyprland session";
    home = [
      {
        switch = "graphical-session";
        module = ./graphical-session/home.nix;
      }
    ];
  };
  hardware.module = ./hardware/module.nix;
  herdr = {
    module = ./herdr/module.nix;
    home = [
      {
        profile = "dev";
        module = ./herdr/home.nix;
      }
    ];
  };
  hyprland = {
    switches.hyprland.description = "the Hyprland configuration and its UWSM entry point";
    home = [
      {
        switch = "hyprland";
        module = ./hyprland/home.nix;
      }
    ];
  };
  keyring.module = ./keyring/module.nix;
  neovim = {
    module = ./neovim/module.nix;
    home = [
      {
        profile = "dev";
        module = ./neovim/home.nix;
      }
    ];
  };
  networkmanager.module = ./networkmanager/module.nix;
  noctalia = {
    module = ./noctalia/module.nix;
    switches = {
      noctalia-storage.description = "Noctalia's file-based key storage";
      noctalia-config.description = "the reviewed Noctalia preferences and the noctalia sync tool";
    };
    home = [
      # Machine homes set its options; its config applies with noctalia-config.
      { always = ./noctalia/preferences; }
      { always = ./noctalia/plugins.nix; }
      {
        switch = "noctalia-storage";
        module = ./noctalia/storage.nix;
      }
    ];
  };
  openrazer.module = ./openrazer/module.nix;
  overview.home = [
    {
      switch = "graphical-session";
      module = ./overview/home.nix;
    }
  ];
  packages.module = ./packages/module.nix;
  power-profiles.module = ./power-profiles/module.nix;
  powerpanel.module = ./powerpanel/module.nix;
  ssh.module = ./ssh/module.nix;
  quickshell.home = [
    {
      switch = "graphical-session";
      module = ./quickshell/home.nix;
    }
  ];
  session-lock = {
    module = ./session-lock/module.nix;
    home = [ { always = ./session-lock/home.nix; } ];
  };
  sunshine = {
    module = ./sunshine/module.nix;
    home = [ { always = ./sunshine/home.nix; } ];
  };
  system = {
    module = ./system/module.nix;
    home = [ { always = ./system/home.nix; } ];
  };
  tailscale.module = ./tailscale/module.nix;
  taskbar.home = [
    {
      switch = "graphical-session";
      module = ./taskbar/home.nix;
    }
  ];
  vesktop = {
    module = ./vesktop/module.nix;
    home = [
      {
        profile = "workstation";
        module = ./vesktop/home.nix;
      }
    ];
  };
  vicinae.module = ./vicinae/module.nix;
  virtualization.module = ./virtualization/module.nix;
  winboat = {
    module = ./winboat/module.nix;
    home = [ { always = ./winboat/home.nix; } ];
  };
  wine.module = ./wine/module.nix;
  zen-browser.module = ./zen-browser/module.nix;
}
