# Backup and restore

The flake rebuilds configuration. Deployment creates no backups. Back up irreplaceable external state to encrypted media with its original owner and mode. Keep secrets outside Git and the Nix store.

## Required state

| State | Location | Loss consequence |
| --- | --- | --- |
| GPG private keys | `~/.gnupg/` | Password store and Git credentials cannot be decrypted |
| Password store | `~/.password-store/` | Stored passwords are lost |
| SSH keys | `~/.ssh/` | Keys must be replaced at every authorized service |
| Noctalia storage key and encrypted data | Key: `~/.local/share/noctalia/file-key-v1/master-key` | A newly generated key cannot decrypt old data |
| Hotspot connection | `/etc/NetworkManager/system-connections/` | Recreate it with `nacre hotspot prepare` and the old password |
| Sunshine credentials and pairing state | `~/.config/sunshine/credentials/` and `~/.config/sunshine/sunshine_state.json` | Set up Sunshine credentials and pair clients again |

Machine extensions can add required state. Follow each extension's backup procedures.

## Rebuildable state

| State | Location | Recovery cost |
| --- | --- | --- |
| Tailscale identity | `/var/lib/tailscale/` | Authenticate as a new node |
| AI binaries and models | Declared native install/model paths | Rebuild and download through `nacre ai prepare` |
| Tool sessions | Tool-owned login directories | Authenticate again |
| Input learning | `~/.local/share/fcitx5/` | Relearn phrases and order |

Before you reinstall, review uncaptured Noctalia preferences. [Capture](noctalia-config.md#capture) and commit the preferences that you want to keep. The Nix store, home generations and deployment pending markers are not restore inputs.

## Restore order

### From the Arch ISO

1. Start the installer with the machine repository and its committed revision. See [Install from the live ISO](install.md#install-from-the-live-iso).
2. Boot the new system. Sign in as the deployment user.
3. Set up private Git access if the repository requires it.
4. Run `nacre-continue` to fetch the checkout. Pause when it asks you to prepare external state.
5. Press `Ctrl+C` to return to the shell. Restore the required state with its original ownership and mode.
6. Run `nacre-continue`. Review the plan before you confirm the deployment.

Use the locked checkout to run commands from the enabled features' preparation guides before the first home activation.
For example, run this command to recreate a hotspot connection.

```bash
NACRE_NO_UPDATE_LOCK_FILE=1 nix run --no-update-lock-file "$HOME/.config/nacre#nacre" -- \
  --dir "$HOME/.config/nacre" hotspot prepare
```

If the installer reports a kernel change, reboot before you resume.
If the selected revision needs a lock update, commit a valid lock on a separate checkout before you reinstall.

### From an installed system

1. Install Arch and recreate the login account in `wheel`.
2. Run the install script with `NACRE_REPO`, as [Restore an existing machine](install.md#restore-an-existing-machine) shows. Answer no when it asks to apply the plan. For a new machine, use [installation](install.md).
3. Restore required external state with its original metadata, including extension-owned state.
4. Review `nacre plan`, then run `nacre upgrade system`.
5. Prepare AI and any machine extensions that need a separate setup step.
