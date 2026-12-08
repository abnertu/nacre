#!/usr/bin/env bash
# Install or upgrade Nacre on Arch Linux. Run the newest release's copy:
#   bash <(curl -fsSL https://github.com/abnertu/nacre/releases/latest/download/install.sh)
# Prepares the native prerequisites only when one is missing, then runs the
# newest release's nacre: `upgrade self` for an existing checkout, else
# `install` (with `--repo` when NACRE_REPO is set).

set -euo pipefail

usage() {
  cat <<'EOF'
usage: install.sh [--help] [--iso [--plan] [--disk PATH]]

Install or upgrade Nacre on Arch Linux:
  1. When a prerequisite is missing: enable [multilib] and install
     base-devel, git, nix and just with pacman -Syu.
  2. Configure /etc/nix/nix.conf, start nix-daemon.service, add the login
     user to wheel, and install yay when it is absent.
  3. Find the checkout: NACRE_DIR, else $XDG_CONFIG_HOME/nacre
     (XDG_CONFIG_HOME defaults to ~/.config).
  4. With a flake there: run the newest release's `nacre upgrade self`.
     Without one: run `nacre install`, or `nacre install --repo $NACRE_REPO`.

Environment:
  NACRE_REPO  machine repository to clone into a new checkout
  NACRE_DIR   checkout to use
  NACRE_YES   1: run without questions on an installed Arch system
EOF
}

if [[ ${1:-} == "--help" || ${1:-} == "-h" ]]; then
  usage
  exit 0
fi

