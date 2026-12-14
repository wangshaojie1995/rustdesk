#!/bin/bash
# macOS fast-user-switching config sync e2e on a GitHub runner: the installed service and the
# runner user's --server, while another uid (502) owns /dev/console as it would after a switch to
# a second user, plus the real login window and /dev/console stuck on root (#17489).
# usage: run.sh <RustDesk.app> <variant>
set -u
SRC_APP="$1"
VARIANT="$2"
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="${RUNNER_TEMP:-/tmp}/rfus"
OUT="$WORK/out"
mkdir -p "$WORK/state" "$OUT" "$WORK/clihome"
for f in consoleprobe.swift logs.pub.pem; do [ -s "$HERE/$f" ] || { echo "missing $f"; exit 1; }; done
UID_=$(id -u)
OTHER_UID=502
APP=/Applications/RustDesk.app
SVC_LABEL=com.carriez.RustDesk_service
AGT_LABEL=com.carriez.RustDesk_server
DAEMON_PLIST=/Library/LaunchDaemons/$SVC_LABEL.plist
AGENT_PLIST=/Library/LaunchAgents/$AGT_LABEL.plist
USER_PREFS="$HOME/Library/Preferences/com.carriez.RustDesk"
ROOT_PREFS=/var/root/Library/Preferences/com.carriez.RustDesk
USER_LOGS="$HOME/Library/Logs/RustDesk"
ROOT_LOGS=/var/root/Library/Logs/RustDesk
SUMMARY="$OUT/summary.txt"
PROBE="$WORK/consoleprobe"
# A config change made through the user's --server shows up in root's copy only if it was synced.
KEY=api-server
echo "1970-01-01 00:00:00" >"$WORK/state/mark"

step() { echo; echo "=================== $(date +%T) $*"; }

# Throwaway password, written before the first start (AGENTS.md e2e rules); never printed.
write_user_prefs() {
  mkdir -p "$USER_PREFS"
  echo "password = '$(openssl rand -hex 12)'" >"$USER_PREFS/RustDesk.toml"
  {
    echo "[options]"
    echo "direct-server = 'Y'"
    echo "custom-rendezvous-server = '127.0.0.1'"
    echo "$KEY = 'http://127.0.0.1:1'"
  } >"$USER_PREFS/RustDesk2.toml"
}

# What install.scpt does, plus the agent load the GUI performs after it.
install_services() {
  sudo "$APP/Contents/MacOS/service" --write-plists
  sudo mkdir -p "$ROOT_PREFS"
  sudo cp -f "$USER_PREFS/RustDesk.toml" "$USER_PREFS/RustDesk2.toml" "$ROOT_PREFS/"
  sudo launchctl bootout system/$SVC_LABEL 2>/dev/null || true
  sudo launchctl bootstrap system "$DAEMON_PLIST"
  launchctl bootstrap gui/"$UID_" "$AGENT_PLIST" 2>/dev/null ||
    sudo launchctl bootstrap gui/"$UID_" "$AGENT_PLIST"
}

wait_ready() {
  local i
  for i in $(seq 1 60); do
    if [ -S /tmp/RustDesk-service/ipc_service ] && [ -S /tmp/RustDesk-"$UID_"/ipc ]; then
      echo "sockets ready after ${i}s"
      return 0
    fi
    sleep 1
  done
  echo "sockets not ready after 60s"
  return 1
}

# The update script restarts the agent of every logged-in user the same way.
restart_server() {
  launchctl kickstart -k gui/"$UID_"/$AGT_LABEL 2>/dev/null ||
    sudo launchctl kickstart -k gui/"$UID_"/$AGT_LABEL
}

logfiles() {
  sudo find "$USER_LOGS" "$ROOT_LOGS" -type f -name '*.log' 2>/dev/null | sort
}

# flexi_logger renames rCURRENT on every start, so select lines by timestamp, not offset.
snap() {
  date '+%Y-%m-%d %H:%M:%S' >"$WORK/state/mark"
}

newlines() {
  local f tag mark
  mark=$(cat "$WORK/state/mark" 2>/dev/null)
  logfiles | while read -r f; do
    tag=$(echo "$f" | sed -e "s|$HOME|~|" -e 's|/Library/Logs/RustDesk||')
    sudo cat "$f" | awk -v m="$mark" -v t="$tag" '/^\[/ { keep = substr($0, 2, 19) >= m } keep { print "[" t "] " $0 }'
  done
}

opt_value() {
  sudo cat "$1/RustDesk2.toml" 2>/dev/null | sed -n "s/^$KEY = '\(.*\)'$/\1/p" | sed 's|http://127.0.0.1:||'
}

# Root's CLI reaches the only running --server, the runner user's, whoever has the console.
# The CLI caches the options it sets in the config under its HOME. macOS sudo keeps the caller's
# HOME, which makes the user's own file root-owned (checked separately in step 4), and -H would
# write root's copy directly. A scratch HOME keeps both copies to what sync does.
set_value() {
  echo "set $KEY = :$1 -> $(sudo env HOME="$WORK/clihome" "$APP/Contents/MacOS/RustDesk" --option "$KEY" "http://127.0.0.1:$1" 2>&1 | tail -1)"
  prefs_owners
}

