# Changelog

## 0.40.0 (2027-01-02)

### Features

- **desktop**: Add the scene helper of the taskbar
- **desktop**: Add the taskbar and workspaces widgets
- **desktop**: Add the taskbar and workspaces plugin of Noctalia
- **desktop**: Add a panel for questions to an assistant

### Fixes

- **hyprland**: Keep the resize edges with a moved RemoteApp window
- **winboat**: Start each app in the running Windows session
- **session-lock**: Show the notice of a skipped lock after 30 seconds

### Refactoring

- **desktop**: Collect the plugins of Noctalia in one list
- **desktop**: Move the theme of the overview to a shared place

### Documentation

- **winboat**: Name the question of Windows before a desktop connection

## 0.39.0 (2027-01-01)

### Features

- **git**: Name the credential store secret-service (breaking)
- **desktop**: Add Cifra as an optional Secret Service provider

### Fixes

- **desktop**: Keep the key of Vesktop in the Secret Service

### Documentation

- Show the desktop and the workspace overview

## 0.38.0 (2027-01-01)

### Features

- **overview**: Replace the overview and choose between two layouts (breaking)

### Fixes

- **deps**: Adopt the temporary file names of host-engine
- **overview**: Leave out windows that Hyprland does not manage

## 0.37.0 (2027-01-01)

### Features

- **ai**: Replace the skill `blueprint` with `work` (breaking)
- **ai**: Leave out seven skills that plan through an issue tracker (breaking)

### Fixes

- **shell**: Complete a command that replaced another one
- **deps**: Adopt the newest skills

### Refactoring

- **install**: Drop the check for the old project name
- **winboat**: Name the variables and the version after Forma (breaking)

### Documentation

- **agents**: Take the rules for scope, proof and heavy builds

## 0.36.0 (2026-12-31)

### Features

- **boot**: Add a GRUB password that keeps the boot unattended
- **system**: Let the engine own the systemd settings and the time zone (breaking)
- **engine**: Start a renamed packet filter before the old one stops
- Follow main without a release (breaking)
- **plan**: Show only the changes and the totals
- **home**: Hide the progress lines of a successful home activation
- **checkhealth**: Evaluate the checkout once
- **progress**: Show running tasks with the block of Forma
- **checkhealth**: Show the running check
- **checkhealth**: End with the mascot in the state of the machine

### Fixes

- **completions**: Offer the system generations for rollback
- **deps**: Adopt nix-adapter 0.10.2 with a faster path check
- **winboat**: Stop when the template names another Dockur image
- **winboat**: Apply each patch without fuzz
- **arch**: Reload systemd for a drop-in in environment.etc
- **engine**: Restart a withdrawn unit that keeps running
- **winboat**: Mount the setup script from a stable path
- **gitlab-runner**: Show the warnings of a successful controller
- **iso**: Lock a new machine to the Forma commit of its launcher
- **install**: Refuse --forma-input for a flake that names another input
- **upgrade**: Say that a pinned Forma does not move
- **upgrade**: Use the newest day that the Arch Linux Archive holds
- **plan**: Print nothing for a group without resources
- **switch**: Announce the system language only after a change
- **ci**: Lock the newest day that the Arch Linux Archive holds
- **iso**: Repeat a stalled archive download of the base installation
- **noctalia**: Accept the theme template of the session lock
- **noctalia**: Deploy with the theme of the session lock
- **deps**: Adopt the newest runnerctl, herdr-compose, Orbit and skills

### Refactoring

- **ai**: Drop the unreachable skill selection error
- **winboat**: Keep the recipe of nixpkgs unchanged
- **ai**: Remove the benchmark and probe tools (breaking)
- **arch**: Drop the systemUnits option that only a check read
- **switch**: Split arch-switch into modules
- Move the persistent host names to nix-config (breaking)
- Rename the project to Forma (breaking)
- **engine**: Take the engine from host-engine (breaking)
- **output**: Take the result lines and the color decision from host-engine
- **output**: Hold the terminal test of Bash in one file
- **cli**: Take the styles and the color decision from host-engine

### Documentation

- **development**: Name the source gate and the second download try
- **agents**: Move instructions out of prose and give two sections their reason
- Use one description and common words
- Link the option tables to the reference and state the license
- State what the code does, in common words
- **readme**: Show the mascot of Forma
- **demo**: Record one story, declare and then withdraw
- Show one recording and drop the desktop preview
- **demo**: Record the exact color of the running task
- **demo**: Show the declaration, its deployment and its withdrawal
- State how a Python test starts and reads its inputs

