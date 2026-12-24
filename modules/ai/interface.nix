# Evaluate raw AI settings into the typed AI configuration, filling profile
# presets from the model inventory.
{
  lib,
  raw ? { },
}:
let
  result =
    (lib.evalModules {
      modules = [
        { options = import ./options.nix { inherit lib; }; }
        (
          { config, ... }:
          let
            defaults = presets.${config.llama.model.name}.profilePresets or { };
            names = lib.unique (builtins.attrNames defaults ++ builtins.attrNames (raw.llama.profiles or { }));
            fields = lib.unique (
              lib.concatMap builtins.attrNames (
                lib.concatMap (model: builtins.attrValues (model.profilePresets or { })) (
                  builtins.attrValues presets
                )
              )
            );
          in
          {
            llama.profiles = lib.genAttrs names (
              name:
              lib.genAttrs fields (
                field:
                lib.mkDefault (
                  let
                    target = config.llama.profiles.${name}.model;
                    selected = if target == null then config.llama.model.name else target;
                  in
                  presets.${selected}.profilePresets.${name}.${field} or null
                )
              )
            );
          }
        )
        raw
      ];
    }).config;
  # Only inventory models have presets. A machine declares its own profiles.
  presets = (import ./artifacts.nix).models;
  known = import ./inventory.nix {
    inherit lib;
    inherit (result) llama;
  };
  inventory = known.models;
  usedNames = lib.unique (
    [ effectiveDefaultModel ]
    ++ resolvedModels.configuredNames
    ++ lib.filter (name: name != null) (
      map (profile: profile.model) (builtins.attrValues result.llama.profiles)
    )
  );
  # Every name that the router serves: a model ID, or an ID with a profile.
  servedNames =
    map (model: model.id) effectiveModels
    ++ lib.mapAttrsToList (
      name: profile:
      "${
        resolvedModels.models.${if profile.model == null then effectiveDefaultModel else profile.model}.id
      }:${name}"
    ) (removeAttrs result.llama.profiles [ "default" ]);
  unknownNames = lib.filter (name: !(builtins.hasAttr name inventory)) usedNames;
  resolvedModels = import ./resolved-models.nix {
    inherit lib;
    inherit (result) llama;
  };
  selectedModelNames = resolvedModels.selectedNames;
  effectiveModels = builtins.attrValues resolvedModels.models;
  effectiveDefaultModel = result.llama.model.name;
in
assert lib.assertMsg (known.duplicates == [ ])
  "programs.ai.llama.artifacts must not reuse an inventory model name: ${lib.concatStringsSep ", " known.duplicates}";
assert lib.assertMsg (unknownNames == [ ])
  "unknown llama.cpp model: ${lib.concatStringsSep ", " unknownNames}; declare it in programs.ai.llama.artifacts or select one of ${lib.concatStringsSep ", " (builtins.attrNames inventory)}";
assert lib.assertMsg (
  result.llama.model.microBatchSize == null
  || result.llama.model.batchSize == null
  || result.llama.model.microBatchSize <= result.llama.model.batchSize
) "llama.cpp micro-batch size must not exceed batch size";
assert lib.assertMsg
  (
    let
      selectedCount = builtins.length selectedModelNames;
    in
    selectedCount > 0
    && builtins.elem result.llama.model.name selectedModelNames
    && (
      if result.llama.concurrentModels then
        selectedCount <= result.llama.maxLoadedModels
      else
        result.llama.maxLoadedModels == 1
    )
    && lib.all (
      profile:
      builtins.elem (
        if profile.model == null then effectiveDefaultModel else profile.model
      ) selectedModelNames
    ) (builtins.attrValues result.llama.profiles)
  )
  "llama.cpp selections must not be empty; profiles must target selected models; maxLoadedModels must match the concurrency policy";
assert lib.assertMsg (lib.allUnique servedNames)
  "llama.cpp model IDs and profile names must be unique: ${lib.concatStringsSep ", " servedNames}";
assert lib.assertMsg (
  !result.llama.enable || lib.all (model: model ? device) effectiveModels
) "each selected llama.cpp model needs a device; set programs.ai.llama.model.device";
assert lib.assertMsg (lib.all (
  model: model.microBatchSize <= model.batchSize
) effectiveModels) "llama.cpp effective model micro-batch size must not exceed batch size";
assert lib.assertMsg (
  result.llama.memoryBudgetMiB == null
  || (
    lib.all (model: model ? vramEstimateMiB) effectiveModels
    && lib.all (model: model.vramEstimateMiB != null) effectiveModels
    &&
      lib.foldl' (
        total: model:
        if result.llama.concurrentModels then
          total + model.vramEstimateMiB
        else
          lib.max total model.vramEstimateMiB
      ) 0 effectiveModels <= result.llama.memoryBudgetMiB
  )
) "llama.cpp selected model VRAM estimates must be declared and fit within memoryBudgetMiB";
assert lib.assertMsg (
  lib.all (
    name:
    let
      model = resolvedModels.models.${name};
    in
    model.preserveThinking or null != true || inventory.${name}.preserveThinkingSupported
  ) selectedModelNames
  && lib.all (
    profile:
    let
      name = if profile.model == null then effectiveDefaultModel else profile.model;
    in
    profile.preserveThinking != true || inventory.${name}.preserveThinkingSupported
  ) (builtins.attrValues result.llama.profiles)
) "llama.cpp reasoning preservation requires a supporting model template";
builtins.deepSeq result result
