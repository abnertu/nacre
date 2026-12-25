# AGENTS Instructions

Nacre builds typed machine policy into a fixed Arch deployment with an embedded Home Manager generation. Keep real machines in separate flakes. Use `checks/fixtures` for this repository's machine outputs.

**Never read or print secrets or mutable application data.** Secrets include credentials, private keys, password stores, registration tokens and Noctalia keys. Keep secrets and mutable data out of Git, derivations, command arguments and unredacted logs. Use synthetic fixtures in tests.

## Git

- Write commits in [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/) format: `type(scope): summary`. Use the imperative.
- For a non-trivial change, write a commit body that explains why.
- git-cliff builds `CHANGELOG.md` from these messages, so operators read the summary.
- Mark a breaking change with `!` and a `BREAKING CHANGE:` footer.
- Author commits as the user alone, without `Co-Authored-By` or other co-author trailers.
- Commit validated work as the plan progresses.
- Before you push, squash related commits of one unit into one commit to keep the history clean.
- Keep unrelated changes in separate commits.
- Push only after the user approves that push.
- Update Flake Lock is the one exception. It commits as `github-actions[bot]` and pushes a tested update to `main` without approval.

## Tests

- Add a test to the repo only when it guards behavior that no existing test covers.
- The test must fail when that behavior breaks. Weigh this before you add each test.
- Behavior changes and repository contracts usually qualify. Value changes, package additions and documentation usually do not.
- A reproducible bug fix gets a regression test.
- Run throwaway tests freely to check your work.
- Keep throwaway tests out of the repo unless they meet the bar above.
- Tests exercise behavior through the real entry point. They use temporary roots, fake native commands or isolated VMs.
- Delete a test that does one of these:
  - Restates values copied from source: defaults, package lists, flags, recipe names or help text.
  - Searches source text instead of running it.
  - Compares a generated value with the expression that produced it.
  - Repeats the assertion of another test.

## CI

- Keep a CI check only when it catches a concrete failure that no existing check covers.
- Identify that failure before you add or keep the check.
- Apply the test rules to CI checks too.
- Run the repo's entry points against real inputs or isolated fixtures.
- Reject duplicate checks, source-text assertions, copied inventories and checks that only prove that a command or file exists.
- Name CI files in kebab-case by purpose, such as `deploy-production.yml`.
- Keep reserved host filenames, including `.gitlab-ci.yml`.
- Name workflows in Title Case, such as `Deploy Production`.
- Keep the repository name out of workflow names.
- Name the workflow that validates the whole repository by its action alone, such as `Validate`.
- Name job IDs in snake_case, such as `build_image`.
- Start each GitHub step name with a verb, such as `Install Dependencies` or `Run Tests`.
- Preserve proper nouns and code identifiers when applying case.
- Prefer a specific purpose, such as `deploy-production.yml`, over a vague name, such as `production.yml`.
- Omit redundant host or artifact words, as in `github-action-build.yml` and `build-workflow.yml`.
- Name each workflow, job and step by its target and action.
- Keep job display names unique within the repository.
- Update dispatch references, dependencies, release gates, required check contexts and badges together when renaming CI artifacts.
- Propagate command failures.
- Count a missing prerequisite or skipped required coverage as a failure.
- After you change these rules, audit the repo against them.
- Validate changes locally. Then verify the required CI on the pushed commit.
- Report each uncovered contract and each unavailable check.

## Docs