## 0.35.0 (2026-12-30)

### Features

- **keyring**: Add a patch for the abort on the first call of a client
- **keyring**: Build the patched gnome-keyring on Arch

## 0.34.0 (2026-12-30)

Read this before the first deployment:

- The desktop session of an account with a password starts locked. Set `desktop.sessionLock.enable = false` for the old start.
- A desktop installs `gnome-keyring`, and Git keeps its credentials there. After the deployment, restart the machine and unlock the session. Then sign in once for each Git host. Set `services.gnomeKeyring.enable = false` to switch the keyring off.
- Nacre no longer installs Pass. Set `programs.pass.enable = true` to keep it. The password store and the GPG keys stay in both cases.

### Features

- **herdr**: Show the pane token rc in the Claude rows
- **herdr**: Give Herdr the keys of orbit.nvim
- **desktop**: Set the interface fonts through options
- **desktop**: Start the session locked (breaking)
- **credentials**: Keep secrets in a keyring that the session lock opens (breaking)
- **desktop**: Give the lock screen the colors of the Noctalia theme
- **desktop**: Install Bitwarden in Zen Browser by policy

### Fixes

- **herdr**: Keep the pane keys working after a Herdr upgrade

## 0.33.0 (2026-12-28)

### Features

- **cli**: Number the stages of a deployment as [n/N]

### Fixes

- **demo**: Lock the AUR packages before the hidden upgrade

### Documentation

- **demo**: Record the demo GIFs with the current output colors
- **demo**: Record the demo GIFs with the stage counters

## 0.32.1 (2026-12-28)

### Fixes

- **noctalia**: Keep the patched build after a lock update

## 0.32.0 (2026-12-28)

Read this before the first deployment:

- The first deployment stops each GitLab Runner and starts it again. A running job is lost. Pause the runners in GitLab and wait for their jobs first.
- Do this deployment with `nacre switch`, where the stop is short. With `nacre upgrade system`, the Runners stay stopped through the package step. If that step fails, they stay stopped until the next deployment completes.
- If the purge of the old extension fails, the deployment stops before any package changes. Correct the cause and deploy again. To continue without the purge, run `nacre forget extension:gitlab-runner`.
- After this deployment, an instance that leaves `configFiles` is withdrawn. Its account, registration and caches stay. If you drop an instance in the first deployment itself, its job containers also stay.

### Features

- **winboat**: Install a guest app to a directory with a space
- **winboat**: Set the clock of a new guest from the host
- **checkhealth**: Report what failed in a WinBoat guest
- **cli**: Highlight states, commands and version changes
- **cli**: Highlight the AUR review
- **deploy**: Highlight the result lines of a deployment

### Fixes

- **aur**: Ask an AUR server that does not answer one time
- **switch**: Ask an AUR server that does not answer one time
- **install**: Name the next action when nacre-continue fails
- **switch**: Purge a removed extension before the package step
- **gitlab-runner**: Adopt gitlab-runnerctl 0.12.0
- **gitlab-runner**: Withdraw an instance that leaves configFiles (breaking)
- **aur**: Repeat a source download after a passing host error

### Refactoring

- Resolve the findings of the new linters

### Documentation

- **gitlab-runner**: State what a withdrawn Runner keeps
- **operation**: Describe the output styles
- Align the agent rules with the current template

## 0.31.0 (2026-12-27)

### Features

- **paccache**: Set the number of kept package versions
- **desktop**: Prefer Noto Sans TC for Chinese text

### Fixes

- **aur**: End an AUR step that never answers
- **gitlab-runner**: Withdraw the CA copies of an old GitLab host (breaking)

### Documentation

- **noctalia**: State the time of the first patched build

## 0.30.0 (2026-12-27)

### Features

- **home**: Link any home file to a local path for development
- **checkhealth**: Report development links and missing sources
- **herdr**: Add the Herdr workflow to the dev profile
- **ci**: Add a script that moves the Noctalia pin
- **ci**: Add a script that lands a tested update
- **ci**: Land the updates without a review
- **ai**: Let a machine declare its own GGUF models
- **ai**: Add the idle unload time and the host prompt cache
- **ai**: Make Qwen4 35B A3B the default local model (breaking)
- **ai**: Install the code-quality skill
- **arch**: Converge a resource group from generated data
- **ai**: Converge AI from data that Nix generates (breaking)
- **systemd**: Restart a unit when its drifted file is repaired

