# Independent source fixture: do not import the operator's configuration entry.
{ config, lib, ... }:
{
  networking.hostname.name = lib.mkDefault "fixture";
  # Opt in to every feature so checks can switch each one off.
  networking.hotspot = lib.mapAttrs (_: lib.mkDefault) {
    enable = true;
    connection = "fixture-ap";
    ssid = "Fixture";
    interface = "wifi0";
    uplink = "eth0";
    channel = 36;
    address = "192.0.2.1/24";
  };
  deployment.username = "fixture";
  # `just aur-lock` moves it to the AUR head.
  arch.aurLock = ./aur.lock;
  hardware.initramfs.images = [ "/boot/initramfs-linux.img" ];
  services.powerpanel.enable = lib.mkDefault true;
  hardware.openrazer.enable = lib.mkDefault true;
  services.gnomeKeyring.patch = lib.mkDefault true;
  # The module of an assistant sets the socket on a real machine.
  desktop.assistant = {
    enable = lib.mkDefault true;
    socket = lib.mkDefault "/run/fixture/acp.sock";
    # A check that switches the panel off leaves the other options as they are.
    voice.input.enable = lib.mkDefault config.desktop.assistant.enable;
  };
  # A machine-provided adapter, as machine flakes add through arch.extensions.
  arch.extensions.fixture = {
    label = "fixture-extension";
    adapter = ./extension/adapter.py;
    manifest.greeting = "fixture";
  };
  # Synthetic skill sets; a machine flake declares its own from flake inputs.
  programs.ai.skills.sets = {
    upstream = {
      source = ./skills/upstream;
      skills.sample-upstream = "skills/sample-upstream";
    };
    personal = {
      source = ./skills/personal;
      skills.sample-personal = "skills/sample-personal";
    };
  };
  programs.ai.llama = {
    enable = lib.mkDefault true;
    model = {
      name = "qwen4-35b-a3b-ud-iq2-s";
      device = "ROCm0";
      contextSize = 4096;
    };
  };
  users.users.fixture = {
    description = "Fixture login";
    homeDirectory = "/home/fixture";
    stateVersion = "26.05";
    admin = true;
    homeModules = [ ./home.nix ];
  };
}
