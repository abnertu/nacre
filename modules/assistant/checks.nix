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
      };
    };
  };
  assistant-plugin = pkgs.runCommand "assistant-plugin-lint" { nativeBuildInputs = [ noctalia ]; } ''
    cp -r ${./plugin/assistant} assistant
    chmod u+w assistant
    # The home writes this module.
    echo 'return {}' > assistant/paths.luau
    noctalia plugins lint assistant
    touch "$out"
  '';
}
