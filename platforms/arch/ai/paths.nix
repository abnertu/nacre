# The files that the AI adapter writes; its manifest passes them as `paths`.
{
  switcherConfig = "/etc/llama-swap/config.yaml";
  switcherUnit = "/etc/systemd/system/llama-swap.service";
  caddyMain = "/etc/caddy/Caddyfile";
  caddySite = "/etc/caddy/conf.d/nix-config-llama.caddy";
}
