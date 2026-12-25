# Local AI

Nacre serves declared GGUF models through pinned native llama.cpp and llama-swap. Nix generates routing, Caddy and systemd policy. Before convergence, the Arch adapter validates prepared artifacts, ownership and service readiness. Binaries and models stay at declared native paths outside the store.

```text
Tailnet HTTPS → Tailscale Serve → loopback Caddy → loopback llama-swap → loopback llama-server
```

Caddy exposes only `/health` and `/v1/*` through the tailnet route. The AI module declares model identities, profiles, runtime versions and checksums.

## Selecting models

`programs.ai.llama.model.name` selects the default. An empty `llama.models` uses single-model mode. An explicit selection must enable each referenced model, also the default:

```nix
programs.ai.llama = {
  model = {
    name = "qwen3.5-4b-q4-k-m";
    device = "Vulkan0";
  };
  concurrentModels = true;
  maxLoadedModels = 2;
  memoryBudgetMiB = 10240;
  models = {
    "qwen3.5-4b-q4-k-m" = {
      enable = true;
      contextSize = 16384;
      fit = false;
      gpuLayers = 99;
      vramEstimateMiB = 6144;
    };
    "qwen2.5-coder-3b-q4-k-m" = {
      enable = true;
      contextSize = 4096;
      vramEstimateMiB = 3072;
    };
  };
};
```

- Declare the device for your machine. Each model controls device, context, cache, batch, slots and offload. Per-model settings override `llama.model` settings for the default model.
- `mtpDraftTokens` drafts tokens with the multi-token prediction layers of a model file. The default of 0 turns drafting off.
- `threads` and `threadsBatch` set generation and prompt-processing CPU threads. Unset values inherit the inventory value of the model.
- Backends use Jinja templates and disable context shifting.
- Profiles share a backend process and change sampling and thinking only.
- The target model supplies each profile's defaults. Explicit profile fields override those defaults individually.
- `enableThinking` controls new reasoning. `preserveThinking` retains earlier reasoning where the model template supports it.
- These controls are independent. The managed Qwen3.5 template does not support earlier-turn preservation.
- Evaluation rejects unknown fields, unselected profile targets, invalid batches and unsupported reasoning preservation.
- Concurrent selection cannot exceed `maxLoadedModels`. Backends load on demand and stay resident. Without concurrency, the limit is 1, and models swap on demand.
- `idleUnloadSeconds` stops a backend after that idle time and frees its memory. The next request loads the model again. The default of 0 keeps the backend.
- `hostCacheMiB` keeps processed prompts of other conversations in host memory. The default of 0 turns this cache off.
- Preparation covers the selection. Deselection removes no artifacts.

`memoryBudgetMiB` needs a `vramEstimateMiB` for each selected model.
Concurrent models use the sum of their estimates.
Exclusive models use the largest estimate because they swap on demand.
These are planning estimates, not allocation limits.
Fixed offload, context and batch with `fit = false` prevent fitting that depends on load order.
Measure peak prompt processing with headroom for the desktop and Sunshine.
After runtime or model changes, measure again.

Set `vramLimitsMiB` to enforce kernel limits for the router and all its backends:

```nix
programs.ai.llama.vramLimitsMiB = {
  "drm/0000:03:00.0/vram" = 10239;
  "drm/0000:12:00.0/vram" = 1;
};
```

Use the region names reported by your driver.
This example divides a total 10 GiB budget between two GPU regions.
The startup guard enables `dmem` in the service's ancestors and verifies each `dmem.max` limit before starting inference.
A missing controller, missing region, existing allocation, or failed readback prevents startup.
The limits cover all aliases and backend children together.
The desktop stays outside the service cgroup.
Drivers can move allocations to host memory when VRAM is exhausted.
Qualify fixed offload and context settings separately to avoid that slowdown.

### Declaring a model

Declare a GGUF model that the inventory does not hold. Then select it by its name:

```nix
programs.ai.llama = {
  artifacts.my-model = {
    id = "My-Model:Q4";
    repository = "example/My-Model-GGUF";
    revision = "0123456789abcdef0123456789abcdef01234567";
    files = {
      "Q4/My-Model-00001-of-00002.gguf" = "<SHA-256>";
      "Q4/My-Model-00002-of-00002.gguf" = "<SHA-256>";
    };
  };
  model = {
    name = "my-model";
    device = "Vulkan0";
  };
};
```

