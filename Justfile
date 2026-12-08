set shell := ["bash", "-euo", "pipefail", "-c"]

# List the available project commands.
default:
    @just --list

# Build every flake check, one Nix process for each check group and VM check.
# Validate also evaluates every flake output; see docs/development.md.
check:
    #!/usr/bin/env bash
    set -euo pipefail
    source {{ quote(justfile_directory() + "/lib/cli/nix.sh") }}
    flake={{ quote(justfile_directory()) }}
    groups=$(nix eval --no-update-lock-file --json "$flake#lib.checkGroups")
    # One line for each batch: the other checks, the package checks, then each VM check.
    # A missing or empty group fails, as in Validate.
    lines=$(python3 -c 'import json, sys
    groups = json.load(sys.stdin)
    empty = [name for name in ("other", "package", "vm") if not groups.get(name)]
    if empty:
        sys.exit("empty check groups: " + ", ".join(empty))
    for batch in [groups["other"], groups["package"], *([name] for name in groups["vm"])]:
        print(" ".join(batch))' <<<"$groups")
    mapfile -t batches <<<"$lines"
    failed=()
    for batch in "${batches[@]}"; do
      read -ra names <<<"$batch"
      printf '==> %s\n' "$batch" >&2
      nix_run build --no-update-lock-file --no-link --keep-going \
        "${names[@]/#/$flake#checks.x86_64-linux.}" || failed+=("$batch")
    done
    if ((${#failed[@]})); then
      printf 'failed: %s\n' "${failed[@]}" >&2
      exit 1
    fi

# Check formatting and stable interfaces without building the full home.
check-fast:
    #!/usr/bin/env bash
    set -euo pipefail
    source {{ quote(justfile_directory() + "/lib/cli/nix.sh") }}
    nix_exec build --no-link \
      .#checks.x86_64-linux.source-format \
      .#checks.x86_64-linux.source-lint \
      .#checks.x86_64-linux.python-types \
      .#checks.x86_64-linux.system-settings-interface \
      .#checks.x86_64-linux.docs-reference

# Evaluate the machine policy that the installer writes for each probe.
check-install:
    python3 {{ quote(justfile_directory() + "/scripts/tests/test_install_probes.py") }} --repo {{ quote(justfile_directory()) }}

# Lint and load the Hyprland configuration; needs Hyprland and the Lua tools.
check-hyprland:
    just --justfile {{ quote(justfile_directory() + "/modules/hyprland/justfile") }} check

# Build the patched Noctalia package with makepkg in an Arch container.
check-noctalia ccache=(env("XDG_CACHE_HOME", env("HOME") + "/.cache") + "/nacre/ccache"):
    python3 {{ quote(justfile_directory() + "/scripts/build_patched_noctalia.py") }} --repo {{ quote(justfile_directory()) }} --ccache {{ quote(ccache) }}

# Lock the fixture's AUR packages at the AUR head, with the checkout's own nacre.
aur-lock:
    NACRE_AUR_LOCK={{ quote(justfile_directory() + "/checks/fixtures/aur.lock") }} nix run {{ quote(justfile_directory()) }}#nacre -- --dir {{ quote(justfile_directory()) }} upgrade aur --yes

# Regenerate the references under docs/reference.
docs:
    #!/usr/bin/env bash
    set -euo pipefail
    out=$(nix build --no-link --print-out-paths .#docs)
    mkdir -p docs/reference
    install -m 644 "$out"/reference/*.md docs/reference/

# Build a deployment without activation.
build deployment="deployment":
    #!/usr/bin/env bash
    set -euo pipefail
    source {{ quote(justfile_directory() + "/lib/cli/nix.sh") }}
    nix_exec build --no-link {{ quote(".#" + deployment) }}

# Deploy the container-test configuration into a rootless podman Arch container.
container-test *options:
    {{ quote(justfile_directory() + "/scripts/container-test.sh") }} {{ options }}

# Boot the pinned Arch ISO and exercise both installer paths in disposable VMs.
iso-test *options:
    python3 {{ quote(justfile_directory() + "/scripts/tests/test_iso_vm.py") }} --repo {{ quote(justfile_directory()) }} {{ options }}

# Prepare a release commit and tag locally; pushing stays a separate step.
release version:
    #!/usr/bin/env bash
    set -euo pipefail
    version={{ quote(version) }}
    [[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { printf 'usage: just release X.Y.Z\n' >&2; exit 2; }
    git diff --quiet && git diff --cached --quiet || { printf 'commit or stash changes first\n' >&2; exit 1; }
    printf '%s\n' "$version" >VERSION
    notes=$(nix run nixpkgs#git-cliff -- --unreleased --tag "v$version" --strip all)
    { head -n 2 CHANGELOG.md; printf '%s\n\n' "$notes"; tail -n +3 CHANGELOG.md; } >CHANGELOG.md.new
    mv CHANGELOG.md.new CHANGELOG.md
    git add VERSION CHANGELOG.md
    git commit -qm "chore(release): v$version"
    git tag -a "v$version" -m "Nacre $version"
    printf 'Tagged v%s. Push with: git push origin main "v%s"\n' "$version" "$version"
