# What the AI module manages on Arch: the model router, and the proxy that
# Tailscale serves.
{ config, tailscale }:
rec {
  llama = config.enable && config.llama.enable;
  proxy = llama && config.llama.proxy.enable && tailscale;
}
