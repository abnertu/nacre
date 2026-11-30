# The native generator sources this file after the distribution's defaults.
{ lib, parameters }:
{
  name = "default/grub.d/zz-nix-config-kernel-params.cfg";
  path = "/etc/default/grub.d/zz-nix-config-kernel-params.cfg";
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
  unit = null;
  dropin = false;
  restartIfChanged = true;
}