### Fixes

- **ci**: Run deployment tests for each input they read
- **ai**: Drop the setup-pre-commit skill that upstream removed
- **winboat**: Pass the X11 lock flags that FreeRDP 3.34 requires
- **home**: Restore a published source after its development path
- **arch**: Fall back to the official mirror of the Arch Linux Archive
- **winboat**: Stop a hung FreeRDP test after five minutes
- **ai**: Adopt the conditional AGENTS.md template of setup-repo-docs
- **runner**: Adopt gitlab-runnerctl v0.8.0
- **neovim**: Adopt Orbit fbdea0b
- **noctalia**: Follow Noctalia 5.8.0
- **arch**: Restart nix-daemon after a Nix upgrade
- **nixos**: Stop the libvirt Cloud Hypervisor service
- **ai**: Adopt the corrected blank-line checker
- **ai**: Load a model again after an idle unload
- **ai**: Show the router restart in the plan
- **core**: List the restart of a changed unit file in the plan
- **arch**: Keep the sudo refresh after a validation during a refusal
- **ci**: Let a Noctalia release wait for the Arch archive
- **arch**: Repeat a restart that systemd never received
- **gitlab-runner**: Adopt gitlab-runnerctl 0.10.2

### Refactoring

- **arch**: Move the file and unit code of core to an engine

### Documentation

- **ci**: Explain how lock update pull requests start checks
- **herdr**: State that the Windows theme differs
- Describe resource groups and the AI records

## 0.29.0 (2026-12-11)

### Features

- **system**: Remove old generations and package files on timers (breaking)

### Fixes

- **install**: Keep /etc files that match their declaration before deployment
- **system**: Keep the nix.settings baseline when a machine sets one key
- **system**: Substitute without HTTP/2 by default

### Documentation

- **license**: State the license as GPL-3.0-or-later

## 0.28.4 (2026-12-10)

## 0.28.3 (2026-12-10)

### Fixes

- **winboat**: Redirect host cameras to Windows apps

### Documentation

- **readme**: Drop the recorder link and the speed from the demo caption

## 0.28.2 (2026-12-10)

### Fixes

- **winboat**: Start guest installers with the shell's command line

## 0.28.1 (2026-12-10)

### Fixes

- **arch**: Keep the sudo timestamp through a long deployment

## 0.28.0 (2026-12-09)

### Features

- **arch**: Restart slow downloads in every makepkg run
- **aur**: Keep verified sources across locked commits

### Fixes

- **arch**: Repeat a failed download from the archive date

### Documentation

- **changelog**: List the gitlab-runnerctl 0.4.6 fix under 0.27.1

## 0.27.1 (2026-12-09)

### Fixes

- **gitlab-runner**: Adopt gitlab-runnerctl 0.4.6, which removes the registry certificate directory that it created when a CA is withdrawn

## 0.27.0 (2026-12-09)

### Features

- **winboat**: Provision declared guest apps and registry values

## 0.26.1 (2026-12-09)

### Fixes

- **winboat**: Keep RemoteApp input across an input method restart
- **winboat**: Read the guest clock as UTC from the first desktop
- **winboat**: Apply a RemoteApp window style before its map
- **noctalia**: List a floating XWayland client only with a foreign toplevel

### Documentation

- **winboat**: Record the RemoteApp taskbar icon and the reinstall steps

## 0.26.0 (2026-12-09)

### Features

- **checkhealth**: Report an unreachable or stale mirror
- **aur**: Keep the sources of each locked commit

### Fixes

- **install**: Create the machine checkout under XDG_CONFIG_HOME
- **system**: Refuse an unsupported locale before locale.gen changes
- **system**: Accept each supported UTF-8 locale
- **install**: Accept only a supported UTF-8 locale
- **overview**: Deploy the overview configuration with its unit
- **aur**: Restart a slow source download on a new connection

### Refactoring

- **arch**: Name pacman.conf and nix.conf once in core
- **openrazer**: Export the daemon unit name

## 0.25.1 (2026-12-08)

### Fixes

- **checkhealth**: Advise an upgrade when the repository is behind the patched build

## 0.25.0 (2026-12-08)

### Features

- **cli**: Record a rejected AUR commit in aur.lock
- **arch**: Stop when a PKGBUILD does not generate its .SRCINFO

### Fixes

- **install**: Accept a second nacre install in a checkout without a commit

### Documentation

