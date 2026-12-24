# Feature capabilities against the fixture: what each feature contributes to
# the Arch deployment and the home, including AI skills and the AI module.
{
  lib,
  pkgs,
  inputs,
}:
let
  llamaSwap = import ../modules/ai/llama-swap.nix { inherit inputs pkgs; };
  skillSets = {
    upstream = {
      source = ./fixtures/skills/upstream;
      skills.sample-upstream = "skills/sample-upstream";
    };
    personal = {
      source = ./fixtures/skills/personal;
      skills.sample-personal = "skills/sample-personal";
    };
  };
  aiDefaults = {
    skills.sets = skillSets;
    llama = {
      enable = true;
      model = {
        name = "qwen4-35b-a3b-ud-iq2-s";
        device = "ROCm0";
        contextSize = 4096;
      };
    };
  };
  ai =
    raw:
    import ../modules/ai {
      inherit lib;
      config = import ../modules/ai/interface.nix {
        inherit lib;
        raw = lib.recursiveUpdate aiDefaults raw;
      };
      skillSources = inputs // {
        gh = pkgs.gh.src;
      };
    };
  evaluate =
    extra:
    import ../lib/eval-configuration.nix {
      inherit lib inputs;
      modules = [
        ./fixtures/configuration.nix
        extra
      ];
    };
  # The Arch contributions with the deployment user's feature groups.
  archFor =
    extra:
    let
      inherit (evaluate extra) config;
    in
    config.arch // { inherit (config.deployment) groups; };
  virtualization = raw: archFor { virtualization = raw; };
  validConfig = module: (builtins.tryEval (evaluate module).checked).success;
  validAi =
    raw:
    (builtins.tryEval (
      builtins.deepSeq (import ../modules/ai/interface.nix {
        inherit lib;
        raw = lib.recursiveUpdate aiDefaults raw;
      }) true
    )).success;
  codexProfile = ai { enable = true; };
  codexProfileOff = ai {
    enable = true;
    codex.localProfile.enable = false;
  };
  codexOff = ai {
    enable = true;
    codex.enable = false;
  };
  llamaOff = ai {
    enable = true;
    llama.enable = false;
  };
  selectedCodexProfile = ai {
    enable = true;
    llama.model.name = "qwen3.5-4b-q4-k-m";
    llama.models."qwen3.5-4b-q4-k-m" = {
      enable = true;
      contextSize = 4096;
    };
    llama.models."qwen3.5-9b-q4-k-m" = {
      enable = true;
      contextSize = 16384;
    };
    llama.profiles.default.model = "qwen3.5-9b-q4-k-m";
  };
  codexProfileText =
    name: codex:
    pkgs.writeText "${name}.toml" codex.homeModule.home.file.".codex/llama-cpp.config.toml".text;
  # Codex of nixpkgs loads the profile under --strict-config and must request
  # the port and the model that the module declares.
  codexProbe =
    name: codex:
    let
      inherit (codex) artifacts;
    in
    lib.escapeShellArgs [
      "python"
      "${../modules/ai/tests/codex_profile.py}"
      "${pkgs.codex}/bin/codex"
      (toString artifacts.server.port)
      artifacts.models.${artifacts.profiles.default.model}.id
      (codexProfileText name codex)
    ];
  selectedModelsRaw = {
    llama.model.batchSize = 128;
    llama.models."qwen4-35b-a3b-ud-iq2-s" = {
      enable = true;
      vramEstimateMiB = 6144;
      batchSize = 384;
      microBatchSize = 96;
      threads = 3;
      threadsBatch = 5;
    };
    llama.models."qwen3.5-4b-q4-k-m" = {
      enable = true;
      vramEstimateMiB = 4096;
    };
    llama.models."qwen2.5-coder-1.5b-q8-0" = {
      enable = true;
      vramEstimateMiB = 2048;
      contextSize = 4096;
    };
    llama.vramLimitsMiB."drm/0000:03:00.0/vram" = 173;
    llama.profiles.instruct.temperature = 0.42;
    llama.concurrentModels = true;
    llama.maxLoadedModels = 3;
    llama.memoryBudgetMiB = 12288;
    llama.profiles.coding = {
      model = "qwen2.5-coder-1.5b-q8-0";
      temperature = 0.0;
    };
  };
  selectedModels = ai selectedModelsRaw;
  selectedModelsConfig = import ../modules/ai/interface.nix {
    inherit lib;
    raw = lib.recursiveUpdate aiDefaults selectedModelsRaw;
  };
  selectedModelsArch = import ../platforms/arch/ai {
    inherit lib pkgs llamaSwap;
    config = selectedModelsConfig;
    inherit (selectedModels) artifacts;
    tailscale = false;
  };
  exclusiveModelsRaw = {
    llama.models."qwen4-35b-a3b-ud-iq2-s" = {
      enable = true;
      vramEstimateMiB = 173;
    };
    llama.models."qwen2.5-coder-1.5b-q8-0" = {
      enable = true;
      vramEstimateMiB = 181;
    };
    llama.memoryBudgetMiB = 200;
    llama.profiles.thinking-general.model = "qwen2.5-coder-1.5b-q8-0";
  };
  exclusiveModels = ai exclusiveModelsRaw;
  exclusiveModelsConfig = import ../modules/ai/interface.nix {
    inherit lib;
    raw = lib.recursiveUpdate aiDefaults exclusiveModelsRaw;
  };
  exclusiveModelsArch = import ../platforms/arch/ai {
    inherit lib pkgs llamaSwap;
    config = exclusiveModelsConfig;
    inherit (exclusiveModels) artifacts;
    tailscale = false;
  };
  preserveOverride = ai {
    llama.models."qwen4-35b-a3b-ud-iq2-s" = {
      enable = true;
      preserveThinking = true;
    };
    llama.profiles.coding.preserveThinking = false;
  };
  # A machine declares a split model that the inventory does not hold.
  declaredArtifact = {
    id = "synthetic:Q4";
    repository = "example/synthetic-GGUF";
    revision = lib.fixedWidthString 40 "a" "";
    files = {
      "Q4/synthetic-00001-of-00002.gguf" = lib.fixedWidthString 64 "b" "";
      "Q4/synthetic-00002-of-00002.gguf" = lib.fixedWidthString 64 "c" "";
    };
  };
  declaredRaw = {
    llama.artifacts.synthetic = declaredArtifact;
    llama.model.name = "synthetic";
    llama.idleUnloadSeconds = 1;
    llama.hostCacheMiB = 173;
    llama.model.mtpDraftTokens = 3;
  };
  declared = ai declaredRaw;
  declaredArch = import ../platforms/arch/ai {
    inherit lib pkgs llamaSwap;
    config = import ../modules/ai/interface.nix {
      inherit lib;
      raw = lib.recursiveUpdate aiDefaults declaredRaw;
    };
    inherit (declared) artifacts;
    tailscale = false;
  };
  declaredPrepare = import ../modules/ai/package.nix {
    inherit lib pkgs;
    inherit (declared) artifacts;
  };
  validArtifact = change: validAi (lib.recursiveUpdate declaredRaw change);
  disabled = ai { enable = false; };
  baseline = archFor { };
  v = virtualization {
    enable = true;
    kvm.gui.enable = false;
  };
  gui = virtualization {
    enable = true;
    kvm.gui.enable = true;
  };
  fixtures = import ./lib.nix { inherit inputs lib; };
  home = fixtures.home [ ] "fixture";
  homeDisabled = fixtures.home [ { programs.ai.enable = false; } ] "fixture";
  skillRegistry = import ../modules/ai/skills.nix {
    inherit lib;
    sets = skillSets;
  };
  unknownSkillSelection = builtins.tryEval (skillRegistry.resolve "not-registered");
  missingSkillRegistry = import ../modules/ai/skills.nix {
    inherit lib;
    sets.upstream = skillSets.upstream // {
      skills.absent = "skills/absent";
    };
  };
  missingSkillSource = builtins.tryEval (builtins.deepSeq missingSkillRegistry.selected true);
  duplicateSkillRegistry = import ../modules/ai/skills.nix {
    inherit lib;
    sets = skillSets // {
      copy = skillSets.upstream;
    };
  };
  duplicateSkill = builtins.tryEval (builtins.deepSeq duplicateSkillRegistry.selected true);
  agentSkillsOnly = ai {
    enable = true;
    skills.claude.enable = false;
  };
  claudeSkillsOnly = ai {
    enable = true;
    skills.agents.enable = false;
  };
  skillsDisabledWithoutSources = import ../modules/ai {
    inherit lib;
    config = import ../modules/ai/interface.nix {
      inherit lib;
      raw = lib.recursiveUpdate aiDefaults {
        enable = true;
        skills.agents.enable = false;
        skills.claude.enable = false;
        codex.localProfile.enable = false;
      };
    };
  };
  upstreamSkill = "sample-upstream";
  skillSetFiles = raw: (ai ({ enable = true; } // raw)).homeModule.home.file;
  allSkillSets = skillSetFiles { };
  ghSkillsOff = skillSetFiles { skills.builtins.gh.enable = false; };
  customGh = {
    skills.sets = lib.mkForce { gh = skillSets.personal; };
  };
  conflictingGhSet = builtins.tryEval (builtins.deepSeq (skillSetFiles customGh) true);
  customGhFiles = skillSetFiles (lib.recursiveUpdate customGh { skills.builtins.gh.enable = false; });
  upstreamOnly = skillSetFiles { skills.sets = lib.mkForce { inherit (skillSets) upstream; }; };
in
assert import ./skills.nix { inherit lib inputs; };
assert allSkillSets ? ".agents/skills/gh-skill" && allSkillSets ? ".claude/skills/sample-personal";
assert !(ghSkillsOff ? ".agents/skills/gh") && ghSkillsOff ? ".agents/skills/sample-personal";
assert !(upstreamOnly ? ".claude/skills/sample-personal") && upstreamOnly ? ".claude/skills/gh";
assert !duplicateSkill.success;
assert !conflictingGhSet.success;
assert customGhFiles ? ".agents/skills/sample-personal" && !(customGhFiles ? ".agents/skills/gh");
assert disabled.homeModule.home.file == { };
assert !(home.config.home.file ? ".codex/config.toml");
assert !unknownSkillSelection.success;
assert !missingSkillSource.success;
assert agentSkillsOnly.homeModule.home.file ? ".agents/skills/${upstreamSkill}";
assert !(agentSkillsOnly.homeModule.home.file ? ".claude/skills/${upstreamSkill}");
assert claudeSkillsOnly.homeModule.home.file ? ".claude/skills/${upstreamSkill}";
assert !(claudeSkillsOnly.homeModule.home.file ? ".agents/skills/${upstreamSkill}");
assert skillsDisabledWithoutSources.homeModule.home.file == { };
assert !(codexProfileOff.homeModule.home.file ? ".codex/llama-cpp.config.toml");
assert !(codexOff.homeModule.home.file ? ".codex/llama-cpp.config.toml");
assert !(llamaOff.homeModule.home.file ? ".codex/llama-cpp.config.toml");
assert
  (ai {
    enable = true;
    skills.agents.enable = false;
    skills.claude.enable = false;
    codex.localProfile.enable = false;
  }).homeModule.home.file == { };
assert !(builtins.elem "kvm" (virtualization { enable = false; }).groups);
assert builtins.elem "kvm" v.groups;
assert !(builtins.elem "libvirtd.socket" v.systemUnits);
assert builtins.elem "libvirtd.socket" gui.systemUnits && builtins.elem "kvm" gui.groups;
assert lib.all
  (
    raw:
    let
      disabledGui = virtualization raw;
    in
    !(builtins.elem "libvirtd.socket" disabledGui.systemUnits)
  )
  [
    {
      enable = false;
      kvm.gui.enable = true;
    }
    {
      enable = true;
      kvm.enable = false;
      kvm.gui.enable = true;
    }
    {
      enable = true;
      kvm.gui.enable = false;
    }
  ];
assert
  let
    noKvm = virtualization {
      enable = true;
      kvm.enable = false;
    };
  in
  !(builtins.elem "kvm" noKvm.groups);
assert lib.all (module: !(validConfig module)) [
  { virtualization.kvm.gui.enable = "true"; }
  { virtualization.kvm.gui.enabel = true; }
  { virtualization.kvm.enabel = true; }
  { virtualization.enable = "true"; }
  { virtualization.typo = true; }
];
assert !(validAi { enable = "true"; }) && !(validAi { typo = true; });
assert !(validAi { codex.enabel = true; });
assert !(validAi { codex.localProfile.enable = "true"; });
assert !(validAi { claude.enabel = true; });
assert !(validAi { llama.proxy.httpsPort = 0; });
assert !(validAi { llama.vramLimitsMiB.invalid = 173; });
assert !(validAi { llama.model.microBatchSize = 4096; });
assert !(validAi { llama.model.name = "unknown"; });
assert !(validAi { llama.models.unknown.enable = true; });
assert !(validAi { llama.profiles.coding.model = "unknown"; });
assert validArtifact { };
assert validArtifact {
  llama.artifacts.copy = declaredArtifact // {
    id = "other";
  };
  llama.models.synthetic.enable = true;
  llama.models.copy.enable = true;
  llama.profiles.coding.model = "synthetic";
};
assert lib.all (change: !(validArtifact change)) [
  { llama.model.device = null; }
  {
    llama.artifacts.copy = declaredArtifact;
    llama.models.synthetic.enable = true;
    llama.models.copy.enable = true;
  }
  {
    llama.artifacts.copy = declaredArtifact // {
      id = "${declaredArtifact.id}:coding";
    };
    llama.models.synthetic.enable = true;
    llama.models.copy.enable = true;
    llama.profiles.coding.model = "synthetic";
  }
  { llama.artifacts.synthetic.revision = "main"; }
  { llama.artifacts.synthetic.repository = "example"; }
  { llama.artifacts.synthetic.files."Q4/extra.gguf" = "main"; }
  { llama.artifacts.synthetic.files."/extra.gguf" = lib.fixedWidthString 64 "b" ""; }
  { llama.artifacts.synthetic.files."Q4/../../extra.gguf" = lib.fixedWidthString 64 "b" ""; }
  { llama.artifacts.synthetic.file = "absent.gguf"; }
  { llama.artifacts."../../synthetic" = declaredArtifact; }
  { llama.artifacts."a/b" = declaredArtifact; }
  { llama.artifacts."qwen3.5-4b-q4-k-m" = declaredArtifact; }
];
assert
  !(validAi {
    llama.models."qwen3.5-4b-q4-k-m" = {
      enable = true;
      vramEstimateMiB = 4096;
    };
    llama.models."qwen4-35b-a3b-ud-iq2-s" = {
      enable = true;
      vramEstimateMiB = 6144;
    };
    llama.models."qwen2.5-coder-1.5b-q8-0" = {
      enable = true;
      vramEstimateMiB = 2048;
    };
    llama.concurrentModels = true;
    llama.maxLoadedModels = 2;
  });
