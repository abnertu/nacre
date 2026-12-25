# Arch platform checks: adapter manifests and tests, the system-settings
# interface, AI tools and the arch-switch tests.
{
  pkgs,
  inputs,
  arch-switch,
  # The AI group with other settings, without its proxy, and empty.
  aiChanged,
  aiWithoutProxy,
  aiUndeclared,
  extensionPurgeSwitch,
  runnerManifest,
  # The fixture's arch.etcReserved and arch.textPaths.
  etcPaths,
  llama-prepare,
  hotspot-prepare,
  adapterPython ? pkgs.python3,
  ...
}:
let
  # The CLI's pending-work reader, for the marker contract of the adapters.
  commonSource = ../../lib/cli/nacre/nacre/common.py;
  llamaSwap = import ../../modules/ai/llama-swap.nix { inherit inputs pkgs; };
  grubParameters = [
    "fbcon=nodefer"
    "udev.log_level=info"
  ];
  grubPolicy = pkgs.writeText "grub-test-policy.json" (
    builtins.toJSON {
      parameters = grubParameters;
      entry = import ./core/grub.nix {
        inherit (pkgs) lib;
        parameters = grubParameters;
      };
    }
  );
in
{
  # Nix and the adapters agree on every manifest's keys.
  adapter-manifests =
    pkgs.runCommand "adapter-manifests" { nativeBuildInputs = [ adapterPython ]; }
      ''
        python - <<'PY'
        import importlib.util
        import json
        import sys

        def load(path, name):
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module

        from nix_adapter import validate

        for directory, schema, manifest in (
            ("${./.}/core", "CoreRequest", "${arch-switch.manifests.core}"),
            ("${./system}", "SystemRequest", "${arch-switch.manifests.system}"),
            ("${./engine}", "GroupRequest", "${arch-switch.manifests.ai}"),
            ("${../../modules/gitlab-runner}", "Manifest", "${runnerManifest}"),
            ("${./.}", "Config", "${arch-switch}/share/arch-switch/config.json"),
        ):
            data = json.load(open(manifest))
            # A schema can import the engine beside its directory.
            sys.path[0] = "${./.}"
            entry = {"Manifest": "/adapter.py", "Config": "/switch.py"}.get(schema, "/schema.py")
            module = load(directory + entry, schema)
            validate(getattr(module, schema), data, manifest)
            # Nested entries that a typed list carries; validate checks top-level keys.
            if schema == "Config":
                for entry in data["patched"]:
                    validate(module.Patched, entry, manifest + " patched")
                for entry in data["groups"]:
                    validate(module.Group, entry, manifest + " groups")
            if schema == "GroupRequest":
                validate(module.Assets, data["assets"], manifest + " assets")
                for key, kind in (
                    ("etc", module.EtcEntry), ("units", module.UnitEntry),
                    ("checks", module.Check), ("serve", module.Route),
                ):
                    for entry in data[key]:
                        validate(kind, entry, f"{manifest} {key}")

        # Each /etc file that the core and system adapters write is reserved,
        # and each drop-in directory that they read is a text path.
        # Each adapter imports its own sibling modules, such as schema.
        sys.path.insert(0, "${./.}/core")
        accounts = load("${./.}/core/accounts.py", "accounts")
        grub = load("${./.}/core/grub.py", "grub")
        store = load("${./.}/core/store.py", "store")
        receipts = load("${./.}/core/receipts.py", "receipts")
        sys.path[0] = "${./system}"
        sys.modules.pop("schema", None)
        system = load("${./system}/runtime.py", "system_runtime")
        paths = json.load(open("${etcPaths}"))
        names = json.loads('${builtins.toJSON (import ./system/dropins.nix).names}')
        drop = [system.dropin_path(name) for name in names]

        def missing(path, entries):
            name = path.removeprefix("/etc/")
            return not any(
                name == entry or entry.endswith("/") and name.startswith(entry)
                for entry in entries
            )

        failed = [
            f"arch.etcReserved lacks {path}"
            for path in (
                store.PACMAN_CONF, receipts.NIX_CONF,
                accounts.SYSUSERS, grub.DROPIN, system.TRIM_DROPIN, system.VCONSOLE,
                system.LOCALE_GEN, system.LOCALE_CONF, system.LOCALTIME,
                system.HOSTNAME, *drop,
            )
            if missing(path, paths["etcReserved"])
        ] + [
            f"arch.textPaths lacks {path.rpartition('/')[0]}"
            for path in (*drop, system.TRIM_DROPIN)
            if missing(path.rpartition("/")[0], paths["textPaths"])
        ]
        # The core adapter reads the settings block's file by its own name.
        blocks = json.load(open("${arch-switch.manifests.core}"))["blocks"]
        if not any(
            block["name"] == "settings" and block["path"] == receipts.NIX_CONF
            for block in blocks
        ):
            failed.append(f"core manifest settings block is not at {receipts.NIX_CONF}")
        if failed:
            sys.exit("\n".join(failed))
        PY
        touch "$out"
      '';
  system-settings-interface =
    assert import ./system/tests/interface.nix {
      inherit pkgs inputs;
      inherit (pkgs) lib;
    };
    pkgs.writeText "system-settings-interface" "passed";
  core-tests = pkgs.runCommand "core-tests" { nativeBuildInputs = [ adapterPython ]; } ''
    SWITCH_SOURCE=${./switch.py} COMMON_SOURCE=${commonSource} \
      python ${./.}/core/tests/test_core.py ${grubPolicy}
    touch "$out"
  '';
  # The interruption tests repeat a deployment for each point where it can stop.
  engine-tests = pkgs.runCommand "engine-tests" { nativeBuildInputs = [ adapterPython ]; } ''
    python ${./.}/engine/tests/test_group.py GroupTests
    python ${./.}/engine/tests/test_group.py InterruptedTests
    touch "$out"
  '';
  system-settings-tests =
    pkgs.runCommand "system-settings-tests" { nativeBuildInputs = [ adapterPython ]; }
      ''
        COMMON_SOURCE=${commonSource} python ${./system}/tests/test_system.py
        touch "$out"
      '';
  # The packaged wrapper: root only, the real terminal and root, and the
  # fixture's hotspot.
  hotspot-prepare-interface = pkgs.runCommand "hotspot-prepare-interface" { } ''
    if ${hotspot-prepare}/bin/hotspot-prepare >out 2>err; then exit 1; fi
    grep -Fq 'run hotspot-prepare as root' err
    touch "$out"
  '';
  hotspot-prepare-tests =
    pkgs.runCommand "hotspot-prepare-tests"
      {
        nativeBuildInputs = [ (pkgs.python3.withPackages (python: [ python.pygobject3 ])) ];
        GI_TYPELIB_PATH = "${pkgs.glib.out}/lib/girepository-1.0";
      }
      ''
        python ${./system}/tests/test_prepare_hotspot.py ${adapterPython}/bin/python3 ${./system}/prepare_hotspot.py
        touch "$out"
      '';
  ai-services-tests =
    pkgs.runCommand "ai-services-tests" { nativeBuildInputs = [ adapterPython ]; }
      ''
        python ${./ai}/tests/test_ai.py ${./.}/engine ${arch-switch.manifests.ai} \
          ${aiChanged} ${aiWithoutProxy} ${aiUndeclared} ${./ai/package-caddy.Caddyfile}
        python ${./ai}/tests/test_dmem_guard.py ${./ai}/dmem_guard.py
        touch "$out"
      '';
  ai-diagnostic-tools =
    pkgs.runCommand "ai-diagnostic-tools"
      { nativeBuildInputs = [ (pkgs.python3.withPackages (python: [ python.jinja2 ])) ]; }
      ''
        python ${../../modules/ai}/tests/test_chat_template.py
        python ${../../modules/ai}/tests/test_benchmark.py
        python ${../../modules/ai}/tests/test_probe.py
        python ${../../modules/ai}/tests/test_router.py ${llamaSwap}/bin/llama-swap
        touch "$out"
      '';
  llama-prepare-interface =
    pkgs.runCommand "llama-prepare-interface" { nativeBuildInputs = [ adapterPython ]; }
      ''
        if ${llama-prepare}/bin/llama-prepare --model-only >out 2>err; then exit 1; fi
        grep -Fq 'run llama-prepare as root' err
        python ${../../modules/ai/tests/test_prepare.py} ${../../modules/ai/prepare.py}
        touch "$out"
      '';
  arch-switch-tests =
    pkgs.runCommand "arch-switch-tests" { nativeBuildInputs = [ adapterPython ]; }
      ''
        # The lifecycle tests load the set-up of test_arch_switch.py too.
        export MAKEPKG_DOWNLOAD=${./makepkg_download.py}
        CORE_SOURCE=${./core} python ${./tests}/test_arch_switch.py ${./switch.py}
        python ${./tests}/test_optional_lifecycle.py ${arch-switch} ${extensionPurgeSwitch} ${./switch.py}
        touch "$out"
      '';
}
