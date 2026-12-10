#!/usr/bin/env bash
# Deploy the container-test configuration into a rootless systemd Arch
# container: install.sh, update, routine, quiet repeat, uninstall, store integrity.
# Package caches persist in podman volumes so later runs skip most downloads:
# nacre-container-pacman holds the pacman cache, nacre-container-aur-sources
# the AUR sources. The sources volume mounts outside the home, because a
# mount below it would make the home before useradd -m.
set -euo pipefail

usage() { printf 'usage: container-test.sh [--keep]\n'; }
keep=0
for argument in "$@"; do
  case "$argument" in
    --keep) keep=1 ;;
    --help)
      usage
      exit 0
      ;;
    *)
      usage >&2
      exit 2
      ;;
  esac
done

source_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
readonly name=nacre-container-test
# checks/arch.json locks the image and the archive date of its packages.
image=$(python3 "$source_root/scripts/arch_pin.py" image)
snapshot=$(python3 "$source_root/scripts/arch_pin.py" snapshot)
readonly image snapshot
# The longest deployment takes about 5 minutes. A stalled command fails with
# its log at this limit, before the job timeout cancels the run without one.
readonly command_limit=600
work=$(mktemp -d)
cleanup() {
  local status=$?
  if ((status != 0 || keep)); then
    printf 'kept logs in %s\n' "$work" >&2
    # The workflow uploads the logs of a failed run.
    [[ -z ${GITHUB_OUTPUT:-} ]] || printf 'logs=%s\n' "$work" >>"$GITHUB_OUTPUT"
  else
    rm -rf -- "$work"
  fi
  if ((keep)); then
    printf 'kept container %s\n' "$name" >&2
  else
    podman rm -f "$name" >/dev/null 2>&1 || true
  fi
  return "$status"
}
trap cleanup EXIT