- Keep each doc concise and plain. Each sentence must carry information.
- Write English docs in US English, to the [ASD-STE100](https://www.asd-ste100.org/) writing rules:
  - An instruction has 20 words or fewer. A description has 25 words or fewer.
  - Give one instruction in each sentence.
  - Write instructions in the imperative and in the active voice.
  - Use one word for one meaning, and one meaning for one word.
- Review each sentence over these limits.
- Split it if it holds more than one instruction or fact.
- A list of items can stay in one sentence.
- Make a bullet list from more than five items.
- Read [CONTEXT.md](CONTEXT.md) before you change composition or move ownership. It holds the composition model and its boundary table.
- Read the relevant [operator guide](docs/) before you change a feature.
- [README.md](README.md) is the entry point for users.
- Write all documentation in English.
- For any future non-English documentation, first write an English draft to these rules.
- Translate that draft without changing sentence boundaries or terms for concepts.
- Keep commands, paths and code unchanged.
- Use the target language's natural word order.
- Write for an operator: state behavior, commands and limits.
- Leave out background, repetition and all that the code or `--help` already says.
- When public behavior changes, update the relevant guide.
- Keep agent constraints in this file and operator procedures in the feature guides.
- When you edit the presentation of release history or measured benchmark data, keep the data.

## Ownership

Assign one owner to each resource. Feature modules state requirements through platform-neutral options, and package inventories through `packageInventory`. The platform consumes the merged result.

- Register each feature once in `modules/default.nix`: its policy module, its per-account switches and its gated home parts.
- Home modules read the machine through `nacreConfig` and the account through `user`.
- Keep shared home infrastructure in `lib/home/`.

- Put shared options in `lib/configuration-options.nix`. Put feature options in the feature's `module.nix`.
- Express single-value rules as option types.
- Express cross-field rules as entries in `lib/configuration-assertions.nix`.
- Declare each derived value as a read-only internal option in the feature module that owns it. Homes and platforms read it from the configuration.
- Use a feature `interface.nix` only when the feature needs a separate validation evaluation, as AI does.
- Use `lib.mkDefault` for baselines. Ordinary user definitions override them. Never use import order for precedence.
- Keep registries explicit. Package and service inventories live in their owning Nix source.
- Declare each Arch adapter manifest as a `TypedDict` in `schema.py` or in the single-file adapter.
- Describe the native resources of a feature in Nix, and let `platforms/arch/engine/` converge them. Add a resource type to the engine before you write an adapter for one feature.
- Keep feature names out of the engine. Its input states results, never steps, conditions or commands.
- Validate manifest keys at the adapter entry point. The `adapter-manifests` check validates generated manifests to prevent drift between Nix and Python.
- Use pyright strict for production Python. Add `# pyright: standard` to each test file.
- Nix generates static, public policy.
- Python adapters and orchestration (`arch-switch`, `nacre`, `llama-prepare`, `hotspot-prepare`) do only safe live-state reconciliation, validation and recovery.
- Use Bash only for thin entry points: the deployment wrapper, home switch, the install script and the container test.
- Keep secrets, runtime receipts, registration tokens and mutable data outside derivations.
- Host state keeps the `nix-config` namespace, so existing machines need no migration. The namespace covers `/var/lib/nix-config`, `60-nix-config.conf` drop-ins, `# BEGIN nix-config` blocks and receipts.
- New persistent identifiers use the `nix-config` namespace too. `nacre` names only the project, its command and state without history.
- On Arch, human accounts exist before deployment. On NixOS, the platform declares them.
- Modules and machines own service accounts through `users.systemUsers` and `users.groups`. Service accounts get no home composition.
- Keep the Home Manager `stateVersion` fixed through routine updates.

## Deployment contracts

One configuration gives the same effect on Arch and NixOS. These rules apply on both platforms:

- Each deployment makes every resource that Nacre manages match the declaration, including removals.
- Packages converge only in `nacre upgrade system`. A routine switch stops while a declared package is missing. `nacre plan` lists pending removals.
- An optional module whose preparation never completed skips as `not ready`.
- A withdrawn resource returns to its state before Nacre.
- `nacre plan` lists each change before it happens.
- A withdrawal that would destroy something beyond recovery disables the resource or leaves management instead.
- Nacre leaves data, credentials and runtime state alone.
- `nacre uninstall` is the exit from Nacre on Arch. It withdraws everything as an empty declaration would, then drops Nacre's records. Day-to-day changes use declarations, never purge.
- Uninstall leaves no system generation to roll back to. So it keeps the package of an account's login shell and the `wheel` membership. It leaves the home as NixOS does when a Home Manager declaration goes away: the files stay, and `nacre` can deploy again.

- The deployment artifact embeds the exact Home Manager activation package.
- Complete Arch convergence before activating the embedded home generation. Never evaluate a home again at runtime.
- The two stages share no rollback transaction.
- Stop immediately on each of these core errors:
  - Invalid receipts.
  - Checksum drift.
  - Ownership conflicts.
  - Missing declared core hardware.
  - Command failures.
  - Runtime drift, including a readiness change after preflight.
- Preserve kernel gates, locks and pending markers.
- Leave unchanged files and healthy services untouched.
- Failure diagnostics keep stdout, stderr and partial timeout output, with secrets redacted.
- `--verbose` reaches Nix, Home Manager and privileged adapters.
- A withdrawn `environment.etc` entry removes the file that Nacre created, or restores the adopted original.
- A withdrawn authored unit stops, is disabled and goes away. A withdrawn packaged unit returns to its enabled and active state before Nacre.
- A removed extension runs its recorded purge phase when it opted in with `purge = true`. An extension without a purge phase only leaves management, because Nacre cannot revert machine code.
- Withdrawn group memberships, file capabilities, sysctl keys, kernel modules, the repository and the AI services return to their state before Nacre. `wheel` stays, because removing it can lock the operator out of sudo.
- A withdrawn service account is disabled and stays, so its UID is never reused. Withdrawn system groups stay. Nacre drops their records and their sysusers lines.
- `--update` builds each AUR package at its `aur.lock` commit. A declared AUR package without an entry stops the update.
- `aur.lock` moves only after an operator review or `--yes`.
- `--update` removes a withdrawn package that Nacre installed. A package that existed before Nacre stays. A package that another package needs stays as a dependency.
- A declared package that existed as a dependency is explicit while declared. Its withdrawal marks it as a dependency again.
- A resource group withdraws after all preflights and before packages and core change.
- Record the intent and each receipt record before its native change, and clear the intent after success. A crash in between then leaves a record that withdrawal can revert.
- A withdrawn file that changed since Nacre wrote it stops the deployment, so an operator edit is never lost. `nacre forget` leaves it unmanaged.
- `--uninstall` runs the withdrawal path and skips Home Manager. It removes the packages that Nacre installed. It keeps accounts, registrations and mutable data.
- Deployment does no directory backups or garbage collection. It saves only the originals of adopted files.
- Adopted originals can hold secrets. Never print, log or copy them outside `/var/lib/nix-config/arch/adopted/`.
- Keep backward compatibility out of the code. A host of an older version uninstalls with that version first.
- Verify the prepared AI source selector, build receipt, and each model identity and checksum before services converge.
- Prepared binaries and models live outside the store.
- llama-swap, llama-server and Caddy bind only to loopback.

## Desktop

- Use UWSM as the Hyprland entry point.
- Assign one startup owner to each application.
- Pass (`programs.password-store`) owns user credential storage.
- Some applications rewrite their settings. Declare settings read-only when changes are rare and deliberate, as with fcitx5.
- For settings changed through the GUI, such as Noctalia, keep a reviewed snapshot with capture. Let `nacre checkhealth` report drift.
- Never capture or commit automatically.
- Keep the bundled Hyprland source under its feature. Keep Neovim as a pinned flake input. Keep source worktrees outside managed runtime paths.
- For local worktrees, use `development.hyprlandPath` or `development.neovimPath`.

## Releases

Version releases with [Semantic Versioning 2.0.0](https://semver.org/). `VERSION` holds the version that `nacre --version` reports.

- In 0.x, a change that breaks configuration or CLI compatibility bumps the minor version.
- Before 1.0.0, write no migration guide and keep no compatibility. Release 1.0.0 when the declarative contracts are stable.
- From 1.0.0, each breaking change needs a migration guide in the docs.
- Mark its commit as breaking (`type(scope)!:` or a `BREAKING CHANGE:` footer). Then git-cliff flags it in the changelog.
- `just release X.Y.Z` writes `VERSION`, adds git-cliff notes to the top of `CHANGELOG.md`, commits and tags locally.
- A pushed tag publishes a GitHub release. Like each push, it needs the user's approval.

## Validation

Format changed Nix files with `nixfmt <files>`, never with `nix fmt`.
Run `just docs` after you change an option declaration, `nacre --help`, the package catalog or an inventory.
An option declaration covers its name, type, default, example and description.
`just check-fast` runs the `docs-reference` check, which fails while `docs/reference/` is stale.
Format changed shell files with `shfmt -w <files>`.
The shfmt options are in `.editorconfig`. For composition, adapter or test changes, run these from the repo root:

```bash
just check-fast
just check
just build
git diff --check
```

To verify a change against a real machine, build or plan from its machine flake. Use `nacre --override-input nacre path:<this checkout>`. Never commit that override.

These commands build without activation.

- For deployment or adapter changes, also run `just container-test` when podman is available. It deploys into a disposable container, never into the host.
- Deployment, preparation, registration, package installation and service operations change live state. Get the user's go-ahead before them.
- For documentation-only edits, run `nix build .#checks.x86_64-linux.source-lint` and `git diff --check`. The source lint checks relative links and anchors.
