#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
if [[ $EUID -ne 0 ]]; then
  echo 'Uruchom przez sudo: skrypt ustawia właściciela katalogów kontenera.' >&2
  exit 1
fi
install -d -m 700 data backups
install -d -m 700 -o 1000 -g 1000 data/config data/cache
if [[ ! -e data/config/settings.json ]]; then
  install -m 600 -o 1000 -g 1000 settings.example.json data/config/settings.json
fi
docker compose config --quiet
echo 'Konfiguracja gotowa. Start: docker compose up -d'