current_step='' last_log='' step_started=0
# Close the current step with its duration.
step_done() {
  [[ -z $current_step ]] || printf '<== %s (%ds)\n' "$current_step" $((SECONDS - step_started))
}
step() {
  step_done
  current_step=$1 step_started=$SECONDS
  printf '\n==> %s\n' "$1"
}
# On GitHub Actions, also raise an error annotation with the failing log's
# tail: annotations are readable without downloading the job log.
annotate() {
  [[ ${GITHUB_ACTIONS:-} == true && -z ${annotated:-} ]] || return 0
  annotated=1
  local text="$1"
  if [[ -n $last_log && -f $work/$last_log ]]; then
    text+=$'\n'"$(tail -n 40 "$work/$last_log" | sed 's/\x1b\[[0-9;]*m//g')"
  fi
  text=${text//'%'/'%25'}
  text=${text//$'\r'/'%0D'}
  text=${text//$'\n'/'%0A'}
  printf '::error title=container-test::%s\n' "$text"
}
fail() {
  printf 'container-test: %s\n' "$1" >&2
  annotate "$1"
  exit 1
}
# Run COMMAND, a query whose exit status is its answer. ANSWERS lists the
# statuses that answer it, such as '0 1'. Another status, such as podman's
# own 125-127, fails the test, so a broken query never reads as absent.
probe() {
  local answers=" $1 " output status=0
  shift
  output=$("$@" 2>&1) || status=$?
  [[ $answers == *" $status "* ]] ||
    fail "query failed (exit $status): $*"$'\n'"$output"
  return "$status"
}
trap 'annotate "command failed (exit $?) at line $LINENO during: $current_step"' ERR

step 'Check the host netfilter modules'
# A rootless container cannot load modules; the firewall ruleset needs these.
missing=()
for module in nf_tables nft_ct nft_limit nft_log nf_log_syslog; do
  [[ -d /sys/module/$module ]] || missing+=("$module")
done
((${#missing[@]} == 0)) || fail "load the host modules first: sudo modprobe -a ${missing[*]}"

step 'Build the container deployment'
test_inputs=$(nix build --no-link --print-out-paths "$source_root#lib.container")
deployment=$(readlink -f "$test_inputs/deployment")
withdrawn=$(readlink -f "$test_inputs/withdrawn")
{
  read -r user
  read -r home
  read -r hostname
  read -r codex_port
  read -r codex_model
} < <(python3 -c 'import json, sys
attributes = json.load(open(sys.argv[1]))
print(attributes["username"], attributes["homeDirectory"], attributes["hostname"],
      attributes["codex"]["port"], attributes["codex"]["model"], sep="\n")' \
  "$test_inputs/attributes.json")
binary=$(find "$deployment/bin" -mindepth 1 -maxdepth 1 -printf '%f\n' | head -n1)
# The AUR packages and versions that the deployment locks.
switch=$(grep -o '/nix/store/[a-z0-9]*-arch-switch/bin/arch-switch' "$deployment/bin/$binary" | head -n1)
mapfile -t locked < <(python3 -c 'import json, sys
for name, entry in sorted(json.load(open(sys.argv[1]))["aurLock"].items()):
    print(name, entry["version"])' "${switch%/bin/arch-switch}/share/arch-switch/config.json")
((${#locked[@]})) || fail 'the container deployment locks no AUR package'
# The Python of the adapters, which the deployment closure brings.
adapter_python=$(python3 -c 'import json, sys
print(json.load(open(sys.argv[1]))["adapterPython"])' "${switch%/bin/arch-switch}/share/arch-switch/config.json")

step 'Start the systemd container'
podman rm -f "$name" >/dev/null 2>&1 || true
# Podman bind-mounts /etc/hostname, so the deployment can only confirm it.
# Each Podman version has its own default network; pasta is the same everywhere.
podman run -d --name "$name" --hostname "$hostname" --systemd=always --privileged --network pasta \
  -v nacre-container-pacman:/var/cache/pacman/pkg \
  -v nacre-container-aur-sources:/var/cache/nacre-aur-sources \
  "$image" /usr/lib/systemd/systemd >/dev/null
for _ in $(seq 60); do
  state=$(podman exec "$name" systemctl is-system-running 2>/dev/null || true)
  [[ $state == running || $state == degraded ]] && break
  sleep 1
done
[[ $state == running || $state == degraded ]] || fail "systemd did not start: $state"

step 'Prepare the image and the deployment user'
python3 "$source_root/scripts/arch_pin.py" mirrorlist |
  podman exec -i "$name" tee /etc/pacman.d/mirrorlist >/dev/null
# The image strips locale sources and documentation through NoExtract.
podman exec -i "$name" bash -euo pipefail -s "$user" "$home" "$(uname -r)" <<'EOF'
user=$1 home=$2
# The kernel gate needs a module directory for the running kernel; the
# container configuration loads no modules, so it may stay empty.
mkdir -p "/usr/lib/modules/$3"
sed -i '/^NoExtract/d' /etc/pacman.conf
pacman -Syu --noconfirm --needed sudo >/dev/null
pacman -S --noconfirm glibc >/dev/null # reinstall to extract the locale sources
useradd -m -d "$home" -u 1000 -G wheel "$user"
printf '%%wheel ALL=(ALL:ALL) NOPASSWD: ALL\n' >/etc/sudoers.d/wheel
install -d -o "$user" -g "$user" "$home/.cache" "$home/.cache/nacre" "$home/.cache/nacre/aur"
# The AUR source cache of earlier runs, linked where arch-switch keeps it.
chown -R "$user:$user" /var/cache/nacre-aur-sources
ln -s /var/cache/nacre-aur-sources "$home/.cache/nacre/aur/sources"
chown -h "$user:$user" "$home/.cache/nacre/aur/sources"
loginctl enable-linger "$user"
# An active UFW from before Nacre, which the first deployment disables.
pacman -S --noconfirm --needed ufw >/dev/null
ufw --force enable >/dev/null
# A stock sshd from before Nacre, which keeps running after withdrawal.
pacman -S --noconfirm --needed openssh >/dev/null
systemctl enable --now sshd.service
# An operator link that the deployment adopts and withdrawal restores.
ln -s /usr/share/zoneinfo/UTC /etc/nacre-container-adopted
chown -h "$user:wheel" /etc/nacre-container-adopted
EOF
owners=$(podman exec "$name" stat -c %U "$home" "$home/.cache/nacre/aur" /var/cache/nacre-aur-sources) ||
  fail 'query failed: the owners of the home and the AUR source cache'
[[ $owners == "$user"$'\n'"$user"$'\n'"$user" ]] ||
  fail "the home, the AUR cache or the AUR source volume is not owned by $user: $owners"
for _ in $(seq 30); do
  podman exec "$name" test -d /run/user/1000 && break
  sleep 1
done
podman exec "$name" test -d /run/user/1000 ||
  fail 'the user session directory /run/user/1000 did not appear within 30 s'

as_user() {
  podman exec -u "$user" -w "$home" -e XDG_RUNTIME_DIR=/run/user/1000 -e NO_COLOR=1 \
    "$name" "$@"
}
# As as_user, with the caller's stdin.
as_user_in() {
  podman exec -i -u "$user" -w "$home" "$name" "$@"
}
deploy() {
  deploy_from "$deployment" "$@"
}
# Deploy the generation at $1 with log $2 and the remaining arguments.
# Run COMMAND with its output in LOG. Actions folds the output into a group
# of the live log, so a job that times out still shows where it stopped.
logged() {
  local log=$1
  shift
  local status=0
  if [[ ${GITHUB_ACTIONS:-} == true ]]; then
    printf '::group::%s\n' "$log"
    "$@" 2>&1 | tee "$work/$log" || status=${PIPESTATUS[0]}
    printf '::endgroup::\n'
  else
    "$@" >"$work/$log" 2>&1 || status=$?
  fi
  return "$status"
}
deploy_from() {
  local generation=$1 log=$2
  shift 2
  logged "$log" as_user timeout --kill-after=30 "$command_limit" "$generation/bin/$binary" "$@"
}
show() {
  last_log=$1
  tail -n 40 "$work/$1" >&2
}

step 'Prepare prerequisites with the checked-in install.sh'
podman cp "$source_root/scripts/install.sh" "$name:/tmp/install.sh"
as_user bash /tmp/install.sh >"$work/install-script.log" 2>&1 || {
  show install-script.log
  fail 'install.sh failed'
}

step 'Import the deployment closure'
mapfile -t closure < <(nix-store --query --requisites "$deployment" "$withdrawn")
nix-store --export "${closure[@]}" | podman exec -i "$name" nix-store --import >/dev/null

# The value before Nacre, which the withdrawal generation must restore.
forward_before=$(podman exec "$name" sysctl -n net.ipv4.ip_forward)
# The download agents of the login user's makepkg runs, as makepkg loads them.
makepkg_agents() {
  # shellcheck disable=SC2016 # The array expands in the container.
  as_user bash -c 'source /usr/share/makepkg/util/config.sh; load_makepkg_config; printf "%s\n" "${DLAGENTS[@]}"'
}
agents_before=$(makepkg_agents) || fail 'query failed: the makepkg download agents'

step 'Routine deployment refuses missing packages'
status=0
deploy missing.log || status=$?
((status == 3)) || {
  show missing.log
  fail "expected exit 3, got $status"
}

# Existing Vesktop settings belong to the application before the first switch.
vesktop_settings='{"minimizeToTray":false}'
as_user_in bash -eus -- "$vesktop_settings" <<'EOF'
mkdir -p .config/vesktop
printf '%s\n' "$1" >.config/vesktop/settings.json
EOF

step 'Seed the AUR clone of the fixture base'
# The fixture base exists on no AUR server: the update builds it from the
# clone that it keeps below ~/.cache/nacre/aur/clones. Fixed identities make
# the commit ids depend only on the files. The head is one commit ahead of
# the lock, so a build of the head instead of the locked commit fails.
fixture_git() {
  env GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
    GIT_AUTHOR_NAME=Nacre GIT_AUTHOR_EMAIL=nacre@example.invalid \
    GIT_AUTHOR_DATE='2026-01-01T00:00:00Z' \
    GIT_COMMITTER_NAME=Nacre GIT_COMMITTER_EMAIL=nacre@example.invalid \
    GIT_COMMITTER_DATE='2026-01-01T00:00:00Z' git "$@"
}
fixture_tree=$work/aur-fixture fixture_bare=$work/aur-fixture.git
seed=$home/.cache/nacre/aur/clones/nacre-aur-fixture
mkdir -p "$fixture_tree"
cp "$source_root/checks/container/aur-fixture/PKGBUILD" \
  "$source_root/checks/container/aur-fixture/.SRCINFO" "$fixture_tree/"
fixture_git init -q --object-format=sha1 --initial-branch=master "$fixture_tree"
fixture_git -C "$fixture_tree" add PKGBUILD .SRCINFO
fixture_git -C "$fixture_tree" commit -q -m 'Lock 0.0.1-1'
fixture_commit=$(fixture_git -C "$fixture_tree" rev-parse HEAD)
# Before the head commit: a fixture edit can leave it with nothing to commit.
locked_commit=$(python3 -c 'import json, sys
print(json.load(open(sys.argv[1]))["aurLock"]["nacre-aur-fixture-a"]["commit"])' \
  "${switch%/bin/arch-switch}/share/arch-switch/config.json")
[[ $fixture_commit == "$locked_commit" ]] ||
  fail "the fixture AUR commit is $fixture_commit; set it in checks/container/package.nix"
sed -i 's/^pkgrel=1$/pkgrel=2/' "$fixture_tree/PKGBUILD"
sed -i 's/^\tpkgrel = 1$/\tpkgrel = 2/' "$fixture_tree/.SRCINFO"
fixture_git -C "$fixture_tree" commit -q -a -m 'Head 0.0.1-2'
fixture_git init -q --bare --object-format=sha1 --initial-branch=master "$fixture_bare"
fixture_git -C "$fixture_tree" push -q "$fixture_bare" master
# Unpack as the deployment user, who must own each file of the seed. Git
# checks only the owner of the repository directory, so check the files too.
as_user mkdir -p "$seed"
tar -C "$fixture_bare" -c . | as_user_in tar -C "$seed" -x
probe '0 1 128' as_user git -C "$seed" cat-file -e "$fixture_commit^{commit}" ||
  fail "the deployment user cannot read the seeded AUR clone $seed"
foreign=$(as_user find "$seed" ! -user "$user" -print -quit) ||
  fail "query failed: find the files of the seeded AUR clone $seed"
[[ -z $foreign ]] ||
  fail "the seeded AUR clone holds $foreign, which $user does not own"

step 'Update installs packages and converges'
deploy update.log --update || {
  show update.log
  # A clone in another directory means that arch-switch did not read the seed.
  clones=$(as_user find "$home/.cache/nacre" -type d -name nacre-aur-fixture \
    -exec test -e '{}/HEAD' ';' -exec test -d '{}/objects' ';' -print) ||
    fail 'query failed: find the AUR clones of nacre-aur-fixture'
  while IFS= read -r clone; do
    [[ -z $clone || $clone == "$seed" ]] ||
      fail "arch-switch keeps the AUR clone in $clone, not in the seed $seed"
  done <<<"$clones"
  fail 'update failed'
}
for package in "${locked[@]}"; do
  [[ $(podman exec "$name" pacman -Q "${package% *}") == "$package" ]] ||
    fail "AUR package ${package% *} is not installed at its locked version ${package#* }"
done
podman exec "$name" systemctl is-active --quiet nacre-demo.service ||
  fail 'the declared nacre-demo.service is not active'
blob=$(sha256sum "$source_root/checks/container/blob.bin" | cut -d' ' -f1)
[[ $(podman exec "$name" sha256sum /etc/nacre-container-blob.bin | cut -d' ' -f1) == "$blob" ]] ||
  fail 'the declared binary /etc file differs from its source'
[[ $(podman exec "$name" readlink /etc/nacre-container-link) == /usr/share/zoneinfo/UTC ]] ||
  fail 'the declared /etc link is missing or wrong'
[[ $(podman exec "$name" readlink /etc/nacre-container-adopted) == /usr/share/zoneinfo/Asia/Taipei ]] ||
  fail 'the adopted /etc link was not replaced'
[[ $(podman exec "$name" stat -c %U:%G /etc/nacre-container-link /etc/nacre-container-blob.bin) == $'root:root\nroot:root' ]] ||
  fail 'a declared /etc file or link is not owned by root'
svc=$(podman exec "$name" getent passwd nacre-svc) || fail 'systemd-sysusers did not create nacre-svc'
(($(cut -d: -f3 <<<"$svc") < 1000)) || fail 'nacre-svc has no system UID'
[[ $(podman exec "$name" stat -c %G /etc/nacre-container-svc.conf) == nacre-svc ]] ||
  fail 'the /etc file of the system group has another group'
# The update builds the declared patched tree in place of the repository one.
[[ $(podman exec "$name" pacman -Q tree) == 'tree 0.0.1-1' ]] ||
  fail 'the update did not install the patched tree build'
[[ $(podman exec "$name" cat /usr/share/tree/nacre-source) == nacre-fixture-1 ]] ||
  fail 'the patched tree build has no declared source marker'
podman exec "$name" tree --version >/dev/null || fail 'the patched tree build does not run'
# A debug package is no declaration: the update must not install one.
packages=$(podman exec "$name" pacman -Qq) || fail 'query failed: pacman -Qq'
debug=$(grep -- '-debug$' <<<"$packages" || true)
[[ -z $debug ]] || fail "the update installed a debug package: ${debug//$'\n'/ }"

[[ $(as_user cat .config/vesktop/settings.json) == "$vesktop_settings" ]] ||
  fail 'the first deployment replaced existing Vesktop preferences'
if ! probe '0 1' as_user test -f .config/vesktop/settings/settings.json ||
  ! probe '0 1' as_user test -w .config/vesktop/settings/settings.json ||
  probe '0 1' as_user test -L .config/vesktop/settings/settings.json; then
  fail 'the first deployment did not seed writable Vencord preferences'
fi
# Vesktop publishes saves by renaming a temporary file over its settings.
vencord_settings='{"enabledThemes":[]}'
as_user_in bash -eus -- "$vencord_settings" <<'EOF'
printf '%s\n' "$1" >.config/vesktop/settings/settings.json.tmp
mv -T .config/vesktop/settings/settings.json.tmp .config/vesktop/settings/settings.json
EOF

parity() {
  python3 "$source_root/checks/parity/assertions.py" "$1" -- podman exec "$name" ||
    fail "the parity checks of the $1 generation failed"
}
parity first

# The declared key logs in on Arch too: nixpkgs' snakeoil test key.
podman cp "$(readlink -f "$test_inputs/id_ecdsa")" "$name:/tmp/id_ecdsa"
podman exec "$name" chown "$user:" /tmp/id_ecdsa
podman exec "$name" chmod 600 /tmp/id_ecdsa
[[ $(as_user ssh -i /tmp/id_ecdsa -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
  -o BatchMode=yes -p 2222 "$user@127.0.0.1" id -un) == "$user" ]] ||
  fail 'the declared SSH key does not log in'

# Nacre's table loads before UFW goes away, and UFW stays disabled.
nacre_table() { probe '0 1' podman exec "$name" nft list table inet nacre; }
ufw_active() {
  local status
  status=$(podman exec "$name" ufw status) || fail 'query failed: ufw status'
  grep -qx 'Status: active' <<<"$status"
}
nacre_table || fail 'the Nacre firewall table is not loaded'
! ufw_active || fail 'UFW is still active after the first deployment'
loaded=$(podman exec "$name" systemctl show -P ExecMainExitTimestampMonotonic nacre-firewall.service)
disabled=$(podman exec "$name" systemctl show -P ExecMainStartTimestampMonotonic nacre-ufw-disable.service)
((loaded > 0 && loaded <= disabled)) || fail 'UFW was disabled before the Nacre table loaded'

step 'Other makepkg runs wrap the http and https agents'
podman exec "$name" test -f /etc/makepkg.conf.d/60-nix-config.conf ||
  fail 'the deployment wrote no /etc/makepkg.conf.d/60-nix-config.conf'
agents_deployed=$(makepkg_agents) || fail 'query failed: the makepkg download agents'
mapfile -t stock <<<"$agents_before"
mapfile -t wrapped <<<"$agents_deployed"
# Each protocol that the deployment wrapped; both must be in this list.
wrapped_protocols=()
((${#stock[@]} == ${#wrapped[@]})) ||
  fail "the deployment changed the number of makepkg agents: $agents_deployed"
for index in "${!stock[@]}"; do
  agent=${stock[index]} deployed=${wrapped[index]}
  case ${agent%%::*} in
    http | https)
      # <protocol>::<interpreter> -I <program> %o <the stock agent>
      [[ $deployed != "$agent" && $deployed == "${agent%%::*}::"*" %o ${agent#*::}" ]] ||
        fail "the deployment did not wrap the makepkg agent $agent: $deployed"
      read -r interpreter _ program _ <<<"${deployed#*::}"
      probe '0 1' as_user test -x "$interpreter" ||
        fail "the wrapped makepkg agent names no executable $interpreter"
      probe '0 1' as_user test -r "$program" ||
        fail "the wrapped makepkg agent names no program $program"
      wrapped_protocols+=("${agent%%::*}")
      ;;
    *)
      [[ $deployed == "$agent" ]] ||
        fail "the deployment changed the makepkg agent $agent: $deployed"
      ;;
  esac
done
[[ " ${wrapped_protocols[*]} " == *" http "* && " ${wrapped_protocols[*]} " == *" https "* ]] ||
  fail "the makepkg agents before the deployment lack http or https: $agents_before"

step 'A manual makepkg download restarts on a slow connection'
# The first connection of the local host runs at 100 KB/s, below the limit
# of the download entry: the default configuration must restart it.
slow=$work/slow-source slow_port=18474
mkdir -p "$slow/serve" "$slow/build"
cp "$source_root/checks/container/slow_server.py" "$slow/"
head -c 8388608 /dev/urandom >"$slow/serve/blob.bin"
slow_sum=$(sha256sum "$slow/serve/blob.bin" | cut -d' ' -f1)
cat >"$slow/build/PKGBUILD" <<EOF
pkgname=nacre-slow-source
pkgver=1
pkgrel=1
pkgdesc='A source on a slow local host'
arch=(any)
source=("blob.bin::http://127.0.0.1:$slow_port/blob.bin")
sha256sums=('$slow_sum')
EOF
podman cp "$slow" "$name:/tmp/slow-source"
podman exec "$name" chown -R "$user:" /tmp/slow-source
as_user_in bash -euo pipefail -s "$adapter_python" "$slow_port" >"$work/slow-source.log" 2>&1 <<'EOF' || {
cd /tmp/slow-source
"$1" -I slow_server.py "$2" serve/blob.bin requests.log &
server=$!
trap 'kill "$server"' EXIT
ready=0
for _ in $(seq 50); do
  if (exec 3<>"/dev/tcp/127.0.0.1/$2") 2>/dev/null; then
    ready=1
    break
  fi
  sleep 0.2
done
((ready)) || {
  printf 'the slow host did not listen on port %s within 10 s\n' "$2" >&2
  exit 1
}
cd build
makepkg --verifysource
EOF
  show slow-source.log
  fail 'makepkg did not download the source of the slow host'
}
requests=$(podman exec "$name" cat /tmp/slow-source/requests.log) ||
  fail 'query failed: the requests of the slow host'
mapfile -t ranges <<<"$requests"
((${#ranges[@]} == 2)) && [[ ${ranges[0]} == - && ${ranges[1]} == bytes=*- ]] || {
  show slow-source.log
  fail "the slow download did not restart with a Range header; requests: ${requests//$'\n'/ }"
}

step 'Codex accepts the generated profile'
# The installed Codex loads the deployed profile under --strict-config and
# sends one request to a fake endpoint; the probe uses its own CODEX_HOME.
codex_profile=$home/.codex/llama-cpp.config.toml
probe '0 1' as_user test -f "$codex_profile" || fail "the deployment wrote no $codex_profile"
codex_names() { as_user find "$home/.codex" -mindepth 1 -maxdepth 1 -printf '%f\n' | sort; }
codex_before=$(codex_names) || fail "query failed: the names in $home/.codex"
podman cp "$source_root/modules/ai/tests/codex_profile.py" "$name:/tmp/codex_profile.py"
as_user "$adapter_python" /tmp/codex_profile.py /usr/bin/codex "$codex_port" "$codex_model" \
  "$codex_profile" >"$work/codex-profile.log" 2>&1 || {
  show codex-profile.log
  fail 'Codex refused the generated profile'
}
codex_after=$(codex_names) || fail "query failed: the names in $home/.codex"
[[ $codex_after == "$codex_before" ]] ||
  fail "the Codex probe changed the names in $home/.codex; new: $(comm -13 <(printf '%s\n' "$codex_before") <(printf '%s\n' "$codex_after") | tr '\n' ' ')"

step 'Repeat deployment changes nothing'
deploy repeat.log || {
  show repeat.log
  fail 'repeat deployment failed'
}
if grep -E 'converged: ' "$work/repeat.log" | grep -Ev 'converged: 0 files updated, 0 runtime actions' ||
  grep -E '^updated /' "$work/repeat.log"; then
  fail 'repeat deployment was not quiet'
fi

[[ $(as_user cat .config/vesktop/settings.json) == "$vesktop_settings" ]] ||
  fail 'the repeat deployment replaced Vesktop preferences'
[[ $(as_user cat .config/vesktop/settings/settings.json) == "$vencord_settings" ]] ||
  fail 'the repeat deployment replaced Vencord preferences'

step 'A second update builds no package again'
installed=$(podman exec "$name" pacman -Qi tree | grep '^Install Date')
deploy update-again.log --update || {
  show update-again.log
  fail 'the second update failed'
}
if grep -Fq 'Making package:' "$work/update-again.log" ||
  [[ $(podman exec "$name" pacman -Qi tree | grep '^Install Date') != "$installed" ]]; then
  show update-again.log
  fail 'the second update built a package again'
fi

step 'Plan agrees that nothing is left to change'
deploy plan.log --plan || {
  show plan.log
  fail 'plan failed'
}
# Upstream may publish packages between update and plan: available upgrades
# are information, not deployment drift.
if ! grep -Fxq 'Core plan: 0 changes.' "$work/plan.log" ||
  ! grep -Fxq 'System settings plan: 0 changes.' "$work/plan.log" ||
  grep -E '^[~+!] ' "$work/plan.log" | grep -v 'repository package upgrades available'; then
  last_log=plan.log
  fail 'plan reported changes after a converged deployment'
fi

step 'A receipt record of an unknown kind stops the deployment'
receipt=/var/lib/nix-config/arch/receipts/system.json
podman exec "$name" cp "$receipt" /tmp/system-receipt.json
podman exec "$name" sed -i '0,/"records": {/s//"records": {"ufw:allow in 22\/tcp": {"kind": "ufw", "name": "allow in 22\/tcp"},/' "$receipt"
status=0
deploy unknown-kind.log || status=$?
podman exec "$name" cp /tmp/system-receipt.json "$receipt"
if ((status == 0)) || ! grep -Fq 'this version does not know' "$work/unknown-kind.log"; then
  show unknown-kind.log
  fail 'a receipt record of an unknown kind did not stop the deployment'
fi

step 'A withdrawal generation returns its declarations to the host'
podman exec "$name" test -e /etc/nacre-container-test.conf || fail 'the declared /etc file is missing'
deploy_from "$withdrawn" withdrawn-plan.log --plan || {
  show withdrawn-plan.log
  fail 'withdrawal plan failed'
}
grep -Fq '/etc/systemd/system/nacre-firewall.service' "$work/withdrawn-plan.log" || {
  show withdrawn-plan.log
  fail 'the withdrawal plan does not list the firewall unit'
}
deploy_from "$withdrawn" withdrawn.log || {
  show withdrawn.log
  fail 'withdrawal deployment failed'
}
last_log=withdrawn.log
if probe '0 1' podman exec "$name" test -e /etc/nacre-container-test.conf ||
  probe '0 1' podman exec "$name" test -e /etc/systemd/system/nacre-demo.service ||
  probe '0 1' podman exec "$name" test -e /etc/systemd/journald.conf.d/60-nix-config.conf ||
  probe '0 1' podman exec "$name" test -e /etc/nacre-container-blob.bin ||
  probe '0 1' podman exec "$name" test -L /etc/nacre-container-link; then
  fail 'a withdrawn file stayed'
fi
if [[ $(podman exec "$name" readlink /etc/nacre-container-adopted) != /usr/share/zoneinfo/UTC ]] ||
  [[ $(podman exec "$name" stat -c %U:%G /etc/nacre-container-adopted) != "$user:wheel" ]]; then
  fail 'the adopted /etc link did not come back with its owner'
fi
if ! probe '0 2' podman exec "$name" getent passwd nacre-svc ||
  probe '0 1' podman exec "$name" test -e /etc/sysusers.d/60-nix-config.conf; then
  fail 'a withdrawn system account went away, or its sysusers file stayed'
fi
[[ $(podman exec "$name" getent shadow nacre-svc | cut -d: -f8) == 1 ]] ||
  fail 'the withdrawn system account nacre-svc is not disabled'
if probe '0 3 4' podman exec "$name" systemctl is-active --quiet nacre-demo.service; then
  fail 'the withdrawn nacre-demo.service still runs'
fi
[[ $(podman exec "$name" sysctl -n net.ipv4.ip_forward) == "$forward_before" ]] ||
  fail 'net.ipv4.ip_forward did not return to its value before Nacre'
parity second
# Whether a process listens on TCP port $1; a failed query fails the test.
listens() {
  local sockets
  sockets=$(podman exec "$name" ss -Htln "sport = :$1") || fail 'ss failed'
  [[ -n $sockets ]]
}
stock_sshd() {
  podman exec "$name" systemctl is-active --quiet sshd.service ||
    fail "the sshd from before Nacre stopped after $1"
  local config
  config=$(podman exec "$name" sshd -T) || fail 'query failed: sshd -T'
  if ! grep -qix 'port 22' <<<"$config" || grep -qix 'port 2222' <<<"$config" ||
    ! listens 22 || listens 2222; then
    fail "sshd did not return to its own configuration after $1"
  fi
}
stock_sshd withdrawal
if nacre_table || probe '0 3 4' podman exec "$name" systemctl is-active --quiet nacre-firewall.service; then
  fail 'the withdrawn firewall still runs'
fi
! ufw_active || fail 'UFW came back after the firewall withdrawal'

profile=/nix/var/nix/profiles/nix-config-system
[[ $(podman exec "$name" readlink -f "$profile") == "$withdrawn" ]] ||
  fail 'the withdrawal deployment is not the current system generation'
previous=$(podman exec "$name" readlink "$profile" | sed -E 's/-([0-9]+)-link$/ \1/' | awk '{print $2 - 1}')
[[ $(podman exec "$name" readlink -f "$profile-$previous-link") == "$deployment" ]] ||
  fail 'the previous system generation is not the full deployment'

step 'An update withdraws the package that Nacre installed'
podman exec "$name" pacman -Q tree >/dev/null || fail 'the declared package tree is missing'
deploy_from "$withdrawn" withdrawn-update.log --update || {
  show withdrawn-update.log
  fail 'withdrawal update failed'
}
if probe '0 1' podman exec "$name" pacman -Q tree; then
  last_log="withdrawn-update.log"
  fail 'the withdrawn package tree stayed'
fi
if probe '0 1' podman exec "$name" pacman -Q nacre-aur-fixture-a; then
  last_log="withdrawn-update.log"
  fail 'the withdrawn AUR package nacre-aur-fixture-a stayed'
fi

step 'Redeploy the firewall for uninstall'
deploy redeploy.log --update || {
  show redeploy.log
  fail 'redeployment failed'
}
nacre_table || fail 'the redeployed firewall table is not loaded'
listens 2222 || fail 'the redeployed sshd does not listen on 2222'

step 'Uninstall withdraws Nacre and keeps pacman usable'
deploy uninstall.log --uninstall || {
  show uninstall.log
  fail 'uninstall failed'
}
if nacre_table || probe '0 1' podman exec "$name" test -e /etc/systemd/system/nacre-firewall.service; then
  fail 'uninstall kept the Nacre firewall'
fi
! ufw_active || fail 'UFW came back after uninstall'
stock_sshd uninstall
if probe '0 1' podman exec "$name" test -e /etc/makepkg.conf.d/60-nix-config.conf; then
  fail 'uninstall kept /etc/makepkg.conf.d/60-nix-config.conf'
fi
agents_after=$(makepkg_agents) || fail 'query failed: the makepkg download agents'
[[ $agents_after == "$agents_before" ]] ||
  fail "uninstall did not restore the makepkg agents: $agents_after"
# shellcheck disable=SC2016 # The glob expands in the container.
if probe '0 1' podman exec "$name" sh -c 'set -- /nix/var/nix/profiles/nix-config-system*; test -e "$1"'; then
  fail 'uninstall kept the system generations'
fi
podman exec "$name" pacman -Q >/dev/null || fail 'pacman is unusable after uninstall'
# The mirrorlist from before Nacre equals its declaration. Uninstall must
# restore it, not remove it as a file that Nacre created.
podman exec "$name" cat /etc/pacman.d/mirrorlist 2>&1 |
  cmp -s - <(python3 "$source_root/scripts/arch_pin.py" mirrorlist) ||
  fail 'uninstall did not restore the mirrorlist from before Nacre'
if probe '0 1' podman exec "$name" pacman -Q tree; then
  fail 'uninstall kept the package tree that Nacre installed'
fi
if probe '0 1' podman exec "$name" test -e /var/lib/nix-config/arch; then fail 'uninstall kept pending state'; fi
if probe '0 1' podman exec "$name" grep -q 'BEGIN nix-config' /etc/nix/nix.conf /etc/pacman.conf; then
  fail 'uninstall kept a managed block'
fi
deploy_from "$withdrawn" uninstall-again.log --uninstall || {
  show uninstall-again.log
  fail 'second uninstall failed'
}
if grep -E '^(updated|removed|restored|withdrew|overwrote) ' "$work/uninstall-again.log"; then
  last_log=uninstall-again.log
  fail 'a second uninstall changed the host'
fi
if probe '0 1' podman exec "$name" test -e /etc/systemd/system/nacre-demo.service ||
  probe '0 3 4' podman exec "$name" systemctl is-active --quiet nacre-demo.service; then
  fail 'uninstall kept the declared nacre-demo.service'
fi

step 'Copy the source and the prerequisites of nacre install'
# The files Nix sees in this checkout, as the machine flake's nacre input.
podman exec "$name" mkdir -p /tmp/nacre-src
git -C "$source_root" ls-files -z --cached |
  tar -C "$source_root" --null -T - -c |
  podman exec -i "$name" tar -C /tmp/nacre-src -x
# The flake inputs that this host has fetched. Nix in the container then
# fetches no input source.
mapfile -t inputs < <(nix flake archive --json "$source_root" | python3 -c 'import json, sys
def paths(node):
    yield node["path"]
    for child in node.get("inputs", {}).values():
        yield from paths(child)
print(*paths(json.load(sys.stdin)), sep="\n")')
((${#inputs[@]})) || fail 'nix flake archive listed no input'
mapfile -t inputs < <(nix-store --query --requisites "${inputs[@]}")
nix-store --export "${inputs[@]}" | podman exec -i "$name" nix-store --import >/dev/null
machine=$home/.config/nacre
# A user flake from the template, pointed at that source, plus the overrides
# a rootless container needs; install then renders configuration.nix itself.
as_user mkdir -p "$machine"
sed 's#@url@#path:/tmp/nacre-src#' "$source_root/templates/machine/flake.nix" |
  sed 's#\./configuration\.nix#./configuration.nix ./container.nix#' |
  as_user_in tee "$machine/flake.nix" >/dev/null
as_user_in tee "$machine/container.nix" <"$source_root/checks/container/configuration.nix" >/dev/null
as_user_in tee "$machine/blob.bin" <"$source_root/checks/container/blob.bin" >/dev/null
# The fixture's lock: install adds only what it lacks, so CI builds fixed commits.
as_user_in tee "$machine/aur.lock" <"$source_root/checks/fixtures/aur.lock" >/dev/null
podman exec "$name" pacman -S --noconfirm --needed mkinitcpio >/dev/null
podman exec -i "$name" bash -euo pipefail -s "$(uname -r)" <<'EOF'
# The fresh install needs its own synthetic kernel prerequisites.
install -d "/usr/lib/modules/$1"
image=$(mktemp -d)
trap 'rm -rf -- "$image"' EXIT
install -m 755 /usr/bin/true "$image/init"
bsdtar --format=newc -C "$image" -cf "$image/archive.img" init
install -Dm 600 "$image/archive.img" /boot/initramfs-linux.img
EOF
nacre() {
  as_user timeout --kill-after=30 "$command_limit" nix --extra-experimental-features 'nix-command flakes' \
    run path:/tmp/nacre-src#nacre -- "$@"
}
step 'nacre install deploys a new minimal machine from the template'
# A locale without a suffix and with a modifier.
logged install.log nacre install --yes --role minimal --timezone UTC --locale sr_RS@latin \
  --snapshot "$snapshot" || {
  show install.log
  fail 'nacre install failed'
}
as_user grep -Fq 'role = "minimal";' "$machine/configuration.nix" ||
  fail 'install did not write the minimal role'
podman exec "$name" locale -a | grep -qx 'sr_RS@latin' ||
  fail 'install did not generate sr_RS@latin'
podman exec "$name" grep -qx 'LANG=sr_RS@latin' /etc/locale.conf ||
  fail 'install did not set LANG=sr_RS@latin'
as_user cat "$machine/aur.lock" | cmp -s - "$source_root/checks/fixtures/aur.lock" ||
  fail 'install changed the AUR lock of the new machine'
step 'nacre status and nacre changes read the installed machine'
nacre status >"$work/status.log" 2>&1 || {
  show status.log
  fail 'nacre status failed'
}
if grep -q 'not recorded' "$work/status.log"; then
  show status.log
  fail 'install did not record its switch'
fi
# Exits 2 unless install recorded the start of its update.
nacre changes >"$work/changes.log" 2>&1 || {
  show changes.log
  fail 'nacre changes failed'
}

step 'Store paths are unmodified'
podman exec "$name" nix-store --verify --check-contents >"$work/verify.log" 2>&1 ||
  {
    show verify.log
    fail 'store verification failed'
  }

# The test container mounts the package cache volume; one version per package keeps it small.
step 'Prune the package cache'
# The update installed pacman-contrib and uninstall removed it, so the cache
# and the synced databases still have it: no download.
podman exec "$name" bash -euo pipefail -c '
  pacman -S --noconfirm --needed pacman-contrib >/dev/null
  paccache -rk1 -c /var/cache/pacman/pkg'

step_done
printf '\ncontainer-test: passed\n'
