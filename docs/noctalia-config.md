# Noctalia configuration

Nacre projects public Noctalia defaults into the managed home. The `noctalia-config` home module owns this file.

Keep reviewed changes in `homes/<user>/noctalia/config.toml` in the machine flake. The usual machine checkout is `~/.config/nacre`. Machine values override matching default keys. Tables merge recursively. Lists replace the default list. Keep credentials and personal data outside the flake.

To begin, track an empty snapshot:

```bash
mkdir -p homes/alice/noctalia && touch homes/alice/noctalia/config.toml
git add homes/alice/noctalia/config.toml
```

Select it in `configuration.nix`:

```nix
users.users.alice.home.workstation.noctalia.preferencesFile = ./homes/alice/noctalia/config.toml;
```

With `preferencesFile = null`, the home uses the bundled defaults. Disable `users.users.alice.modules.noctalia-config.enable` to leave preferences unmanaged. If a writable `config.toml` already exists at the destination, move it aside before you activate the generation.

Select only reviewed preferences. Noctalia storage, includes, hooks and credential fields do not belong in a snapshot. Keep custom policy separate. Configure [theme templates](desktop-session.md#themes) for generated colors.

## Capture

```bash
nacre noctalia capture --dry-run
nacre noctalia capture
```

Capture does these steps:

1. Exports effective preferences.
2. Filters the sections that Nacre can capture.
3. Keeps values that differ from Nacre's defaults.
4. Validates the merged preferences.
5. Replaces the selected, tracked snapshot atomically if it changed.

Validation warnings stop capture. Capture does not stage, commit or push. Before you commit, examine labels and paths for personal information.

`noctalia-config capture --check` compares live preferences with the merged declaration. It reports changed sections without values. Exit 3 means drift. `nacre checkhealth` runs this comparison for managed preferences, including homes that use defaults alone.

## Deploy

```bash
nacre noctalia deploy --dry-run
nacre noctalia deploy
```

Deploy builds and activates the selected home. Then it verifies declared Noctalia values. This command does not converge Arch state. Nacre supplies the machine checkout as `--repo` and forwards input overrides.

Conflicting GUI overrides stop deployment. To replace owned overrides deliberately, stop the shell first:

```bash
systemctl --user stop noctalia.service
nacre noctalia deploy --replace-overrides
systemctl --user start noctalia.service
```

Replacement clears only conflicting declared keys. GUI values beside those keys stay. Replacement writes private recovery state before it changes overrides.

## Recovery

An interrupted replacement leaves receipts and backups under `~/.local/state/nix-config/noctalia-config/`. Keep them. Stop Noctalia, then run:

```bash
nacre noctalia deploy --recover
```

Recovery restores content only if the current state matches the recorded transition. Resolve concurrent edits manually.
