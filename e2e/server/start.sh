#!/usr/bin/env bash
# Linux RustDesk peer for the emulator: the 1.5.5 release deb in a container, direct IP on 21118,
# permanent password. Its screen is covered by clicks.py, which records the clicks that arrive.
set -eu
D=$GITHUB_WORKSPACE/e2e/server
cp "$GITHUB_WORKSPACE"/apk/*.deb "$D/rustdesk.deb"
docker build -q -t rdsrv "$D"
PW=$(head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 14)
echo "::add-mask::$PW"
printf '%s' "$PW" > "$RUNNER_TEMP/pw"
docker run -d --name srv --cap-add NET_ADMIN --shm-size 512m -p 21118:21118 rdsrv sleep infinity >/dev/null
U="docker exec -u ubuntu -e HOME=/home/ubuntu -w /home/ubuntu"
$U srv sh -c "mkdir -p ~/.config/rustdesk && printf \"password = '%s'\n\" '$PW' > ~/.config/rustdesk/RustDesk.toml && printf \"[options]\ndirect-server = 'Y'\ncustom-rendezvous-server = '127.0.0.1'\nverification-method = 'use-permanent-password'\napprove-mode = 'password'\n\" > ~/.config/rustdesk/RustDesk2.toml"
$U -d srv sh -c 'Xvfb :0 -screen 0 1280x800x24 -ac >/tmp/xvfb.log 2>&1'
sleep 2
$U -d -e DISPLAY=:0 srv sh -c 'openbox >/tmp/openbox.log 2>&1'
$U -e DISPLAY=:0 srv xsetroot -solid '#2f6db5'
$U -d -e DISPLAY=:0 srv sh -c 'python3 /opt/clicks.py /tmp/clicks.log >/tmp/clicks.out 2>&1'
sleep 3
# The recorder sees a click made on the X server: without this the taps of the test prove nothing.
$U -e DISPLAY=:0 srv xdotool mousemove 300 200 click 1
sleep 1
$U srv cat /tmp/clicks.log || true
[ "$($U srv sh -c 'grep -c " press 1 300 200" /tmp/clicks.log')" = 1 ] || { echo "the click recorder did not log the click"; $U srv cat /tmp/clicks.out; exit 1; }
$U srv sh -c ': > /tmp/clicks.log; touch /tmp/clicks.log.clear'
$U -d -e DISPLAY=:0 srv sh -c 'dbus-launch --exit-with-session rustdesk --server >/tmp/server.log 2>&1'
for i in $(seq 1 40); do
  docker exec srv sh -c 'cat /proc/net/tcp /proc/net/tcp6' | grep -q ':527E .* 0A ' && break
  sleep 1
done
docker exec srv sh -c 'cat /proc/net/tcp /proc/net/tcp6' | grep -q ':527E .* 0A ' && echo "server listening on 21118" || { echo "server NOT listening"; docker exec srv tail -20 /tmp/server.log; exit 1; }
timeout 5 bash -c 'exec 3<>/dev/tcp/127.0.0.1/21118' && echo "reachable from the runner on 127.0.0.1:21118"
