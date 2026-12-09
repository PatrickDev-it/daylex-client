#!/usr/bin/env bash
# A release as this host runs it, kept so that it can come back (rfc/064 §3): the code with its venvs and modules, the
# llama.cpp build, the legal library, the configuration, the units with their states and the host's scripts. The data
# (/srv/daylex, /var/lib/private) belong to no release, and the production hold is the user's: never saved, never
# removed, never put back.
#
#   snapshot.sh save NAME      keep what is installed now in /srv/daylex/snapshots/NAME, readable by root only
#   snapshot.sh restore NAME   stop the release installed now and put NAME back exactly, with the units it had enabled
#                              and running (those the hold keeps off stay off)
#
# Run it from a copy outside what it restores: /opt/daylex/src/server is part of a release.
set -euo pipefail
shopt -s nullglob
umask 077

[[ $# -eq 2 && "$1" =~ ^(save|restore)$ && "$2" =~ ^[a-z0-9][a-z0-9-]*$ ]] \
    || { echo "usage: snapshot.sh save|restore NAME" >&2; exit 2; }
[[ $EUID -eq 0 ]] || { echo "root required" >&2; exit 1; }
readonly dir="/srv/daylex/snapshots/$2"

# Every path install.sh and bootstrap.sh write, relative to / (tests/test_config.py holds the two to this list).
readonly release=(opt/daylex/api opt/daylex/bin opt/daylex/grammar opt/daylex/legal opt/daylex/modules opt/daylex/ocr
    opt/daylex/src/server etc/daylex etc/caddy/Caddyfile etc/sysctl.d/90-daylex.conf 'etc/systemd/system/daylex-*'
    'usr/local/sbin/daylex*')
# production_hold.py's file and drop-ins.
readonly hold=(etc/daylex/production-hold.json 'etc/systemd/system/daylex-*.service.d/90-daylex-production-hold.conf')

present() {  # the paths of a pattern list that are on this host now
  local pattern path
  for pattern in "$@"; do
    for path in /$pattern; do
      if [[ -e "$path" || -L "$path" ]]; then echo "${path#/}"; fi
    done
  done
}

units() {  # the units a release installed, each with its state: never one started by hand (those live in /run)
  local file name
  for file in /etc/systemd/system/daylex-*.{service,socket,timer}; do
    name=${file##*/}
    [[ $name != *@.* ]] || continue  # a template runs as the instances its socket starts
    echo "$name $(systemctl is-enabled "$name" 2>/dev/null || true) $(systemctl is-active "$name" 2>/dev/null || true)"
  done
}

save() {
  [[ ! -e "$dir" ]] || { echo "$dir exists: a snapshot is never overwritten" >&2; exit 1; }
  mkdir -p "${dir%/*}"
  mkdir "$dir.part"
  local paths
  mapfile -t paths < <(present "${release[@]}")
  tar -C / --numeric-owner --xattrs --acls "${hold[@]/#/--exclude=}" -cpf "$dir.part/release.tar" "${paths[@]}"
  units > "$dir.part/units"
  (cd "$dir.part" && sha256sum release.tar units > SHA256SUMS)
  mv "$dir.part" "$dir"
  echo "saved $dir: ${#paths[@]} paths, $(wc -l < "$dir/units") units"
}

restore() {
  [[ -f "$dir/SHA256SUMS" ]] || { echo "no snapshot $dir" >&2; exit 1; }
  (cd "$dir" && sha256sum --check --quiet SHA256SUMS)
  local name enabled active file paths held
  aside=$(mktemp -d /run/daylex-snapshot-XXXXXX)
  # The hold goes back before any unit starts, and again however the restore ends.
  trap "if [[ -f '$aside/hold.tar' ]]; then tar -C / -xpf '$aside/hold.tar'; fi; rm -rf -- '$aside'" EXIT
  while read -r name enabled active; do
    systemctl stop "$name"
    if [[ $enabled == enabled ]]; then systemctl disable --quiet "$name"; fi
  done < <(units)
  for file in /etc/systemd/system/daylex-*@.service; do
    name=${file##*/}
    systemctl stop "${name%@.service}@*.service"
  done
  mapfile -t held < <(present "${hold[@]}")
  if (( ${#held[@]} )); then tar -C / -cpf "$aside/hold.tar" "${held[@]}"; fi
  mapfile -t paths < <(present "${release[@]}")
  (cd / && rm -rf -- "${paths[@]}")
  tar -C / --numeric-owner --xattrs --acls -xpf "$dir/release.tar"
  if (( ${#held[@]} )); then tar -C / -xpf "$aside/hold.tar"; fi
  systemctl daemon-reload
  if [[ -e /etc/sysctl.d/90-daylex.conf ]]; then sysctl --quiet --load=/etc/sysctl.d/90-daylex.conf; fi
  if systemctl is-active --quiet caddy; then systemctl reload caddy; fi
  while read -r name enabled active; do
    if [[ $enabled == enabled ]]; then systemctl enable --quiet "$name"; fi
  done < "$dir/units"
  while read -r name enabled active; do
    if [[ $active == active ]]; then systemctl start "$name"; fi
  done < "$dir/units"
  echo "restored $dir; hold: ${#held[@]} file(s) left as they were"
}

"$1"
