# Feature modules: each declares its options and contributes its own native
# packages, groups and units. The Home Manager registry lives in ./home.
# List merges follow this order.
[
  ./ai/module.nix
  ./bluetooth/module.nix
  ./desktop/module.nix
  ./gitlab-runner/module.nix
  ./hardware/module.nix
  ./networkmanager/module.nix
  ./noctalia/module.nix
  ./openrazer/module.nix
  ./power-profiles/module.nix
  ./powerpanel/module.nix
  ./sunshine/module.nix
  ./system/module.nix
  ./tailscale/module.nix
  ./vesktop/module.nix
  ./vicinae/module.nix
  ./virtualization/module.nix
]
