# The logical packages of each AI tool. modules/packages/catalog.nix maps them.
# Each package is required, because the tool is the package.
{
  codex = [ "codex" ];
  claude = [ "claude-code" ];
  claudeDesktop = [ "claude-desktop" ];
}