if [[ ${1:-} == --iso || -d /run/archiso ]]; then
  if [[ ${1:-} == --iso ]]; then shift; fi
  iso_payload=''
  if [[ -n $iso_payload ]]; then
    iso_helper=$(mktemp --suffix=.pyz)
    trap 'rm -f -- "$iso_helper"' EXIT
    printf '%s' "$iso_payload" | base64 --decode >"$iso_helper"
    /usr/bin/python3 "$iso_helper" "$@"
    exit
  else
    launcher=${BASH_SOURCE[0]}
    if [[ $launcher != */* ]]; then launcher=./$launcher; fi
    # A checkout keeps rules.py in the nacre package; the bundle carries it.
    PYTHONPATH="${launcher%/*}/../lib/cli/nacre/nacre${PYTHONPATH:+:$PYTHONPATH}" \
      exec python3 "${launcher%/*}/install_iso.py" "$@"
  fi
fi

prepare_only=0
if [[ ${1:-} == --prepare-only ]]; then
  prepare_only=1
  shift
fi
if (($#)); then
  usage >&2
  exit 2
fi

if [[ ! -f /etc/arch-release ]]; then
  printf 'error: install.sh only supports Arch Linux\n' >&2
  exit 1
fi

if ((EUID == 0)); then
  printf 'error: run install.sh as your regular login user with sudo privileges, not root\n' >&2
  exit 1
fi

if ((!prepare_only)) && [[ -x /usr/local/bin/nacre-continue && -f /var/lib/nix-config/bootstrap/request.json && ! -f /var/lib/nix-config/bootstrap/completed ]]; then
  exec /usr/local/bin/nacre-continue
fi

login_user=$(id --user --name)
printf '==> Nacre for user: %s\n' "$login_user"

# 1. Native base dependencies. Declared lib32 packages require [multilib].
packages=(base-devel git nix just)
multilib=1
pacman-conf --repo multilib Server >/dev/null 2>&1 || multilib=0
missing=$(pacman -T "${packages[@]}" || true)
if ((!multilib)) || [[ -n $missing ]]; then
  printf '==> Enabling [multilib] and installing native packages (%s)...\n' "${packages[*]}"
  if ((!multilib)); then
    if grep -Fxq '#[multilib]' /etc/pacman.conf; then
      sudo sed -i '/^#\[multilib\]$/{s/^#//;n;s/^#Include/Include/}' /etc/pacman.conf
    else
      printf '\n[multilib]\nInclude = /etc/pacman.d/mirrorlist\n' | sudo tee -a /etc/pacman.conf >/dev/null
    fi
  fi
  # A mirror can serve a package without its signature, which pacman fetches
  # only from that mirror. With an archive date, download again from it alone.
  if grep -q '^CacheServer' /etc/pacman.d/mirrorlist 2>/dev/null &&
    ! sudo pacman -Syu --needed --noconfirm --downloadonly "${packages[@]}"; then
    printf '%s\n' 'A mirror failed; downloading the rest from the archive date'
    archive=$(mktemp)
    pacman-conf | grep -v '^CacheServer' >"$archive"
    sudo pacman --config "$archive" -Su --needed --noconfirm --downloadonly "${packages[@]}"
    rm -f "$archive"
  fi
  sudo pacman -Syu --needed --noconfirm "${packages[@]}"
else
  printf '==> Native packages are present\n'
fi

# 2. Nix, the daemon, wheel and yay.
nix_conf=/etc/nix/nix.conf
if [[ ! -f $nix_conf ]] || ! grep -Fq experimental-features "$nix_conf"; then
  sudo mkdir -p /etc/nix
  printf 'experimental-features = nix-command flakes\n' | sudo tee -a "$nix_conf" >/dev/null
fi
# Write the block arch-switch owns, so deployment adopts it instead of adding a
# second trusted-users entry. The receipts line marks a host of this Nacre.
if ! grep -Fq trusted-users "$nix_conf"; then
  printf '# BEGIN nix-config settings\n# nix-config receipts 1\ntrusted-users = root @wheel %s\n# END nix-config settings\n' \
    "$login_user" | sudo tee -a "$nix_conf" >/dev/null
fi
if [[ ! -d /nix/var/nix/daemon-socket ]]; then
  sudo systemd-tmpfiles --create /usr/lib/tmpfiles.d/nix-daemon.conf
fi
if [[ ! -d /nix/store ]]; then
  sudo nix-store --store local --init
fi
sudo systemctl enable --now nix-daemon.service

joined_wheel=0
if ! id -nG "$login_user" | tr ' ' '\n' | grep -Fxq wheel; then
  sudo gpasswd -a "$login_user" wheel
  joined_wheel=1
fi

if ! command -v yay &>/dev/null; then
  printf '==> Installing yay-bin from AUR...\n'
  yay_dir=$(mktemp -d "/tmp/yay-bin.XXXXXX")
  git clone https://aur.archlinux.org/yay-bin.git "$yay_dir"
  # The system makepkg options without debug: no undeclared debug package.
  cat >"$yay_dir/makepkg.conf" <<'EOF'
source /etc/makepkg.conf
for file in /etc/makepkg.conf.d/*.conf; do
  [[ -r $file ]] && source "$file"
done
OPTIONS+=('!debug')
EOF
  (cd "$yay_dir" && makepkg --config makepkg.conf -si --noconfirm)
  rm -rf "$yay_dir"
fi

if ((prepare_only)); then
  if ((joined_wheel)); then
    printf 'You joined wheel. Sign in again before you resume.\n' >&2
    exit 1
  fi
  exit 0
fi

# 3. The newest release tag, and the checkout.
remote=${NACRE_TEST_RELEASE_REMOTE:-https://github.com/abnertu/nacre}
tag=$(git ls-remote --tags --refs "$remote" 'v*' |
  sed -n 's#.*refs/tags/\(v[0-9]*\.[0-9]*\.[0-9]*\)$#\1#p' | sort -V | tail -n 1)
[[ -n $tag ]] || {
  printf 'error: no Nacre release tag found at %s\n' "$remote" >&2
  exit 1
}

config_home=${XDG_CONFIG_HOME:-$HOME/.config}
if [[ -n ${NACRE_DIR:-} ]]; then
  checkout=$NACRE_DIR
  [[ -e $checkout/flake.nix ]] || {
    printf 'error: NACRE_DIR=%s has no flake.nix\n' "$checkout" >&2
    exit 1
  }
else
  checkout=$config_home/nacre
fi

# 4. Upgrade an existing checkout, or install a new one.
command=(nix run "github:abnertu/nacre/$tag#nacre" -- --dir "$checkout")
if [[ -e $checkout/flake.nix ]]; then
  command+=(upgrade self)
  if [[ -n ${NACRE_REPO:-} ]]; then
    origin=$(git -C "$checkout" remote get-url origin 2>/dev/null || true)
    [[ $origin == "$NACRE_REPO" ]] ||
      printf 'warning: %s has origin %s, not NACRE_REPO %s; upgrading it\n' \
        "$checkout" "${origin:-(none)}" "$NACRE_REPO" >&2
  fi
else
  command+=(install)
  [[ -z ${NACRE_REPO:-} ]] || command+=(--repo "$NACRE_REPO")
fi
yes=0
[[ ${NACRE_YES:-} != 1 ]] || {
  yes=1
  command+=(--yes)
}

printf '\n==> Prerequisites are ready. Nacre %s\n' "$tag"
if ((joined_wheel)); then
  # Deployment needs wheel in this session.
  printf 'You joined wheel. In a new login session, run:\n  %s\n' "${command[*]}"
elif ((yes)); then
  exec "${command[@]}"
elif [[ ! -t 0 || ! -t 1 ]]; then
  printf 'Without a terminal, run:\n  %s\nor rerun with NACRE_YES=1.\n' "${command[*]}"
else
  read -rp "Run ${command[*]}? [Y/n] " answer
  if [[ ${answer:-y} == [Yy]* ]]; then
    exec "${command[@]}"
  fi
  printf 'Later: %s\n' "${command[*]}"
fi
