#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/.."
install -d -m 700 backups
if [[ ! -d data/config ]]; then
  echo 'Brak data/config; najpierw uruchom scripts/init.sh.' >&2
  exit 1
fi
running=$(docker compose ps --status running -q miner)
if [[ -n "$running" ]]; then
  trap 'docker compose start miner >/dev/null' EXIT
  docker compose stop miner >/dev/null
fi
archive="backups/wot-v2-$(date -u +%Y%m%dT%H%M%SZ).tar.gz"
tar -czf "$archive" compose.yaml Dockerfile requirements.txt requirements.lock \
  settings.example.json app vendor scripts ops watch startapp.sh data
echo "$archive (zawiera dane sesji Twitch; przechowuj prywatnie)"
