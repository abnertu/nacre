arch_switch_args=()
home_switch_args=()
update_seen=0
uninstall_seen=0
plan_seen=0
verbose_seen=0
forget_seen=0
usage() { printf 'usage: %s [--plan | --update | --uninstall | --forget RECORD] [--verbose]\n' "$deployment_name"; }
while (($#)); do
  argument=$1
  shift
  case "$argument" in
    --forget)
      ((update_seen == 0 && $# > 0)) && [[ $1 != --* ]] || {
        usage >&2
        exit 2
      }
      update_seen=1
      forget_seen=1
      arch_switch_args+=(--forget "$1")
      shift
      ;;
    --update)
      ((update_seen == 0)) || {
        usage >&2
        exit 2
      }
      update_seen=1
      arch_switch_args+=(--update)
      ;;
    --uninstall)
      ((update_seen == 0)) || {
        usage >&2
        exit 2
      }
      update_seen=1
      uninstall_seen=1
      arch_switch_args+=(--uninstall)
      ;;
    --plan)
      ((update_seen == 0)) || {
        usage >&2
        exit 2
      }
      update_seen=1
      plan_seen=1
      arch_switch_args+=(--plan)
      home_switch_args+=(--plan)
      ;;
    --verbose)
      ((verbose_seen == 0)) || {
        usage >&2
        exit 2
      }
      verbose_seen=1
      arch_switch_args+=(--verbose)
      home_switch_args+=(--verbose)
      ;;
    --help)
      if (($# == 1)); then
        usage
        exit 0
      fi
      usage >&2
      exit 2
      ;;
    *)
      usage >&2
      exit 2
      ;;
  esac
done
if ((plan_seen)); then
  printf '\n==> Plan: Arch changes <==\n\n' >&2
  "$arch_switch" "${arch_switch_args[@]}"
  printf '\n==> Plan: Home Manager <==\n\n' >&2
  exec "$home_switch" "${home_switch_args[@]}"
fi
printf '\n==> Phase 1/2: Arch System Convergence <==\n\n' >&2
"$arch_switch" "${arch_switch_args[@]}"
if ((uninstall_seen || forget_seen)); then
  exit 0
fi
printf '\n==> Phase 2/2: Home Manager Activation <==\n\n' >&2
"$home_switch" "${home_switch_args[@]}"
# Register this deployment as the newest system generation, unless it is the
# current one; `nacre rollback` switches back to an earlier one.
deployment=$(dirname "$(dirname "$(readlink -f "$0")")")
if [[ $(readlink -f "$system_profile" || true) != "$deployment" ]]; then
  sudo nix-env --profile "$system_profile" --set "$deployment"
fi