- **packages**: Describe undeclared packages and AUR helpers

## 0.24.1 (2026-12-08)

### Fixes

- **noctalia**: Follow Noctalia 5.7.0

## 0.24.0 (2026-12-08)

### Fixes

- **winboat**: Give RemoteApp classes a namespace prefix (breaking)
- **noctalia**: Replace application names in the patch with generic rules

## 0.23.0 (2026-12-08)

### Features

- **ai**: Stop a deployment that leaves loopback
- **cli**: Review each AUR change before aur.lock moves (breaking)
- **cli**: Review AUR changes in upgrade system and install (breaking)

### Fixes

- **arch**: Keep patched builds under the XDG cache

### Refactoring

- **arch**: Name the exit statuses
- **arch**: Build one makepkg environment
- **arch**: Name the state root and the AUR marker once in each unit
- **ai**: Read the AI paths from the manifest
- **arch**: Derive the reserved and text paths from their owners
- **firewall**: Bind the firewall names once
- **cli**: Name the project source, profile and timeouts once
- **scripts**: Declare the install script's names at the top

### Documentation

- Describe the AUR review

## 0.22.0 (2026-12-08)

### Features

- **cli**: Lock each AUR package's commit with nacre upgrade aur
- **arch**: Read the AUR lock through arch.aurLock
- **core**: Queue and record the AUR builds
- **arch**: Build the locked AUR commit with makepkg (breaking)
- **cli**: Move aur.lock in upgrade system and install
- **scripts**: Lock AUR packages in the ISO and container installs

### Documentation

- Describe aur.lock and the makepkg build

## 0.21.0 (2026-12-08)

### Features

- **packages**: Name the Home Manager manager Home Manager (breaking)
- **cli**: Offer nacre upgrade system when a switch lacks packages

### Fixes

- **hotspot**: Wake the password prompt on a signal
- **packages**: Keep a declared package that pacman holds as a dependency
- **arch**: Build AUR packages without debug packages

### Refactoring

- **ai**: Name the AI pending markers ai-<action> (breaking)
- **hotspot**: Read connection properties through one reader
- **vesktop**: Keep the default settings in the feature
- **arch**: Move the deployment wrapper to the Arch platform
- **arch**: Name the uninstall path with withdraw and uninstall
- **core**: Split the core runtime by resource kind

## 0.20.0 (2026-12-08)

### Features

- **hardware**: Install nvtop only with AMD graphics (breaking)
- **ai**: Adopt the record-demo skill
- **ai**: Link the abnertu skills to a local checkout
- **packages**: Install every package natively (breaking)

### Fixes

- **noctalia**: Focus a taskbar window that Hyprland names by its stableId
- **ci**: Pass the VM job's system features through the Nix action
- **install**: Run the unbundled ISO installer and drop the old checkout path
- **networkmanager**: Restart only for enabled drop-ins
- **demo**: Keep the plan colors in the demo GIFs
- **ai**: Read local skill sources without copying them to the store
- **ci**: Write evaluation inputs before the read-only flake check
- **just**: Fail the check recipe on a missing or empty check group
- **ci**: Evaluate the container test configurations in Validate

### Refactoring

- **arch**: Read the always-present extension purge flag directly

### Documentation

- **cli**: Complete and describe nacre install --snapshot
- **demo**: Record the demo in a disposable container
- **guides**: Link the option reference instead of field tables
- **readme**: Show a build, a deployment and a withdrawal
- **demo**: Record the demo GIFs with their plan colors
- **gitlab-runner**: Link the runnerctl configuration guide
- **development**: Describe the grouped check and the kept container logs
- **ai**: Split the skillsPath rules and name the updater exception
- **packages**: Describe native packages
- **packages**: Use one name for one package concept

## 0.19.0 (2026-12-07)

### Features

- **ssh**: Add services.ssh.remote for key-based remote login
- **nixos**: Run the Hyprland desktop on NixOS
- **nixos**: Export the noctalia-config app
- **noctalia**: Deploy preferences through a system switch on NixOS
- **cli**: Run nacre noctalia and its drift check on NixOS
- **desktop**: Install every gvfs backend package by default (breaking)
- **cli**: Print the package report as JSON with nacre packages --json
- **profiles**: Install pnpm in the dev profile
- **packages**: List the packages that a home installs outside Nacre's entries
- **arch**: Report each converged extension
- **arch**: Restart services after package or configuration changes
- **tailscale**: Manage the listener in the shared firewall
- **desktop**: Include Remmina and FreeRDP
- **wine**: Add optional Wine tools
- **desktop**: Add opt-in WinBoat support
- **arch**: Download packages from declared mirrors
- **install**: Seed arch.mirrors from the live mirrorlist
- **install**: Install the ISO base through ranked mirrors
- **packages**: Keep GUI packages on the distribution (breaking)
- **noctalia**: Patch the taskbar and render its Arch package
- **noctalia**: Build the patched package in nacre upgrade system (breaking)
- **install**: Lock a given archive date with --snapshot

