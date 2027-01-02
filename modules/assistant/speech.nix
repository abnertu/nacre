# The program that turns speech into text. `command` starts it.
{
  # A package set with sherpa-onnx, the same one on both platforms: an upgrade
  # of onnxruntime on Arch then cannot break the program.
  pkgs,
  # The program directory of the platform. The recorder matches the PipeWire
  # that runs.
  bin,
  # `kind`, `files` and `options`, as `Model` in speech.py. Without a model, the
  # program answers that it has none.
  model ? null,
}:
let
  python = pkgs.python3.withPackages (packages: [
    packages.numpy
    packages.opencc
    packages.sherpa-onnx
  ]);
  settings = pkgs.writeText "assistant-speech.json" (
    builtins.toJSON {
      inherit model;
      recorder = "${bin}/pw-record";
      timeout = "${bin}/timeout";
    }
  );
in
# -I: no file of the account changes what the program imports.
"${python}/bin/python3 -I -B ${./speech.py} ${settings}"