assert
  !(validAi {
    llama.models."qwen3.5-4b-q4-k-m" = {
      enable = true;
      vramEstimateMiB = 4096;
    };
    llama.models."qwen2.5-coder-1.5b-q8-0" = {
      enable = true;
      vramEstimateMiB = 2048;
    };
    llama.concurrentModels = true;
    llama.maxLoadedModels = 2;
    llama.memoryBudgetMiB = 6143;
    llama.model.name = "qwen3.5-4b-q4-k-m";
  });
assert
  !(validAi {
    llama.models."qwen3.5-4b-q4-k-m".enable = true;
    llama.models."qwen2.5-coder-1.5b-q8-0".enable = true;
    llama.concurrentModels = true;
    llama.maxLoadedModels = 2;
  });
assert
  !(validAi {
    llama.models."qwen3.5-4b-q4-k-m" = {
      enable = true;
      vramEstimateMiB = 4096;
    };
    llama.models."qwen2.5-coder-1.5b-q8-0".enable = true;
    llama.concurrentModels = true;
    llama.maxLoadedModels = 2;
    llama.memoryBudgetMiB = 6144;
    llama.model.name = "qwen3.5-4b-q4-k-m";
  });
assert validAi {
  llama.models."qwen4-35b-a3b-ud-iq2-s" = {
    enable = true;
    preserveThinking = true;
  };
  llama.profiles.coding.enableThinking = true;
};
assert validAi {
  llama.models."qwen4-35b-a3b-ud-iq2-s" = {
    enable = true;
    preserveThinking = true;
  };
  llama.profiles.coding = {
    enableThinking = true;
    preserveThinking = false;
  };
};
assert validAi {
  llama.models."qwen4-35b-a3b-ud-iq2-s" = {
    enable = true;
    enableThinking = true;
    preserveThinking = true;
  };
};
assert
  !(validAi {
    llama.models."qwen3.5-4b-q4-k-m" = {
      enable = true;
      batchSize = 128;
    };
    llama.model.name = "qwen3.5-4b-q4-k-m";
  });