- `files` lists each GGUF file with its path in the repository. llama.cpp loads the first name, unless `file` names another one.
- Preparation stores the files in `/var/lib/llama/models/my-model/`.
- Runtime and sampling settings start from the common defaults. Set them in `llama.model` or `llama.models.my-model`.
- A declared name must differ from each inventory name. The model IDs and their profile aliases must be unique.

### The default model

The default is `qwen4-35b-a3b-ud-iq2-s`, a 2-bit quant of Qwen4 35B A3B.

- It needs a GPU with 16 GiB. Its defaults use about 13.8 GiB of device memory, with all layers on the GPU.
- Its second file is an 11 GiB lookup table. llama.cpp reads the table from disk on demand, so keep the models on an SSD.
- The defaults use a 48K context, microbatch 256 and eight CPU threads.
- `mtpDraftTokens = 2` drafts tokens with the prediction layers of the model file. Set 0 to save about 0.6 GiB. The value works only for a model file that has these layers.
- The default alias uses the general-thinking recipe.

Measure these fixed settings on your hardware before deployment.
Query `/v1/models` for exact API IDs.

## Agent tools

With `programs.ai.enable`, the AI module installs these AUR packages, each with its own switch:

| Package | Option |
| --- | --- |
| Claude Code (`claude-code`) | `programs.ai.claude.enable` |
| Claude Desktop (`claude-desktop`, only with the desktop) | `programs.ai.claudeDesktop.enable` |
| Codex (`openai-codex-bin`) | `programs.ai.codex.enable` |

Install newly declared native tools with `nacre upgrade system`.

## Agent skills

Nacre supplies these built-in skill bundles from locked sources:

| Bundle | Source |
| --- | --- |
| `mattpocock` | `mattpocock/skills` |
| `obsidian` | `kepano/obsidian-skills` |
| `vercel` | `vercel-labs/skills` (`find-skills`) |
| `abnertu` | `abnertu/skills` |
| `gh` | Packaged GitHub CLI source (`gh` and `gh-skill`) |

Each bundle contains an explicit selection; upstream additions are not selected automatically.
The development profile installs `gh`.
Skills require no llama.cpp preparation or activation downloads.

`programs.ai.enable` and `programs.ai.skills.enable` control all managed skills.
Home Manager projects the same selection into these targets:

| Target | Additional switches |
| --- | --- |
| `~/.agents/skills` | `programs.ai.skills.agents.enable` |
| `~/.claude/skills` | `programs.ai.claude.enable` and `programs.ai.skills.claude.enable` |

Setting `programs.ai.skills.enable = false` preserves other AI configuration, including the local Codex profile.
Choose one installation source for each skill.
Otherwise, managed links and marketplace plugins discover it twice.

Disable a bundle or exclude individual skills:

```nix
programs.ai.skills = {
  builtins.obsidian.enable = false;
  exclude = [ "loop-me" ];
};
```

Each bundle uses `programs.ai.skills.builtins.<bundle>.enable`.
Exclusions apply to both targets and include custom sets.
Unmatched exclusion names are ignored, including names from disabled bundles.

Declare additional sets in the machine flake:

```nix
{
  inputs.nacre.url = "github:abnertu/nacre";
  inputs.personal-skills = {
    url = "github:your-org/your-skills";
    flake = false;
  };

  outputs =
    { nacre, personal-skills, ... }:
    nacre.lib.mkFlake {
      modules = [
        ./configuration.nix
        {
          programs.ai.skills.sets.personal = {
            source = personal-skills;
            skills.my-skill = "skills/my-skill";
          };
        }
      ];
    };
}
```

Set `programs.ai.skills.sets.<set>.enable = false` to disable one.
Only selected skill directories need a `SKILL.md` file.
Disabled sets and excluded skills do not resolve their directories.
Each enabled set owns its key, and each skill name belongs to one enabled set.
Evaluation rejects ownership conflicts before applying exclusions.

Restored defaults can conflict with custom sets from earlier Nacre versions.
Remove redundant custom sets and their machine-owned source inputs.
Alternatively, disable the corresponding built-in bundles before retaining custom replacements.
Conflicts include equal set keys and duplicate skill names under different keys.
Exclusions do not resolve these conflicts.

Review upstream changes before updating sources.
Update Nacre's built-in sources in the Nacre checkout:

```bash
nix flake update matt-pocock-skills obsidian-skills vercel-skills abnertu-skills
```

