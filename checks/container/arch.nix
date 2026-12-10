# The Arch base of checks/arch.json, which the container image matches.
{ lib, ... }:
let
  lock = lib.importJSON ../arch.json;
in
{
  arch.snapshot = lock.snapshot;
  arch.mirrors = [ lock.mirror ];
}
