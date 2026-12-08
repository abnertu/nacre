# CLI reference

Generated from `nacre --help` by `just docs`. Do not edit it.

```text
usage: nacre [--dir PATH] [--override-input INPUT REF]... [--verbose] <command> [arguments]

Setup
  install [OPTIONS]        write configuration.nix for this machine, then plan and upgrade system
                           --user NAME --hostname NAME --role minimal|workstation|runner
                           --runner-config FILE (repeat for each runner instance)
                           --timezone ZONE --locale LOCALE --yes --force --checkout-only
                           --yes also locks each AUR package at the AUR head without a review
                           --snapshot DATE locks the Arch Linux Archive date (default: yesterday, UTC)
                           --checkout-only creates the machine checkout without planning or deploying
                           --nacre-input REF selects the Nacre input with --checkout-only
  install --repo URL [--yes]
                           clone the machine repository, pin the newest Nacre, then plan and upgrade system

Deployment
  plan                     show what switch would change; changes nothing
  switch                   converge Arch, then activate the home generation
  upgrade system           review AUR changes, move arch.snapshot to yesterday, then switch and upgrade packages
                           without a terminal, AUR changes wait for nacre upgrade aur
  upgrade self [--yes]     pin the newest Nacre on the checkout's channel, plan, then switch
  upgrade aur [--yes]      review each AUR change, then move aur.lock to the accepted heads; installs nothing
                           --yes accepts each change without a question
  uninstall                stop managing this Arch machine; withdraw what Nacre manages
  forget KIND:NAME         leave one drifted record unmanaged; changes no file

Inspection
  status                   checkout, last switch, home generation, pending work
  checkhealth              report problems that need attention; changes nothing
  packages [--json]        list declared, unmanaged and duplicate packages; changes nothing
                           --json prints the report as one JSON object
  changes [--since TIME]   package changes since the last update (or TIME)
  generations              list system generations
  rollback [GENERATION]    switch to an earlier system generation with its home

Source
  check                    run every flake check
  build                    build the deployment without activating

Features
  ai prepare [build|model] prepare the pinned llama.cpp build and models
  hotspot prepare          create the declared hotspot connection
  noctalia ACTION [ARGS]   ACTION: capture, deploy

The checkout is --dir, else $NACRE_DIR, else ~/.config/nacre.
--override-input reaches every Nix evaluation, for example to try a local
Nacre checkout: nacre --override-input nacre path:$HOME/codebase/nacre switch
```
