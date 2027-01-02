# Tests of the assistant: its pure parts, the panel in Quickshell against a
# scripted assistant, and the plugin against the lint of Noctalia.
{
  pkgs,
  pythonTest,
  noctalia,
  quickshell,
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
      configuration = import ./configuration.nix {
        inherit pkgs;
        bin = "/run/fixture/bin";
        socket = "/run/fixture/acp.sock";
        language = "en";
      };
    };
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