Machine flakes adopt those versions through their locked Nacre input.
Update machine-owned custom sources in the machine flake:

```bash
nix flake update personal-skills
nacre plan
```

Review and commit lock changes before deployment.
Revert the lock change to restore earlier sources.
`nacre upgrade system` does not advance skill inputs.
Managed links are read-only and use no Skills CLI lockfile.
Do not run a skill updater against managed links.

### Develop the abnertu skills in place

To edit the `abnertu` skills without a deployment, set a local checkout of `abnertu/skills`:

```nix
users.users.alice.development.skillsPath = "/home/alice/src/skills";
```

- Each selected skill of the `abnertu` bundle links to its directory in the checkout, in `~/.agents/skills` and `~/.claude/skills`. Other bundles keep their locked sources.
- An edit in the checkout takes effect at once.
- Activation stops when a linked skill has no `SKILL.md` in the checkout.
- A new or renamed skill still needs an inventory entry and a lock update in Nacre.
- These links are the exception to the updater rule above. An updater writes into the checkout. Review and commit its changes there.
- The option links nothing when AI, skills or the `abnertu` bundle is off.
- It links no excluded skill.
- It links nothing when a custom set replaces the bundle.

Set it to `null` to restore the locked source.

## Codex local profile

When AI, Codex and llama.cpp are enabled, Home Manager generates `~/.codex/llama-cpp.config.toml`. It uses the default model identity and context:

- Provider `llama_cpp` (Responses API at `http://127.0.0.1:11434/v1`), with web search off.
- Auto-compaction at 75% of the selected context.
- Codex multi-agent tools off. The pinned llama.cpp Responses bridge supports only function tools.

From the default Codex home, select the generated profile with `codex --profile llama-cpp`. Home Manager does not project the managed profile into a custom `CODEX_HOME`. To disable it, set `programs.ai.codex.localProfile.enable = false`. Other Codex preferences and credentials stay unmanaged.

The managed Qwen3.5 template preserves multiple system/developer messages in order. The bundled GGUF template rejects that input with HTTP 500 (`System message must be at the beginning`). A client can show a generic overload message.

## FIM completion

For fill-in-the-middle completion, send raw prefix/suffix tokens to `/v1/completions`:

```bash
curl --fail http://127.0.0.1:11434/v1/completions \
  -H 'Content-Type: application/json' \
  --data '{"model":"Qwen2.5-Coder-3B-Q4_K_M.gguf","prompt":"<|fim_prefix|>def add(a, b):\n    <|fim_suffix|>\n\nassert add(2, 3) == 5\n<|fim_middle|>","max_tokens":64,"temperature":0,"stop":["<|fim_pad|>","<|endoftext|>","<|im_end|>"]}'
```

Specify stop tokens for the selected model. When the prefix is ambiguous, add a language or filename hint, such as `# Nix expression`.

## Benchmarks

Benchmark tools use the real GPU outside deployment and CI. Stage candidates in scratch space and verify SHA-256. For isolated measurements, stop the router if necessary. Restore it after the measurement. Keep the managed configuration, the receipts and the prepared selector.

Find the sysfs path of the discrete GPU. Do not assume `card0`:

```bash
for device in /sys/class/drm/card[0-9]/device; do
  test ! -f "$device/mem_info_vram_total" || {
    printf '%s\n' "$device"
    cat "$device/mem_info_vram_total" "$device/mem_info_vram_used"
  }
done
python modules/ai/benchmark.py \
  --model /path/to/verified-model.gguf \
  --binary-prefix /opt/llama-cpp-opencode/current \
  --device-path /sys/class/drm/card1/device \
  --devices ROCm0,Vulkan0 --batches 2048 --ubatches 64,512 \
  --caches q8_0,q4_0 --threads 8 --gpu-layers 99 \
  --min-free-mib 4096 --output /var/tmp/ai-bench.json
```

The benchmark repeats PP512, PP4096 and TG128. It records runtime version, model checksum, parameters, diagnostics and sampled peak VRAM. `--depths 8192` adds generation after a longer prefix. `--cpu-moe-layers 24,28,32` compares CPU expert placement. An empty matrix fails.

Use `--prompt-tokens 128,512 --generation-tokens 32 --repetitions 1` for a short placement screen.
Confirm promising placements with longer prefixes and repetitions.