### Fixes

- **core**: Reload a withdrawn unit that keeps running
- **noctalia**: Detect a running Noctalia behind a Nix wrapper
- **nixos**: Make every system package's fonts visible to fontconfig
- **nixos**: List the packages that NixOS modules load in nacre packages
- **nixos**: Load each declared fcitx5 addon
- **nixos**: Load the parent of each declared desktop plugin
- **nixos**: Load Qt 6 plugins built with the desktop stack's Qt
- **nixos**: Leave out withdrawn fcitx5-configtool and gvfs-mtp
- **noctalia**: Record the system switch of a NixOS deploy
- **noctalia**: Show the Arch home build and activation with --verbose
- **nixos**: Follow the declared gvfs backends and their udev rules
- **runner**: Adopt gitlab-runnerctl v0.4.4
- **neovim**: Adopt Orbit with clean LuaLS test diagnostics
- **runner**: Adopt gitlab-runnerctl v0.4.5
- **winboat**: Keep RemoteApp frames aligned during unfocused moves
- **winboat**: Preserve editing keys with the host input method
- **winboat**: Recover from stale Podman USB mappings
- **overview**: Move WinBoat resize edges with their window
- **winboat**: Set the Windows time zone during setup
- **nixos**: Import the snakeoil SSH keys without a nixpkgs store copy
- **demo**: Keep native colors in the VHS demo
- **install**: Install a fresh ISO system from its archive date
- **winboat**: Read the guest clock as UTC
- **install**: Read mirrors through one parser and rank them best-effort
- **install**: Skip the archive host in any letter case
- **hyprland**: Draw no frame around RemoteApp resize edges
- **install**: Restore an ISO machine at the base installation's date
- **arch**: Download again from the archive when a mirror fails
- **arch**: Install AUR repository dependencies from the archive date
- **noctalia**: Harden the patched package stage after review
- **noctalia**: Restore the repository build before the mirrorlist returns
- **overview**: Move RemoteApp resize edges at any desktop scale
- **winboat**: Push the guest server again when its patch changes
- **overview**: Take the edge width only from windows on the frame
- **iso**: Keep comments and line endings when a restore moves its date
- **nixos**: Keep the lifecycle test's ssh off the driver's input
- **noctalia**: Build CI's patched package from the machine's build inventory
- **ci**: Save caches only from main pushes and fail on cache errors
- **noctalia**: Install the resolved Arch packages before CI's patched build
- **ci**: Keep concurrent runs' caches and refresh before pruning
- **winboat**: Drop the podman-compose test that never runs
- **checkhealth**: Read pacman's Required By field in the C locale
- **noctalia**: Hide RemoteApp resize edges by their missing title
- **install**: Share the name and snapshot rules with the ISO bootstrap
- **system**: Find another fstrim timer through the JSON timer list
- **arch**: Resolve LizardByte packages by their exact name
- **ci**: Check out the full history for the installer evaluation

### Refactoring

