# Record the terminal demo

Use the current machine flake on Arch Linux.
Build `nacre` from this checkout, then run from the repository root:

```bash
nix shell --inputs-from . nixpkgs#vhs -c python3 docs/assets/demo/record.py \
  --machine /path/to/machine-flake --command /path/to/bin/nacre
```

[VHS](https://github.com/charmbracelet/vhs) types the commands of [demo.tape](demo.tape) in a headless terminal.
The tape runs `nacre --version`, `nacre status` and `nacre build` against that machine flake.
Build does not activate the deployment.
The machine's Babu preflight reads service credentials, so this recording excludes `nacre plan`.

A hidden setup wraps each typed `nacre` in the [filter](redact.py).
Each command runs in a pseudo-terminal, so it keeps its native colors.
The filter receives stdout and stderr together and removes personal identifiers.
It keeps only the final state of a line that a progress bar overwrites.
The filter covers account names, hostnames, home paths, email addresses, endpoints and private addresses.
Review other identifying information manually.
Unsupported controls, invalid text and oversized output make the command fail.

The tape types only the hidden setup, `clear` and `nacre` commands. The recorder refuses other typed text.
The recorder replaces `docs/assets/demo.gif` only when these conditions are true:

- Each typed `nacre` command recorded exactly one status, and each status is 0.
- The rendered frames contain no account name, hostname, home path or machine path.

A warm build before the recording keeps the visible build short.
Temporary files are removed on exit.

Inspect the beginning, middle and end frames before committing the GIF.
Check complete output, personal identifiers, duration and looping.
Never run recording automatically.
