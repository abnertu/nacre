# Record the demo

[record.py](record.py) records both README GIFs in one disposable rootless Podman container.
It never deploys to the host, and it needs no sudo.

| GIF | Tape | Story |
| --- | --- | --- |
| `docs/assets/demo.gif` | [demo.tape](demo.tape) | Show the declaration and the status. Build, plan, switch and plan again. Probe the file and the service. |
| `docs/assets/demo-withdraw.gif` | [demo-withdraw.tape](demo-withdraw.tape) | Revert the declaration commit, plan, switch, probe both and plan again. |

## Record

The host needs rootless Podman, Git, `script` from util-linux and Nix.
[VHS](https://github.com/charmbracelet/vhs) and ffmpeg come from the nixpkgs revision that `flake.lock` pins.

1. Commit the recorder, the tapes and `machine/`. Push the commit to `main`.
2. Run the recorder from the repository root:

   ```bash
   nix shell --inputs-from . nixpkgs#vhs nixpkgs#ffmpeg -c python3 docs/assets/demo/record.py
   ```

3. Inspect the first, the middle and the last frame of each GIF.
4. Commit both GIFs. Write `Recorded from commit <sha>.` in the commit body, with the commit that the recorder printed.

Never run the recorder automatically.

| Option | Effect |
| --- | --- |
| `--out DIR` | Also copy the GIFs, the transcript and the status file to `DIR`. |
| `--rehearse` | Record a commit that is not on `origin/main` into `--out`. Publish nothing. |

## What a run does

1. It stops unless the worktree is clean and `HEAD` is an ancestor of `origin/main`.
2. It builds the base image `localhost/nacre-demo-base` when that image is absent.
3. It starts the container `nacre-demo-run` from the base, with this repository mounted read-only.
4. It runs the hidden setup.
5. It runs each tape in VHS. ffmpeg reduces `demo.gif` to 8 frames each second and `demo-withdraw.gif` to 5.
   Each GIF keeps the colors of the VHS frames in one palette of 256 colors.
6. It removes the container.
7. It runs the gates. Then it replaces both GIFs, or none.

The base image holds the account `demo`, the prerequisites of [install.sh](../../../scripts/install.sh) and a warm Nix store.
Its packages come from the Arch Linux Archive of two days ago, so the recorded snapshot never downgrades a package.
The image and the `nacre-demo-pacman` volume stay after a run. Remove them to start from the stock image again:

```bash
podman rmi localhost/nacre-demo-base
podman volume rm nacre-demo-pacman
```

The hidden setup does these steps as `demo` on host `demo`:

1. It builds the `nacre` of the recorded commit and creates the checkout with `nacre install --checkout-only --role minimal`.
2. It commits [machine/container.nix](machine/container.nix), which turns off the features that a container cannot serve.
3. It runs `nacre upgrade system`, which installs the base packages and deploys the plain machine.
4. It runs `nacre plan`, which downloads the package databases that a first plan needs.
5. It commits [machine/demo.nix](machine/demo.nix) and its import in one commit.

So the camera sees the build and the deployment of the `demo.nix` generation only. Its dependencies are in the warm store.

## Limits of the container

A container has no kernel of its own. These parts stand in for one, as in the [container test](../../development.md):

- A placeholder `/boot/initramfs-linux.img`, which `nacre install` needs to accept the host.
- An empty module directory for the running kernel, which the kernel gate needs.

`container.nix` turns the kernel features off, so no recorded command reports kernel or initramfs state.
The first `nacre upgrade system` reports the kernel and runs for minutes. So it stays in the hidden setup.

## Gates

Each tape starts a new shell. Its first, hidden line enters the container under `script`.
One transcript and one status file on the host cover both tapes. A gate that fails publishes nothing.

- **Tapes.** The hidden entry line comes first. Each visible typed line is a command of the story in `record.py`.
- **Clean trees.** The machine checkout has no uncommitted change before and after each tape.
- **Statuses.** Each command ended with its expected status. Only the two probes of the withdrawn file and service fail.
- **Story.** The transcript holds each command with its expected output. Each plan lists exactly its expected change lines.
- **Identifiers.** The transcript, without terminal controls, holds none of the patterns below.
- **Budgets.** Each GIF is 1200x600 and within its duration and size limit.

The identifier gate searches for these patterns, with the account and the hostname of the maintainer:

- `-dirty`
- `/home/<account>` and `C:\Users\<account>`
- `<account>@` and `@<hostname>`
- An email address other than `git@<host>`

It has no exception list.