- **noctalia**: Own the NixOS package overlay in the Noctalia module
- **arch**: Remove arch-switch --check and the check-arch recipe (breaking)
- **arch**: Drop the home-switch flake app (breaking)
- **cli**: Remove helpers that nothing calls
- **flake**: Drop lib.configurations (breaking)
- **noctalia**: Drop unread fields from the build value and type it
- **core**: Drop preflight's unused installed parameter
- **core**: Require every section of the core receipt (breaking)
- **firewall**: Drop the removed provider option's assertion (breaking)
- **ai**: Remove the renamed skill option aliases (breaking)
- **cli**: Find the checkout only in ~/.config/nacre (breaking)
- **home**: Drop fallbacks for account sources that always exist
- **runner**: Read the controller input directly
- **core**: Drop the never-set onlyIfActive restart field and stale comments
- **hotspot**: Pass the declared hotspot to the adapter
- **checkhealth**: Drop the second missing-command branch
- **iso**: Check a cloned machine once
- **system**: Remove the one-value timesyncd provider option (breaking)
- **firewall**: Remove the fixed incoming, outgoing and routed options (breaking)
- **packages**: Default an inventory entry's source to native (breaking)
- **hotspot**: Read drift through the shared property reader
- **core**: Settle a started unit and plan restarts through one hash rule
- **core**: Decide once whether an unrecorded file is Nacre's
- **core**: Purge the declared blocks instead of a copy of them
- **system**: Read the fstrim drop-ins from nix-adapter's systemd bases
- **hotspot**: Leave the address and uplink rules to the configuration
- **hotspot**: Share the connection parser and type with hotspot-prepare
- **arch**: Test the running kernel's modules in one place
- **system**: Keep the fixed settings paths in the adapter
- **cli**: Write and read the last-switch record in one place
- **cli**: Decide once whether a stream takes colors and progress bars
- **checkhealth**: Read the repository version of a patched package with --print-format
- **checkhealth**: List failed units from systemctl's JSON output
- **checkhealth**: Report Noctalia drift in noctalia-config's own words
- **nix**: Derive sysctl and nix.conf settings once
- **noctalia**: Own the patched build on Arch
- **nix**: Define the baseline priority in one place
- **nix**: Look up resolved packages and gvfs parts once
- **networkmanager**: Restart on each conf.d drop-in
- **ssh**: Reload sshd from the triggers of its files
- **sunshine**: Derive its active state once
- **nixos**: Read the dry activation from NIXOS_ACTION
- **ai**: Evaluate the AI interface once
- **packages**: Resolve Arch names in one place
- **graphical-session**: Wait for the tray in a script file
- **flake**: Read the fixture's option declarations once
- **platforms**: Build the shared outputs in one file
- **noctalia**: Patch one source for both platforms

### Documentation

- **packages**: Link the package guide from machines and name the source conflict
- **demo**: Record the terminal demo with VHS
- **readme**: Show the current desktop in the preview
- **operation**: Drop version history from the older-host notes
- State the withdrawal of a disabled feature and the NixOS roles

## 0.18.2 (2026-12-02)

## 0.18.1 (2026-12-02)

### Fixes

- **packages**: Install mpv-mpris from the extra repository

## 0.18.0 (2026-12-02)

### Features

- **cli**: Rename purge to uninstall (breaking)

## 0.17.0 (2026-12-02)

### Features

- **withdrawal**: Return packaged units and installed packages to their state before Nacre (breaking)

### Documentation

- **agents**: Reconcile the deployment rules with the declarative contract
- **purge**: Define purge as the exit from Nacre and name its safety exceptions

## 0.16.0 (2026-12-02)

### Features

- **accounts**: Disable a withdrawn system account instead of keeping it usable (breaking)
- **nixos**: Return withdrawn sysctl keys and kernel modules to their state before Nacre
- **packages**: Remove a withdrawn package that Nacre installed (breaking)
- **generations**: Roll back the whole system on Arch and NixOS (breaking)
- **packages**: Lock Arch repository packages to an Arch Linux Archive date (breaking)

## 0.15.0 (2026-12-02)

### Features

- **cli**: Support NixOS hosts in packages and checkhealth
- **nixos**: Run the minimal role on NixOS from the same policy
- **systemd**: Reload a running unit when its reload triggers change
- **firewall**: Load one nftables table on Arch and NixOS in place of UFW (breaking)

### Documentation

- **nixos**: Describe the NixOS platform and its differences from Arch
- **agents**: State the declarative contract that both platforms follow
- Drop the migration guide until 1.0.0

## 0.14.0 (2026-12-01)

### Features

- **packages**: Declare packages by logical name through one registry (breaking)
- **cli**: List packages, their managers and their state with nacre packages

### Fixes

- **install**: Keep the machine template valid Nix

### Refactoring

- **ai**: Drop an unused rec from the artifact set
- **platform**: Read one checked configuration and dispatch by platform (breaking)
- **modules**: State feature requirements through neutral options (breaking)
- **home**: Compose homes from one feature registry (breaking)

### Documentation

- **packages**: Generate a package reference and check that it stays current
- **packages**: Describe the package registry and the Arch and NixOS scope
- **options**: Generate an option reference and check that it stays current
- **cli**: Generate a CLI reference from nacre --help
- Reorganize the guides by operator task

## 0.13.0 (2026-11-30)

### Features