assert
  !(validAi {
    llama.concurrentModels = false;
    llama.maxLoadedModels = 2;
  });
assert !(validAi { llama.source.revision = "main"; });
assert
  !(validAi (
    lib.recursiveUpdate exclusiveModelsRaw {
      llama.memoryBudgetMiB = 180;
    }
  ));
assert
  !(validAi {
    llama.model.name = "qwen3.5-9b-q4-k-m";
    llama.profiles.invalid = {
      enableThinking = true;
      preserveThinking = true;
    };
  });
assert selectedModels.artifacts.concurrentModels;
assert preserveOverride.artifacts.profiles.coding.artifacts.enableThinking == true;
assert preserveOverride.artifacts.profiles.coding.artifacts.preserveThinking == false;
# Prepared llama.cpp binaries and Caddy stay outside the declared inventory.
assert !(builtins.elem "llama-cpp" baseline.pacman) && !(builtins.elem "caddy" baseline.pacman);
assert
  lib.filterAttrs (name: _: lib.hasPrefix ".agents/skills/" name) homeDisabled.config.home.file
  == { };
pkgs.runCommand "capabilities-check" { nativeBuildInputs = [ pkgs.python3 ]; } ''
  python ${../platforms/arch/ai/tests/test_generated.py} \
    ${selectedModelsArch.manifest} ${llamaSwap}/bin/llama-swap \
    ${../modules/ai/tests/test_router.py} \
    ${pkgs.writeText "routing-expectations.json" (
      builtins.toJSON {
        baselineId = selectedModels.artifacts.models."qwen4-35b-a3b-ud-iq2-s".id;
        batch = selectedModelsRaw.llama.models."qwen4-35b-a3b-ud-iq2-s".batchSize;
        microBatch = selectedModelsRaw.llama.models."qwen4-35b-a3b-ud-iq2-s".microBatchSize;
        concurrent = selectedModelsRaw.llama.concurrentModels;
        exclusiveManifest = exclusiveModelsArch.manifest;
        declaredManifest = declaredArch.manifest;
        declaredPrepare = "${declaredPrepare}/share/llama-prepare/config.json";
        exclusiveDefaultId = exclusiveModels.artifacts.models."qwen4-35b-a3b-ud-iq2-s".id;
        exclusiveTargetId = exclusiveModels.artifacts.models."qwen2.5-coder-1.5b-q8-0".id;
      }
    )}
  ${codexProbe "codex-default" codexProfile}
  ${codexProbe "codex-selected" selectedCodexProfile}
  ${codexProbe "codex-declared" declared}
  touch $out
''