The headroom monitor stops benchmark-owned process groups. Polling can miss brief allocations. Aggregate GPU counters include desktop use.

For a kernel device-memory limit, supply an empty delegated cgroup:

```bash
python modules/ai/benchmark.py \
  --model /path/to/verified-model.gguf \
  --binary-prefix /opt/llama-cpp-opencode/current \
  --device-path /sys/class/drm/card1/device --devices Vulkan0 \
  --cpu-moe-layers 24,28 --ubatches 128 --caches q8_0 \
  --cgroup /sys/fs/cgroup/path/to/experiment \
  --dmem-region drm/0000:03:00.0/vram --max-vram-mib 10240 \
  --min-free-mib 0 --min-host-available-mib 4096 --reject-vram-spill \
  --output /var/tmp/ai-bench-limited.json
```

The command sets `dmem.max` before launching children and rejects populated groups. It disables group swap when that controller exists. It records available host memory and group memory counters. It records lifetime VRAM peaks when `dmem.peak` exists. Sampled group peaks are lower bounds. Counter failures stop the run. The command does not create or delegate cgroups.

Verify driver accounting and enforcement with disposable allocations before loading weights. Keep the desktop outside the experiment group. `--min-free-mib` controls aggregate free space; it does not set the model allocation limit. Benchmark children inherit only PATH, locale, runtime-directory and device-selector variables. Their library path uses the selected prefix.

The monitor deduplicates DRM clients across group processes and descriptors. It records requested VRAM, resident VRAM, and resident GTT separately. `--reject-vram-spill` stops a run when requested VRAM becomes nonresident. These sampled counters can miss short migrations.

```bash
python modules/ai/probe.py --base-url http://127.0.0.1:11434 \
  --model MODEL_ID --thinking-model MODEL_ID:thinking-coding \
  --output /var/tmp/ai-chat.json
python modules/ai/probe.py --base-url http://127.0.0.1:11434 \
  --model COMPLETION_ID --mode fim --output /var/tmp/ai-fim.json
```

The probe compares thinking modes and repeated synthetic prefixes. It records these items separately: first SSE event, reasoning, visible answer, failures and partial output. Empty-context TG128 does not predict long-context generation. See [measured results](ai-benchmarks.md) of the default model and of earlier experiments.

## Preparation

```bash
nacre ai prepare          # build and verify every declared artifact
nacre ai prepare build    # only the pinned llama.cpp
nacre ai prepare model    # only download and fully verify the declared models
```

- `build` builds the declared runtime and patches with native C++, ROCm and Vulkan tools. It installs them into a versioned directory and atomically selects that directory through `current`.
- `model` stages models by identity. It fully verifies SHA-256 before atomic publication and records a root-owned receipt.
- Routine deployment compares that identity and metadata. It does not hash the GGUF again.
- Resolve an unknown staging state, a selector mismatch or a checksum mismatch manually.
- Downloads use `hf download --local-dir`. To resume matching staged downloads, run `nacre ai prepare model` again. It verifies them before publication.

## Deploying and checking

```bash
nacre switch
curl --fail http://127.0.0.1:11434/v1/models
curl --fail http://127.0.0.1:11435/v1/models
sudo tailscale serve status --json
systemctl status llama-swap.service caddy.service
```

Before a build selector exists, deployment reports AI as unprepared and does not touch it. Each extension that requires AI is skipped too.

After preparation, these conditions stop a deployment:

- A missing or changed build or model, or an invalid receipt.
- A Caddyfile that is not empty and that neither Nacre nor the `caddy` package wrote.
- Another Tailscale Serve configuration.
- A service that fails or that does not answer.

Nacre owns `llama-swap.service` and, while the proxy is on, `caddy.service`. To change Caddy, declare a drop-in for `caddy.service`.

### Withdrawal

When you disable AI, or only its proxy, the next deployment withdraws what Nacre set:

- The Tailscale Serve route and the Caddy site go away.
- The Caddyfile returns to its content before Nacre.
- Caddy stops when Nacre started it.
- Without AI, llama-swap stops, and its unit and configuration go away.

Uninstall withdraws the same way. Prepared binaries, models and their receipts stay.

The receipt `/var/lib/nix-config/arch/receipts/group-ai.json` records these resources. To leave one unmanaged, run `nacre forget` with its record:

```bash
nacre forget ai:file:caddy/Caddyfile
nacre forget ai:unit:caddy.service
nacre forget ai:serve:443
```