- **systemd**: Add typed timers, sockets and paths
- **hotspot**: Create the AP connection with nacre hotspot prepare
- **etc**: Declare binary files and symlinks
- **users**: Declare system accounts and groups
- **users**: Stop when an existing account differs from its declaration
- **home**: Redesign the default prompt with theme colors
- **noctalia**: Layer reviewed preferences over bundled defaults
- **hyprland**: Bundle the default compositor configuration (breaking)
- **hyprland**: Isolate the live runtime configuration (breaking)
- **profile**: Add opt-in workstation tools
- **boot**: Manage arguments for installed Arch GRUB
- **sunshine**: Offer an opt-in Desktop-only profile
- **install**: Build and restore workstations from the Arch ISO

### Fixes

- **core**: Plan lost-receipt files as Nacre's
- **core**: Restart a changed socket with its service
- **hotspot**: Clean up after every interrupted or failed prepare
- **etc**: Keep the restart triggers of source entries
- **etc**: Restore link owners and check every link target
- **users**: Plan missing accounts and prove each account check
- **hotspot**: Turn off echo before the password prompt
- **systemd**: Refuse wantedBy on packaged units and drop-ins
- **home**: Restore the lean prompt colors
- **vesktop**: Seed writable preferences during activation
- **install**: Detect CPU microcode independently of graphics (breaking)
- **core**: Support plans before native resources are installed
- **firewall**: Validate UFW before forwarding is enabled

### Refactoring

- **home**: Trim the default prompt to used segments
- **desktop**: Colocate home integrations with their owners
- **hyprland**: Consolidate helper settings in Lua

### Documentation

- **hyprland**: Keep only the current configuration layout

## 0.12.0 (2026-11-26)

### Features

- **cli**: Rename doctor to checkhealth (breaking)
- **etc**: Declare /etc files and withdraw them on removal (breaking)
- **systemd**: Declare system units with systemd.units and services (breaking)
- **system**: Withdraw the drop-ins of settings that go away
- **system**: Restore the locale, console, time zone and hostname
- **firewall**: Withdraw the UFW rules that Nacre added
- **hotspot**: Restore the hotspot connection when it goes away
- **system**: Purge returns system settings to their values before Nacre (breaking)
- **core**: Withdraw groups, capabilities, sysctl, modules and the repository
- **purge**: Uninstall Nacre through the withdrawal path (breaking)
- **kernel**: Let features declare the forwarding they need (breaking)
- **extensions**: Retire a removed extension with its last adapter (breaking)
- **packages**: Exclude default packages with packages.exclude
- **home**: Let machine home modules replace any Nacre default
- **ai**: Withdraw the AI services when AI or its proxy goes away (breaking)

### Fixes

- Make withdrawal safe across crashes, purge and plan

## 0.11.0 (2026-11-24)

### Features

- **cli**: Color terminal output and print the built deployment
- **runner**: Adopt complete Runner removal
- **install**: Pin a new machine flake to the running release
- **cli**: Add upgrade self to adopt the newest Nacre
- **install**: Restore a machine from its repository with --repo
- **install**: Replace bootstrap.sh with a release install.sh (breaking)

### Fixes

- **runner**: Adopt gitlab-runnerctl v0.4.1
- **runner**: Adopt gitlab-runnerctl v0.4.2
- **runner**: Adopt gitlab-runnerctl v0.4.3
- **ai**: Select the renamed blueprint skill

### Refactoring

- Adopt nix-adapter v0.9.0 (breaking)
- **cli**: Rename update to upgrade system and --flake to --dir (breaking)

### Documentation

- **demo**: Show the current machine workflow

## 0.10.0 (2026-11-10)

### Features

- **deployment**: Support opt-in extension purge hooks
- **runner**: Integrate native deployment and configured operator commands (breaking)

## 0.9.0 (2026-11-06)

### Features

- **ai**: Restore configurable built-in agent skills (breaking)

### Documentation

- **ai**: Explain built-in skill selection and migration

## 0.8.1 (2026-11-06)

### Refactoring

- **desktop**: Adopt the rewritten Hyprland configuration

## 0.8.0 (2026-11-06)

### Features

- **ai**: Take agent skill sets from the machine flake (breaking)

### Fixes

- **ai**: Make the benchmark tests independent of process timing

### Refactoring

- Adopt nix-adapter v0.7.0 (breaking)
- **options**: Declare every option explicitly and describe it
- **cli**: Split the nacre command into a package by concern
- **switch**: Name the deployment stages and document every step
- **adapters**: Split core and system convergence by resource
- **ai**: Split AI preflight, convergence and preparation into steps
- **ai**: Split the benchmark into its parser, monitor and matrix
- **noctalia**: Split the sync command's entry point and deploy

