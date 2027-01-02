# The panel of the assistant: a question to Premura and its reply. The service of
# the assistant belongs to its own module, which sets the socket.
{ lib, ... }:
{
  options.desktop.assistant = {
    enable = lib.mkEnableOption "the panel of the assistant that SUPER + C opens, and its Noctalia bar widget";
    socket = lib.mkOption {
      type = lib.types.nullOr (lib.types.strMatching "/.+");
      default = null;
      example = "/run/premura/acp.sock";
      description = "Unix socket of the assistant, which speaks a subset of ACP v1. The module of Premura sets it. The panel needs a value.";
    };
    language = lib.mkOption {
      type = lib.types.enum (builtins.attrNames (lib.importJSON ./texts.json));
      default = "en";
      example = "zh-TW";
      description = "Language of the panel and of the tooltip of its bar widget. Replies, names of tools and errors of the assistant itself stay as it sends them.";
    };
    voice = {
      input.enable = lib.mkEnableOption "speech for the assistant: hold SUPER + V, speak, and release it to send the text";
      gpu = lib.mkOption {
        type = lib.types.bool;
        default = true;
        description = "Whether the graphics card draws the cloud that moves while the assistant listens and thinks, in a second process that lives only as long as the cloud shows. Without it, the panel draws a simpler cloud on the processor.";
      };
    };
  };
}
