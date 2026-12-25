# The native generator sources this file after the distribution's defaults.
{ lib, parameters }:
let
  name = "default/grub.d/zz-nix-config-kernel-params.cfg";
in
{
  inherit name;
  path = "/etc/${name}";
  text = lib.concatMapStrings (argument: ''
    case " ''${GRUB_CMDLINE_LINUX-} ''${GRUB_CMDLINE_LINUX_DEFAULT-} " in
      *[[:space:]]${lib.escapeShellArg argument}[[:space:]]*) ;;
      *) GRUB_CMDLINE_LINUX_DEFAULT="''${GRUB_CMDLINE_LINUX_DEFAULT:+$GRUB_CMDLINE_LINUX_DEFAULT }${argument}" ;;
    esac
  '') parameters;
  source = null;
  target = null;
  mode = "0644";
  group = "root";
  adopt = false;
  replaces = [ ];
  unit = null;
  dropin = false;
  restartIfChanged = true;
}
