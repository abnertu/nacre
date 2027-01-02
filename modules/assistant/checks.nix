# Tests of the assistant: its pure parts, the panel in Quickshell against a
# scripted assistant and a scripted speech program, the speech program with a fake
# microphone, and the plugin against the lint of Noctalia.
{
  pkgs,
  pythonTest,
  noctalia,
  quickshell,
  # The Python of speech.nix, which brings OpenCC.
  python3,
}:
{
  assistant = pkgs.runCommand "assistant-tests" { nativeBuildInputs = [ pkgs.nodejs ]; } ''
    node ${./tests/test_acp.js} ${./quickshell/Acp.js}
    node ${./tests/test_reply.js} ${./quickshell/Reply.js}
    node ${./tests/test_texts.js} ${./texts.json}
    touch "$out"
  '';
  assistant-panel = pythonTest "assistant-panel" {
    file = ./tests/test_panel.py;
    packages = [ quickshell ];
    inputs = {
      harness = ./tests/harness.qml;
      standIn = ./tests/stand-in;
      configuration = import ./configuration.nix {
        inherit pkgs;
        bin = "/run/fixture/bin";
        socket = "/run/fixture/acp.sock";
        language = "en";
        # The cloud of the processor, which this test draws.
        voice = {
          input.enable = true;
          gpu = false;
        };
      };
    };
  };
  # Stand-ins for the recorder and for sherpa-onnx. The conversion is real.
  assistant-speech = pythonTest "assistant-speech" {
    file = ./tests/test_speech.py;
    python = python3.withPackages (packages: [
      packages.numpy
      packages.opencc
    ]);
    inputs.speech = ./speech.py;
  };
  assistant-button = pkgs.runCommand "assistant-button" { nativeBuildInputs = [ pkgs.luau ]; } ''
    cat ${./tests/test_button.luau} ${./plugin/assistant/button.luau} > button.luau
    echo 'test(update, onIpc)' >> button.luau
    luau button.luau
    touch "$out"
  '';
  assistant-plugin = pkgs.runCommand "assistant-plugin-lint" { nativeBuildInputs = [ noctalia ]; } ''
    cp -r ${./plugin/assistant} assistant
    chmod u+w assistant
    # The home writes this module.
    echo 'return {}' > assistant/settings.luau
    noctalia plugins lint assistant
    touch "$out"
  '';
}