prefs_owners() {
  echo "user prefs: $(cd "$USER_PREFS" && stat -f '%N=%u:%Lp' RustDesk.toml RustDesk2.toml 2>&1 | tr '\n' ' ')"
}

console_user() {
  printf 'show State:/Users/ConsoleUser\n' | scutil | awk '/^  (Name|UID) :/ {printf "%s=%s ", $1, $3}'
}

console_line() {
  echo "console: owner=$(stat -f '%u' /dev/console) scutil=[$(console_user)]"
}

# Counts only: the RESULT lines go to the public job log and summary.txt.
report() {
  local label=$1 new="$WORK/state/new-$1.txt"
  newlines >"$new"
  cp "$new" "$OUT/new-$label.txt"
  local starts fail ok skip push rej crej paused resumed
  starts=$(grep -c 'tries of ipc service connection: 30' "$new")
  fail=$(grep -c 'initial config sync from root failed' "$new")
  ok=$(grep -cE 'sync config from root|root config is empty' "$new")
  skip=$(grep -c 'skipped config sync' "$new")
  push=$(grep -c 'config updated, sync to root' "$new")
  rej=$(grep -c 'Rejected unauthorized connection on protected service-scoped IPC' "$new")
  crej=$(grep -cE 'Configuration sync rejected|sync config to root failed' "$new")
  paused=$(grep -c 'another session has the console, config sync waits' "$new")
  resumed=$(grep -c 'back at the console, syncing config with root' "$new")
  echo "RESULT $VARIANT [$label] $(console_line) user=:$(opt_value "$USER_PREFS") root=:$(opt_value "$ROOT_PREFS") server_starts=$starts initial_sync_failed=$fail synced=$ok skipped=$skip pushed=$push root_rejected=$rej client_errors=$crej paused=$paused resumed=$resumed" |
    tee -a "$SUMMARY"
  snap
}

step "environment ($VARIANT)"
sw_vers
echo "uid=$UID_ user=$(id -un)"
console_line
swiftc -O -o "$PROBE" "$HERE/consoleprobe.swift" 2>&1 | tail -3
"$PROBE" once

step "install"
write_user_prefs
ditto "$SRC_APP" "$APP"
install_services
wait_ready
sleep 25
report install
set_value 2
sleep 5
report normal-change

# #17489: /dev/console stuck on root while the session record still says the runner user. Master
# (with #17589) takes the session user then; the FUS fix must keep syncing, not wait as if away.
step "0. /dev/console stuck on root, session record still the runner user"
sudo chown 0 /dev/console
console_line
sleep 2
set_value 20
sleep 10
report stuck-root-change
restart_server
sleep 40
report stuck-root-restart
set_value 21
sleep 5
report stuck-root-change-after-restart
sudo chown "$UID_" /dev/console
console_line
sleep 5
report stuck-root-restored

step "1. synced server, console handed to uid $OTHER_UID, change made through the runner user's server"
sudo chown "$OTHER_UID" /dev/console
console_line
sleep 2
set_value 3
sleep 10
report other-user-change
sudo chown "$UID_" /dev/console
console_line
sleep 5
report back-after-change

step "2. server restarted while uid $OTHER_UID has the console (as after an update)"
sudo chown "$OTHER_UID" /dev/console
console_line
restart_server
sleep 190
report restart-while-away
sudo chown "$UID_" /dev/console
console_line
sleep 15
report back-after-restart
set_value 4
sleep 5
report change-after-back

step "3. real login window (fast user switch) with a synced server"
restart_server
sleep 25
report resynced-before-login-window
sudo defaults write /Library/Preferences/.GlobalPreferences MultipleSessionEnabled -bool true
"$PROBE" fus
sleep 5
"$PROBE" once
console_line
set_value 5
sleep 10
report login-window-change

step "4. root CLI under plain sudo, which keeps HOME=$HOME (back at the console first)"
sudo chown "$UID_" /dev/console
echo "HOME under sudo: $(sudo sh -c 'echo $HOME')"
prefs_owners
echo "set $KEY = :6 -> $(sudo "$APP/Contents/MacOS/RustDesk" --option "$KEY" "http://127.0.0.1:6" 2>&1 | tail -1)"
prefs_owners
sleep 5
report plain-sudo-option
restart_server
sleep 25
prefs_owners
report plain-sudo-then-restart

step "pack the logs (encrypted)"
cd "$OUT" && tar -cf "$WORK/logs.tar" new-*.txt && rm -f new-*.txt
openssl rand -hex 32 >"$WORK/k"
openssl enc -aes-256-cbc -pbkdf2 -salt -pass file:"$WORK/k" -in "$WORK/logs.tar" -out "$OUT/logs.tar.enc"
openssl pkeyutl -encrypt -pubin -inkey "$HERE/logs.pub.pem" -in "$WORK/k" -out "$OUT/logs.key.enc"
rm -f "$WORK/k" "$WORK/logs.tar"
echo
cat "$SUMMARY"
