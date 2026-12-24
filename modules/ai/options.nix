# Typed AI tool, model, profile, preparation and skill-set policy.
{ lib }:
let
  inventory = import ./artifacts.nix;
  # An enable option that defaults to true.
  enabledByDefault =
    description:
    lib.mkEnableOption description
    // {
      default = true;
    };
  port = lib.types.ints.between 1 65535;
  optionalPositive = lib.types.nullOr lib.types.ints.positive;
  # The shared fields; `from` names where a null field takes its value.
  runtimeOptions = from: {
    device = lib.mkOption {
      type = lib.types.nullOr (lib.types.strMatching "(ROCm|Vulkan)[0-9]+");
      default = null;
      description = "llama.cpp device, such as Vulkan0 or ROCm0. Null inherits ${from}.";
    };
    contextSize = lib.mkOption {
      type = optionalPositive;
      default = null;
      description = "Context length in tokens. Null inherits ${from}.";
    };
    fit = lib.mkOption {
      type = lib.types.nullOr lib.types.bool;
      default = null;
      description = "Whether llama.cpp fits offload and context to free memory. False keeps the fixed values.";
    };
    fitTarget = lib.mkOption {
      type = optionalPositive;
      default = null;
      description = "Free memory, in MiB, that fitting leaves on the device. Null inherits ${from}.";
    };
    gpuLayers = lib.mkOption {
      type = lib.types.nullOr (lib.types.ints.between 0 100000);
      default = null;
      description = "Layers offloaded to the GPU. Null inherits ${from}.";
    };
    cpuMoeLayers = lib.mkOption {
      type = lib.types.nullOr (lib.types.ints.between 0 100000);
      default = null;
      description = "Mixture-of-experts layers kept on the CPU. Null inherits ${from}.";
    };
    mtpDraftTokens = lib.mkOption {
      type = lib.types.nullOr lib.types.ints.unsigned;
      default = null;
      description = "Tokens to draft at each step with the multi-token prediction layers of the model file. 0 turns drafting off. Null inherits ${from}.";
    };
    cacheTypeK = lib.mkOption {
      type = lib.types.nullOr (
        lib.types.enum [
          "f16"
          "q8_0"
          "q4_0"
        ]
      );
      default = null;
      description = "KV cache type of the keys. Null inherits ${from}.";
    };
    cacheTypeV = lib.mkOption {
      type = lib.types.nullOr (
        lib.types.enum [
          "f16"
          "q8_0"
          "q4_0"
        ]
      );
      default = null;
      description = "KV cache type of the values. Null inherits ${from}.";
    };
    batchSize = lib.mkOption {
      type = optionalPositive;
      default = null;
      description = "Logical batch size for prompt processing. Null inherits ${from}.";
    };
    microBatchSize = lib.mkOption {
      type = optionalPositive;
      default = null;
      description = "Physical micro-batch size. Null inherits ${from}.";
    };
    parallel = lib.mkOption {
      type = optionalPositive;
      default = null;
      description = "Concurrent request slots of the backend. Null inherits ${from}.";
    };
    threads = lib.mkOption {
      type = optionalPositive;
      default = null;
      description = "CPU threads for generation. Null inherits ${from}.";
    };
    threadsBatch = lib.mkOption {
      type = optionalPositive;
      default = null;
      description = "CPU threads for prompt processing. Null inherits ${from}.";
    };
  };
  samplingOptions = from: {
    reasoningEffort = lib.mkOption {
      type = lib.types.nullOr (
        lib.types.enum [
          "minimal"
          "low"
          "medium"
          "high"
          "xhigh"
        ]
      );
      default = null;
      description = "Reasoning effort sent to the chat template. Null inherits ${from}.";
    };
    enableThinking = lib.mkOption {
      type = lib.types.nullOr lib.types.bool;
      default = null;
      description = "Whether the model starts new reasoning. Null inherits ${from}.";
    };
    preserveThinking = lib.mkOption {
      type = lib.types.nullOr lib.types.bool;
      default = null;
      description = "Whether earlier-turn reasoning stays in the prompt, where the template supports it. Null inherits ${from}.";
    };
    temperature = lib.mkOption {
      type = lib.types.nullOr lib.types.float;
      default = null;
      description = "Sampling temperature. Null inherits ${from}.";
    };
    topP = lib.mkOption {
      type = lib.types.nullOr lib.types.float;
      default = null;
      description = "Nucleus sampling probability. Null inherits ${from}.";
    };
    topK = lib.mkOption {
      type = lib.types.nullOr (lib.types.ints.between 0 100000);
      default = null;
      description = "Top-k sampling limit. Null inherits ${from}.";
    };
    minP = lib.mkOption {
      type = lib.types.nullOr lib.types.float;
      default = null;
      description = "Minimum token probability relative to the best token. Null inherits ${from}.";
    };
    presencePenalty = lib.mkOption {
      type = lib.types.nullOr lib.types.float;
      default = null;
      description = "Penalty for tokens already present. Null inherits ${from}.";
    };
    repetitionPenalty = lib.mkOption {
      type = lib.types.nullOr lib.types.float;
      default = null;
      description = "Penalty for repeated tokens. Null inherits ${from}.";
    };
  };
