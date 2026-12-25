# Arch realization of the AI module: the resource group of llama-swap, Caddy
# and Tailscale Serve, and the prepared assets that it needs. Without llama.cpp
# the group is empty, so the engine withdraws what an earlier one left.
{
  lib,
  pkgs,
  config,
  artifacts,
  llamaSwap,
  tailscale,
}:
let
  paths = import ./paths.nix;
  inherit (import ./scope.nix { inherit config tailscale; }) llama proxy;
  etcName = lib.removePrefix "/etc/";
  modelProfiles =
    modelName:
    let
      matching = lib.filterAttrs (_: profile: profile.model == modelName) artifacts.profiles;
    in
    matching
    // lib.optionalAttrs (!(builtins.hasAttr "default" matching)) {
      default = {
        model = modelName;
        artifacts = artifacts.models.${modelName};
      };
    };
  profileAlias =
    name: profile:
    if name == "default" then profile.artifacts.id else "${profile.artifacts.id}:${name}";
  chatTemplateKwargs =
    profile:
    lib.filterAttrs (_: value: value != null) {
      reasoning_effort = profile.artifacts.reasoningEffort or null;
      enable_thinking = profile.artifacts.enableThinking or null;
      preserve_thinking = profile.artifacts.preserveThinking or null;
    };
  requestParams =
    profile:
    {
      temperature = profile.artifacts.temperature;
      top_p = profile.artifacts.topP;
      top_k = profile.artifacts.topK;
      min_p = profile.artifacts.minP;
      presence_penalty = profile.artifacts.presencePenalty;
      repetition_penalty = profile.artifacts.repetitionPenalty;
    }
    // lib.optionalAttrs (chatTemplateKwargs profile != { }) {
      chat_template_kwargs = chatTemplateKwargs profile;
    };
  switcherModels = lib.mapAttrs' (
    modelName: model:
    let
      profiles = modelProfiles modelName;
      runtimeModel = model // profiles.default.artifacts;
      aliases = lib.filter (alias: alias != model.id) (lib.mapAttrsToList profileAlias profiles);
      paramsById = lib.mapAttrs' (
        name: profile: lib.nameValuePair (profileAlias name profile) (requestParams profile)
      ) profiles;
      command = lib.concatStringsSep " " (
        [
          "${artifacts.source.installPrefix}/current/bin/llama-server"
          "--model ${lib.escapeShellArg runtimeModel.path}"
          "--host ${artifacts.server.host}"
          "--port \${PORT}"
          "--no-webui"
          "--jinja"
          "--no-context-shift"
          "--cache-ram ${toString config.llama.hostCacheMiB}"
          "--ctx-size ${toString runtimeModel.contextSize}"
          "--fit ${if runtimeModel.fit or true then "on" else "off"}"
          "--fit-target ${toString runtimeModel.fitTarget}"
          "--flash-attn on"
          "--cache-type-k ${runtimeModel.cacheTypeK}"
          "--cache-type-v ${runtimeModel.cacheTypeV}"
          "--batch-size ${toString runtimeModel.batchSize}"
          "--ubatch-size ${toString runtimeModel.microBatchSize}"
          "--parallel ${toString runtimeModel.parallel}"
          "--device ${runtimeModel.device}"
        ]
        ++ lib.optional (
          runtimeModel.chatTemplateFile or null != null
        ) "--chat-template-file ${lib.escapeShellArg "${runtimeModel.chatTemplateFile}"}"
        ++ lib.optional (
          runtimeModel.gpuLayers or null != null
        ) "--n-gpu-layers ${toString runtimeModel.gpuLayers}"
        ++ lib.optional (
          runtimeModel.cpuMoeLayers or null != null
        ) "--n-cpu-moe ${toString runtimeModel.cpuMoeLayers}"
        ++ lib.optional (
          runtimeModel.mtpDraftTokens > 0
        ) "--spec-type draft-mtp --spec-draft-n-max ${toString runtimeModel.mtpDraftTokens}"
        ++ lib.optional (runtimeModel.threads or null != null) "--threads ${toString runtimeModel.threads}"
        ++ lib.optional (
          runtimeModel.threadsBatch or null != null
        ) "--threads-batch ${toString runtimeModel.threadsBatch}"
      );
    in
    lib.nameValuePair model.id {
      cmd = command;
      proxy = "http://${artifacts.server.host}:\${PORT}";
      checkEndpoint = "/health";
      inherit aliases;
      filters.setParamsByID = paramsById;
    }
  ) artifacts.models;
  switcher = {
    startPort = artifacts.server.port + 1000;
    includeAliasesInList = true;
    globalTTL = config.llama.idleUnloadSeconds;
    groups.default = {
      swap = !(artifacts.concurrentModels or false);
      exclusive = !(artifacts.concurrentModels or false);
      persistent = artifacts.concurrentModels or false;
      members = map (model: model.id) (builtins.attrValues artifacts.models);
    };
    models = switcherModels;
  };
  prefix = artifacts.source.installPrefix + "/current";
  guardPolicy = pkgs.writeText "llama-swap-dmem-policy.json" (
    builtins.toJSON { limitsMiB = config.llama.vramLimitsMiB; }
  );
  switcherConfig = builtins.toJSON {
    inherit (switcher)
      startPort
      includeAliasesInList
      globalTTL
      groups
      models
      ;
  };
  unitText = ''
    [Unit]
    Description=Nix-config llama-swap model router
    After=network-online.target
    Wants=network-online.target

    [Service]
    ${lib.optionalString (
      config.llama.vramLimitsMiB != { }
    ) "ExecStartPre=${pkgs.python3}/bin/python ${./dmem_guard.py} ${guardPolicy}"}
    Environment=LD_LIBRARY_PATH=${prefix}/lib:${prefix}/lib64
    ExecStart=${llamaSwap}/bin/llama-swap --config ${paths.switcherConfig} --listen ${artifacts.server.host}:${toString artifacts.server.port}
    Restart=on-failure
    RestartSec=3

    [Install]
    WantedBy=multi-user.target
  '';
  caddyMain = ''
    {
        admin "unix//run/caddy/admin.socket"
    }

    import ${dirOf paths.caddySite}/*
  '';
  caddySite = ''
    :${toString artifacts.proxy.localPort} {
        bind ${artifacts.server.host}

        @api path /health /v1/*
        handle @api {
            reverse_proxy ${artifacts.server.host}:${toString artifacts.server.port} {
                header_up Host ${artifacts.server.host}:${toString artifacts.server.port}
            }
        }

        respond 404
    }
  '';
  file =
    {
      content,
      replaces ? [ ],
    }:
    {
      enable = true;
      kind = "text";
      inherit content replaces;
      sourcePath = null;
      mode = "0644";
      group = "root";
      adopt = false;
    };
  unit =
    values:
    {
      enable = true;
      text = null;
      package = null;
      overrideStrategy = "asDropinIfExists";
      wantedBy = [ "multi-user.target" ];
      restartTriggers = [ ];
      reloadTriggers = [ ];
      restartIfChanged = true;
      adopt = false;
    }
    // values;
  resources = import ../resources.nix { inherit lib; } {
    files =
      lib.optionalAttrs llama {
        ${etcName paths.switcherConfig} = file { content = switcherConfig; };
      }
      // lib.optionalAttrs proxy {
        ${etcName paths.caddyMain} = file {
          content = caddyMain;
          # The Caddyfile of the package and an empty one hold no operator choice.
          replaces = [
            (builtins.hashFile "sha256" ./package-caddy.Caddyfile)
            (builtins.hashString "sha256" "")
          ];
        };
        ${etcName paths.caddySite} = file { content = caddySite; };
      };
    units =
      lib.optionalAttrs llama {
        ${baseNameOf paths.switcherUnit} = unit {
          text = unitText;
          restartTriggers = [ switcherConfig ];
        };
      }
      // lib.optionalAttrs proxy {
        "caddy.service" = unit {
          reloadTriggers = [
            caddyMain
            caddySite
          ];
        };
      };
  };
  inherit (artifacts) source;
  revision = "revisions/${source.revision}-${toString source.grammarRepetitionThreshold}";
  assets = {
    selector = {
      path = prefix;
      target = revision;
    };
    files = [
      {
        path = "${source.installPrefix}/${revision}/bin/llama-server";
        text = null;
      }
      {
        path = "${source.installPrefix}/${revision}/nix-config-build";
        text = "${source.revision} ${toString source.grammarRepetitionThreshold}\n";
      }
    ];
    # modules/ai/prepare.py writes each receipt after it verified the checksum.
    stamped = lib.concatMap (
      model:
      map (part: {
        inherit (part) path;
        receipt = "${part.path}.nix-config-receipt";
        lines = [
          model.repository
          model.revision
          part.file
          part.sha256
        ];
      }) model.files
    ) (builtins.attrValues artifacts.models);
  };
  endpoint = port: "http://${artifacts.server.host}:${toString port}";
  check = name: port: {
    inherit name;
    url = "${endpoint port}/v1/models";
  };
in
{
  inherit llama proxy;
  manifest = pkgs.writeText "arch-ai.json" (
    builtins.toJSON (
      resources
      // {
        group = "ai";
        label = "AI services";
        assets = if llama then assets else null;
        checks =
          lib.optional llama (check "llama-swap" artifacts.server.port)
          ++ lib.optional proxy (check "Caddy" artifacts.proxy.localPort);
        serve = lib.optional proxy {
          port = config.llama.proxy.httpsPort;
          target = endpoint artifacts.proxy.localPort;
        };
      }
    )
  );
}