### Documentation

- **nix**: State what each Nix file owns in a header comment
- Clarify ownership and rewrite the operator guides

## 0.7.0 (2026-11-05)

### Features

- **ai**: Bound model memory and own measured runtime defaults (breaking)
- **ai**: Install gh and project the gh and abnertu skill sets

### Refactoring

- **checks**: Exercise native ownership and session behavior

### Documentation

- Tighten the README, agent rules and deployment guide
- **readme**: Fix CI and release badges
- **readme**: Align the Check badge with Hypr
- Simplify the check badge label
- Drop the license badge and section, add a Nix badge and index guides
- Rewrite README and AGENTS.md to ASD-STE100 writing rules
- Rewrite the guides to ASD-STE100 writing rules
- Align writing rules with documentation skill 0.4.1

## 0.6.2 (2026-10-21)

### Features

- **ai**: Install kepano's Obsidian skills

## 0.6.1 (2026-10-19)

### Fixes

- **noctalia-config**: Deploy with nacre's input overrides and checkout

### Refactoring

- **profiles**: Tidy the shell, Git and package baselines

## 0.6.0 (2026-10-19)

### Features

- **home**: Ship default tool configurations and make Ghostty the terminal (breaking)
- **arch**: Let machine flakes add adapters; drop Personal Agent and GitLab Runner (breaking)
- **bootstrap**: Run from curl and continue into nacre install

## 0.5.0 (2026-10-19)

### Features

- **config**: Let machines add packages and config sources (breaking)
- **cli**: Pass --override-input to every Nix evaluation

### Fixes

- **system**: Converge UTC on a machine without /etc/localtime

### Refactoring

- **ai**: Remove Antigravity and the Obsidian vault skill (breaking)
- **home**: Move personal dotfiles out of the workstation profile (breaking)
- Remove the maintainer's machine from Nacre (breaking)

## 0.4.0 (2026-10-18)

### Features

- **cli**: Add bash and zsh completions

## 0.3.0 (2026-10-18)

### Features

- **arch**: Hold packages at their installed version during update
- **cli**: Report doctor's findings after every update
- **home**: Start new user units on activation
- **home**: Declare fcitx5 settings read-only
- **noctalia-config**: Report uncaptured GUI changes in doctor

### Refactoring

- **desktop**: Remove the unused top-level Quickshell configuration

### Documentation

- **backup**: Cover fcitx5 learning and uncaptured Noctalia changes

## 0.2.0 (2026-10-18)

### Features

- **cli**: Add doctor and changes

### Fixes

- **desktop**: Stop Kitty from opening every window maximized
- **cli**: Find the installing account without USER

### Refactoring

- Drop the transitional nix.conf (breaking)

## 0.1.0

First Nacre release, extracted from the personal Nix configuration.

- Machine flakes: `nacre.lib.mkFlake { modules = [ ./configuration.nix ]; }`. Each machine follows Nacre as an input and upgrades with `nix flake update nacre`.
- `nacre` command: `install` (creates the machine flake), `plan`, `switch`, `update`, `purge`, `status`, `generations`, `rollback`, and the AI, Runner and Noctalia operations.
- `nacre plan` previews every adapter's files, units, restarts and runtime changes, judged as convergence judges them.
- Roles: `minimal` and `workstation` baselines below host defaults; host-specific features are opt-in.
- Typed configuration evaluated into one deployment: Arch adapters converge native state, then the embedded Home Manager generation activates.
- Python orchestration and adapters, pyright strict, with every adapter manifest declared as a `TypedDict` and checked against what Nix generates.
- Read-only `plan`, idempotent repeat runs, pending markers for interrupted work and a scoped `purge`.
- `update` resolves the inventory against the full upgrade it performs and reports pacman's dependency conflicts.
- `nix.settings` manages the Nix daemon settings in a block of `/etc/nix/nix.conf`; checkouts live at `~/.config/nacre`.
- Hyprland desktop with Noctalia; application themes, including running Kitty windows, follow the wallpaper.
- Optional local AI (llama.cpp behind llama-swap), Claude Code and Claude Desktop with pinned agent skills, virtualization, GitLab Runner, Personal Agent and Wi-Fi hotspot.
- CI: flake checks, a container deployment test and weekly input updates.