in
{
  enable = enabledByDefault "the AI tools";
  codex = {
    enable = enabledByDefault "Codex";
    localProfile.enable = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Whether Nacre manages a Codex profile for the selected local llama.cpp model.";
    };
  };
  skills = {
    enable = enabledByDefault "managed agent skills";
    agents.enable = enabledByDefault "the selected agent skills in ~/.agents/skills";
    claude.enable = enabledByDefault "the selected agent skills in ~/.claude/skills";
    builtins = {
      mattpocock.enable = enabledByDefault "the built-in Matt Pocock skill bundle";
      obsidian.enable = enabledByDefault "the built-in Obsidian skill bundle";
      vercel.enable = enabledByDefault "the built-in Vercel skill bundle";
      abnertu.enable = enabledByDefault "the built-in abnertu skill bundle";
      gh.enable = enabledByDefault "the gh and gh-skill skills from the packaged GitHub CLI source";
    };
    exclude = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ ];
      example = [ "loop-me" ];
      description = "Skill names omitted from both targets. Nacre ignores unmatched names, including names from disabled bundles.";
    };
    sets = lib.mkOption {
      type = lib.types.attrsOf (
        lib.types.submodule {
          options = {
            enable = enabledByDefault "this custom agent skill set";
            source = lib.mkOption {
              type = lib.types.path;
              description = "Source tree of the set, such as a flake input.";
            };
            skills = lib.mkOption {
              type = lib.types.attrsOf (lib.types.strMatching "[^/].*");
              example = {
                tdd = "skills/engineering/tdd";
              };
              description = "Skills of the set: each name and its directory inside the source, which holds a SKILL.md.";
            };
          };
        }
      );
      default = { };
      example = lib.literalExpression ''
        {
          personal = {
            source = inputs.personal-skills;
            skills.my-skill = "skills/my-skill";
          };
        }
      '';
      description = "Agent skill sets of this machine, keyed by set name. Each skill name may appear in one set.";
    };
  };
  claude = {
    enable = enabledByDefault "Claude Code";
  };
  # Graphical: installed only with the desktop.
  claudeDesktop.enable = enabledByDefault "Claude Desktop";
  llama = {
    enable = lib.mkEnableOption "llama.cpp on a local GPU";
    maxLoadedModels = lib.mkOption {
      type = lib.types.ints.positive;
      default = 1;
      description = "Largest number of model backends resident at once. It must be 1 unless `concurrentModels` is set.";
    };
    memoryBudgetMiB = lib.mkOption {
      type = lib.types.nullOr lib.types.ints.positive;
      default = null;
      description = ''
        Device memory, in MiB, for the selected models. Each selected model must declare `vramEstimateMiB`.
        Concurrent models count the sum of their estimates. Swapping models count the largest estimate.
        Evaluation checks the budget. It is not a runtime limit.
      '';
    };
    vramLimitsMiB = lib.mkOption {
      type = lib.types.addCheck (lib.types.attrsOf lib.types.ints.positive) (
        limits:
        lib.all (
          region: builtins.match "drm/[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\\.[0-7]/vram[0-9]*" region != null
        ) (builtins.attrNames limits)
      );
      default = { };
      description = "`dmem.max` limit, in MiB, of each device memory region, for the router and all model backends together. An empty set enforces no limit.";
    };
    idleUnloadSeconds = lib.mkOption {
      type = lib.types.ints.unsigned;
      default = 0;
      example = 900;
      description = "Idle time after which the router stops a model backend and frees its memory. The next request loads the model again. 0 keeps the backend.";
    };
    hostCacheMiB = lib.mkOption {
      type = lib.types.ints.unsigned;
      default = 0;
      example = 4096;
      description = "Host memory, in MiB, that each backend can use to keep the processed prompts of other conversations. 0 turns the cache off.";
    };
    concurrentModels = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Whether selected models stay resident together, up to maxLoadedModels, instead of swapping on demand.";
    };
    artifacts = lib.mkOption {
      type =
        let
          paths = builtins.match "[A-Za-z0-9_-][A-Za-z0-9._-]*(/[A-Za-z0-9_-][A-Za-z0-9._-]*)*";
          files = lib.types.addCheck (lib.types.attrsOf (lib.types.strMatching "[0-9a-f]{64}")) (
            value: value != { } && lib.all (path: paths path != null) (builtins.attrNames value)
          );
        in
        lib.types.attrsOf (
          lib.types.submodule (
            { name, config, ... }:
            {
              options = {
                # The name of the model directory, so it must be one path component.
                name = lib.mkOption {
                  type = lib.types.strMatching "[A-Za-z0-9][A-Za-z0-9._-]*";
                  default = name;
                  readOnly = true;
                  internal = true;
                  description = "Name of the artifact.";
                };
                id = lib.mkOption {
                  type = lib.types.strMatching "[A-Za-z0-9][A-Za-z0-9._:-]*";
                  default = name;
                  defaultText = lib.literalExpression "name";
                  description = "Model ID that the API serves.";
                };
                repository = lib.mkOption {
                  type = lib.types.strMatching "[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*";
                  example = "unsloth/Qwen3.5-4B-GGUF";
                  description = "Hugging Face repository of the files.";
                };
                revision = lib.mkOption {
                  type = lib.types.strMatching "[0-9a-f]{40}";
                  description = "Full commit of the repository.";
                };
                files = lib.mkOption {
                  type = files;
                  example = lib.literalExpression ''
                    { "Qwen3.5-4B-Q4_K_M.gguf" = "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"; }
                  '';
                  description = "Every GGUF file of the model: its path in the repository and its SHA-256 checksum.";
                };
                file = lib.mkOption {
                  type = lib.types.enum (builtins.attrNames config.files);
                  default = builtins.head (builtins.attrNames config.files);
                  defaultText = lib.literalExpression "the first name of files";
                  description = "File that llama.cpp loads. For a split model, this is the first part.";
                };
                chatTemplateFile = lib.mkOption {
                  type = lib.types.nullOr lib.types.path;
                  default = null;
                  description = "Chat template that replaces the template of the model file.";
                };
                preserveThinkingSupported = lib.mkOption {
                  type = lib.types.bool;
                  default = false;
                  description = "Whether the chat template can keep the reasoning of earlier turns.";
                };
              };
            }
          )
        );
      default = { };
      description = ''
        Models of this machine, in addition to the inventory of Nacre. Preparation stores the files in
        `/var/lib/llama/models/<name>/`. Select a model with `llama.model.name` or `llama.models.<name>`,
        which also hold its runtime settings.
      '';
    };
    models = lib.mkOption {
      type = lib.types.attrsOf (
        lib.types.submodule (
          { name, ... }: {
            options = {
              enable = lib.mkOption {
                type = lib.types.bool;
                default = name == inventory.defaultModel;
                defaultText = lib.literalExpression "name == defaultModel";
                description = "Whether this model is selected, so that preparation fetches it and the router serves it.";
              };
              vramEstimateMiB = lib.mkOption {
                type = lib.types.nullOr lib.types.ints.positive;
                default = null;
                description = "Planned device memory of this model, in MiB, checked against memoryBudgetMiB.";
              };
            }
            // runtimeOptions "the `llama.model` value for the default model, else the inventory value"
            // {
              device = (runtimeOptions "").device // {
                description = "llama.cpp device, such as Vulkan0 or ROCm0. Null inherits `llama.model.device`, else the inventory value.";
              };
            }
            // samplingOptions "the `llama.model` value for the default model, else the inventory value";
          }
        )
      );
      default = { };
      description = ''
        Per-model settings, keyed by the name of an inventory model or of an entry in `llama.artifacts`. A field overrides `llama.model` for the default model.
      '';
    };
    model = {
      name = lib.mkOption {
        type = lib.types.str;
        default = inventory.defaultModel;
        defaultText = lib.literalExpression "defaultModel";
        description = ''
          The default model, which the `llama.model` fields configure. It is an inventory model or an entry in `llama.artifacts`.
          Without an inherited value, llama.cpp uses its own default.
          A set `llama.model.device` also applies to the other selected models.
        '';
      };
    }
    // runtimeOptions "the inventory value of the model"
    // samplingOptions "the inventory value of the model";
    profiles = lib.mkOption {
      type = lib.types.attrsOf (
        lib.types.submodule {
          options = {
            model = lib.mkOption {
              type = lib.types.nullOr lib.types.str;
              default = null;
              description = "Selected model that this profile runs on. Null uses the default model.";
            };

          }
          // samplingOptions "the value of the target model";
        }
      );
      default = { };
      description = "Named sampling profiles that share a model's backend and change only sampling and thinking.";
    };
    proxy = {
      enable = enabledByDefault "the Caddy and Tailscale Serve proxy for llama.cpp";
      httpsPort = lib.mkOption {
        type = port;
        default = 443;
        description = "Tailnet HTTPS port that Tailscale Serve exposes for the proxy.";
      };
    };
  };
}
