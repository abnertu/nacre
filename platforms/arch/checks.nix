# Arch platform checks: adapter manifests and tests, the system-settings
# interface, the firewall VM test, AI tools and the arch-switch tests.
{
  pkgs,
  inputs,
  arch-switch,
  extensionPurgeSwitch,
  runnerManifest,
  llama-prepare,
  hotspot-prepare,
  adapterPython ? pkgs.python3,
  ...
}:
let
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
            ("${./core}", "CoreRequest", "${arch-switch.manifests.core}"),
            ("${./system}", "SystemRequest", "${arch-switch.manifests.system}"),
            ("${./ai}", "AIManifest", "${arch-switch.manifests.ai}"),
            ("${../../modules/gitlab-runner}", "Manifest", "${runnerManifest}"),
        ):
            data = json.load(open(manifest))
            module = load(directory + ("/adapter.py" if schema == "Manifest" else "/schema.py"), schema)
            if schema == "AIManifest" and not data["llama"]:
                schema = "Unmanaged"
            validate(getattr(module, schema), data, manifest)
        PY
        touch "$out"
      '';
  system-firewall-integration = import ./system/tests/firewall-vm.nix {
    inherit pkgs adapterPython inputs;
  };
  system-settings-interface =
    assert import ./system/tests/interface.nix {
      inherit pkgs inputs;
      inherit (pkgs) lib;
    };
    pkgs.writeText "system-settings-interface" "passed";
  core-tests = pkgs.runCommand "core-tests" { nativeBuildInputs = [ adapterPython ]; } ''
    python ${./core}/tests/test_core.py ${grubPolicy}
    touch "$out"
  '';
  system-settings-tests =
    pkgs.runCommand "system-settings-tests" { nativeBuildInputs = [ adapterPython ]; }
      ''
        python ${./system}/tests/test_system.py
        touch "$out"
      '';
  # The packaged wrapper: root only, the real terminal and root, and the
  # fixture's hotspot.
  hotspot-prepare-interface = pkgs.runCommand "hotspot-prepare-interface" { } ''
    if ${hotspot-prepare}/bin/hotspot-prepare >out 2>err; then exit 1; fi
    grep -Fq 'run hotspot-prepare as root' err
    config=${hotspot-prepare}/share/hotspot-prepare/config.json
    ${pkgs.jq}/bin/jq -e '.requireRoot and .rootOwnership and .root == "/"
      and .tty == "/dev/tty" and .hotspot.connection != null' "$config" >/dev/null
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
        python ${./ai}/tests/test_ai.py ${./ai/package-caddy.Caddyfile} ${./ai}/runtime.py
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
        python ${../../modules/ai}/tests/test_router.py ${pkgs.llama-swap}/bin/llama-swap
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
        python ${./tests}/test_arch_switch.py ${./switch.py}
        python ${./tests}/test_optional_lifecycle.py ${arch-switch} ${extensionPurgeSwitch} ${./switch.py}
        touch "$out"
      '';
}
