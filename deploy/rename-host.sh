#!/usr/bin/env bash
set -Eeuo pipefail

self=$(realpath "$0")
readonly self
readonly journal=/var/backups/daylex-rename
readonly map='s/paperagent_server/daylex_server/g; s/PAPERAGENT_/DAYLEX_/g; s/PaperAgent/Daylex/g; s/paperagent/daylex/g'
readonly units=/etc/systemd/system
readonly api=/opt/daylex/api
readonly dirs=(/opt/paperagent:/opt/daylex /etc/paperagent:/etc/daylex /srv/paperagent:/srv/daylex
  /var/lib/private/paperagent:/var/lib/private/daylex /var/lib/private/paperagent-staging:/var/lib/private/daylex-staging
  /var/log/private/paperagent:/var/log/private/daylex /var/lib/paperagent-eval:/var/lib/daylex-eval)
readonly links=(/var/lib/paperagent:private/paperagent /var/lib/paperagent-staging:private/paperagent-staging
  /var/log/paperagent:private/paperagent)
readonly host_files=(/usr/local/sbin/daylex-maintenance /usr/local/lib/daylex-release/deploy-server.py
  /usr/local/lib/daylex-admin-release/receive.py "$units/daylex-maintenance-end.service")
readonly host_renames=(/etc/sysctl.d/90-paperagent.conf /etc/modules-load.d/paperagent-bbr.conf)
readonly volatile='source inFlightRequests activeRuns generating queued'

note() { echo "rename-host: $*"; }
die() { echo "rename-host: $*" >&2; exit 1; }
renamed() { sed "$map" <<< "$1"; }
begin() { echo "$1" >> "$journal/steps"; note "$1"; }
old_units() { find "$units" -maxdepth 1 -name 'paperagent-*' \( -name '*.service' -o -name '*.timer' -o -name '*.d' \) \
  -printf '%f\n' | sort; }
recorded() {
  [[ -f "$journal/state" ]] || return 0
  awk -v f="$1" -v v="$2" -v s="${3:-}" '(v == "any" || $f == v) && substr($1, length($1) - length(s) + 1) == s {
    print $1 }' "$journal/state"
}
existing() { local path; for path; do if [[ -e "$path" || -L "$path" ]]; then printf '%s\n' "$path"; fi; done; }
keep() {
  local name=$1 present
  shift
  mapfile -t present < <(existing "$@")
  if ((${#present[@]})); then tar -czf "$journal/$name.tar.gz" --absolute-names "${present[@]}"; fi
}
put_back() { if [[ -f "$journal/$1.tar.gz" ]]; then tar -xzf "$journal/$1.tar.gz" --absolute-names; fi; }
save() { local path; for path; do if [[ -e "$path" || -L "$path" ]]; then cp -a --parents "$path" "$journal/files/"; fi; done; }
restore() { local path; for path; do if [[ -e "$journal/files$path" ]]; then cp -a "$journal/files$path" "$path"; fi; done; }

stable_health() {
  curl -fsS -m 5 http://127.0.0.1:8787/health | python3 -c '
import json, sys
health = json.load(sys.stdin)
for key in sys.argv[1].split():
    health.pop(key, None)
print(json.dumps(health, sort_keys=True))' "$volatile"
}

answers() {
  local health status platform
  health=$(curl -fsS -m 5 http://127.0.0.1:8787/health) || { note "the API does not answer"; return 1; }
  [[ "$health" == *'"ok":true'* && "$health" == *'"activeRuns":0'* ]] || { note "the API: $health"; return 1; }
  status=$(curl -fsS -m 10 https://api.daylex.it/v1/client/status) || { note "the public status does not answer"; return 1; }
  [[ "$status" == *'"maintenance":true'* ]] || { note "production is not in maintenance"; return 1; }
  for platform in windows macos linux; do
    curl -fsS -m 10 -o /dev/null "https://api.daylex.it/updates/$platform.json" \
      || { note "the $platform update is not served"; return 1; }
  done
  curl -fsS -m 10 -o /dev/null -H 'Host: admin.daylex.it' http://127.0.0.1:8787/admin \
    || { note "the admin console does not answer"; return 1; }
}

fingerprint() {
  local unit
  {
    find /opt/paperagent /srv/paperagent /var/lib/private/paperagent /var/lib/private/paperagent-staging \
      /var/log/private/paperagent /var/lib/paperagent-eval -maxdepth 2 ! -name '*-wal' ! -name '*-shm' \
      ! -name '*-journal' -printf '%p %m %U %G %l\n' || true
    find /opt/paperagent/api /opt/paperagent/bin /opt/paperagent/retrieval/src /opt/paperagent/src \
      /srv/paperagent/backups "${links[@]%%:*}" \( -name venv -o -name 'llama.cpp-*' -o -name __pycache__ \) -prune \
      -o -printf '%p %m %U %G %s %l\n' || true
    find /etc/paperagent /opt/paperagent/api /opt/paperagent/bin /opt/paperagent/retrieval/src \
      /opt/paperagent/retrieval/venv /opt/paperagent/src/paper_agent_server /opt/paperagent/src/llama.cpp-*/build/bin \
      /opt/paperagent/legal/LEGAL-SOURCES.md -name __pycache__ -prune -o -type f -print0 | sort -z \
      | xargs -0 sha256sum || true
    find "$units" /etc/sudoers.d /etc/sysctl.d /etc/modules-load.d /usr/local/sbin -maxdepth 2 \
      -printf '%p %m %l\n' || true
    sha256sum /etc/subuid /etc/subgid /etc/caddy/Caddyfile "${host_files[@]}" /etc/sudoers.d/* /etc/sysctl.d/* \
      /etc/modules-load.d/* "$units"/paperagent-*.* "$units"/paperagent-*/* || true
    getent passwd paperagent paperagent-watchdog daylex daylex-watchdog || true
    getent group paperagent paperagent-watchdog paperagent-workers daylex daylex-watchdog daylex-workers users || true
    stat -c '%n %U %G %a' /home/*
    for unit in $(old_units); do
      if [[ "$unit" != *.d ]]; then echo "$unit $(systemctl is-enabled "$unit" 2>/dev/null || true)"; fi
    done
  } 2>/dev/null | sort
}

same_code() {
  local bundle=$1 scratch differs=0
  scratch=$(mktemp -d /var/tmp/rename-host.XXXXXX)
  tar -xzf "$bundle" -C "$scratch" daylex_server
  cp -a /opt/paperagent/api/paperagent_server "$scratch/live"
  find "$scratch" -name __pycache__ -prune -exec rm -rf {} +
  rm -f "$scratch/live/admin_dist"
  grep -rIil paperagent "$scratch/live" | xargs -r sed -i "$map"
  diff -rq "$scratch/live" "$scratch/daylex_server" >&2 || differs=1
  rm -rf "$scratch"
  return "$differs"
}

preflight() {
  local bundle=$1 problems=() path name
  [[ "$(id -u)" == 0 ]] || die "run as root"
  if [[ ! -s "$bundle" ]] || ! tar -tzf "$bundle" daylex_server/app.py deploy/daylex.sh >/dev/null 2>&1; then
    problems+=("$bundle is not a renamed server archive")
  elif ! same_code "$bundle"; then
    problems+=("the bundle's daylex_server is not the live API renamed")
  fi
  for path in "${dirs[@]#*:}" /var/lib/daylex /var/lib/daylex-staging /var/log/daylex /home/daylex \
      /opt/paperagent/src/server /opt/paperagent/api/daylex_server; do
    if [[ -e "$path" || -L "$path" ]]; then problems+=("$path already exists"); fi
  done
  for path in /opt/paperagent /etc/paperagent /srv/paperagent /var/lib/private/paperagent /etc/sudoers.d/paperagent; do
    if [[ ! -e "$path" ]]; then problems+=("$path is missing"); fi
  done
  if [[ -e "$journal" ]]; then problems+=("$journal exists: a run began; roll it back, or remove it"); fi
  if [[ -n "$(find "$units" -maxdepth 1 -name 'daylex-api*' -print -quit)" ]]; then problems+=("daylex units exist"); fi
  for name in daylex daylex-watchdog; do
    if getent passwd "$name" >/dev/null; then problems+=("the user $name exists"); fi
  done
  for name in daylex daylex-watchdog daylex-workers; do
    if getent group "$name" >/dev/null; then problems+=("the group $name exists"); fi
  done
  if pgrep -u paperagent >/dev/null; then problems+=("the user paperagent has processes: usermod would refuse"); fi
  if ! command -v patchelf >/dev/null; then problems+=("patchelf is not installed"); fi
  if ! caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1; then
    problems+=("caddy refuses today's Caddyfile: its check would prove nothing")
  fi
  if ! answers; then problems+=("the host does not answer as it should before the move"); fi
  if ((${#problems[@]})); then printf 'rename-host: cannot run: %s\n' "${problems[@]}" >&2; return 1; fi
  note "ready: $(old_units | wc -l) unit files and drop-in folders; the bundle is the live API renamed"
}

record() {
  mkdir -m 0700 "$journal"
  mkdir "$journal/units" "$journal/files" "$journal/before" "$journal/elf"
  begin record
  local unit
  cp -a "$units"/paperagent-* "$journal/units/"
  for unit in $(old_units); do
    if [[ "$unit" != *.d ]]; then
      echo "$unit $(systemctl is-enabled "$unit" 2>/dev/null || true) $(systemctl is-active "$unit" 2>/dev/null || true)"
    fi
  done > "$journal/state"
  save /etc/sudoers.d/paperagent /etc/subuid /etc/subgid /etc/caddy/Caddyfile "${host_files[@]}" "${host_renames[@]}"
  readlink /usr/local/sbin/daylex > "$journal/cli-link" || true
  stable_health > "$journal/health"
  fingerprint > "$journal/fingerprint"
}

stop_all() {
  begin stop
  if systemctl is-active --quiet paperagent-eval.service; then
    touch "$journal/eval-was-running"
    systemctl stop paperagent-eval.service
  fi
  local timers services
  mapfile -t timers < <(recorded 3 any .timer)
  mapfile -t services < <(recorded 3 any .service)
  if ((${#timers[@]})); then systemctl stop "${timers[@]}"; fi
  if ((${#services[@]})); then systemctl stop "${services[@]}"; fi
}

move_dirs() {
  begin dirs
  local pair link
  for pair in "${dirs[@]}"; do
    if [[ -e "${pair%%:*}" ]]; then mv -T "${pair%%:*}" "${pair#*:}"; fi
  done
  for link in "${links[@]}"; do
    if [[ -L "${link%%:*}" ]]; then
      ln -sfn "$(renamed "${link#*:}")" "$(renamed "${link%%:*}")"
      rm "${link%%:*}"
    fi
  done
}
undo_dirs() {
  local pair link
  for link in "${links[@]}"; do
    if [[ -L "$(renamed "${link%%:*}")" ]]; then
      ln -sfn "${link#*:}" "${link%%:*}"
      rm "$(renamed "${link%%:*}")"
    fi
  done
  for pair in "${dirs[@]}"; do
    if [[ -e "${pair#*:}" && ! -e "${pair%%:*}" ]]; then mv -T "${pair#*:}" "${pair%%:*}"; fi
  done
}

configure() {
  begin config
  local files path
  mapfile -t files < <(existing /etc/daylex/*.env /etc/daylex/*.properties /opt/daylex/legal/LEGAL-SOURCES.md)
  keep config "${files[@]}"
  sed -i "$map" "${files[@]}"
  for path in "${host_renames[@]}"; do
    if [[ -e "$path" ]]; then
      cp -a "$path" "$(renamed "$path")"
      sed -i "$map" "$(renamed "$path")"
      rm "$path"
    fi
  done
}
undo_config() {
  local path
  put_back config
  for path in "${host_renames[@]}"; do
    if [[ -e "$journal/files$path" ]]; then
      restore "$path"
      rm -f "$(renamed "$path")"
    fi
  done
}

venvs() {
  begin venvs
  local files show site
  mapfile -t files < <(grep -rIl --exclude='*.pyc' /opt/paperagent "$api/venv" /opt/daylex/retrieval/venv || true)
  keep venvs "${files[@]}"
  if ((${#files[@]})); then sed -i 's#/opt/paperagent#/opt/daylex#g' "${files[@]}"; fi
  show=$("$api/venv/bin/python" -m pip show -f paperagent-server 2>/dev/null || true)
  site=$(sed -n 's/^Location: //p' <<< "$show")
  mapfile -t files < <(sed -n '/^Files:/,$p' <<< "$show" | tail -n +2 | sed "s#^ *#$site/#" | xargs -r realpath -m)
  keep pip "${files[@]}"
  if ((${#files[@]})); then
    "$api/venv/bin/python" -m pip uninstall --quiet --yes --disable-pip-version-check paperagent-server
  fi
}
undo_venvs() { put_back pip; put_back venvs; }

code() {
  begin code
  local bundle=$1 retrieval=/opt/daylex/retrieval/src link path
  mkdir -p "$journal/bundle"
  tar -xzf "$bundle" -C "$journal/bundle"
  link=$(readlink "$api/paperagent_server/admin_dist" || true)
  for path in "$api/paperagent_server" "$api/paperagent_server.egg-info" "$api/build" "$api/pyproject.toml" \
      /opt/daylex/src/paper_agent_server; do
    if [[ -e "$path" ]]; then mv -T "$path" "$journal/before/${path##*/}"; fi
  done
  cp -a "$journal/bundle/daylex_server" "$api/daylex_server"
  cp -a "$journal/bundle/pyproject.toml" "$api/pyproject.toml"
  if [[ -n "$link" ]]; then
    rm -rf "$api/daylex_server/admin_dist"
    ln -s "$(renamed "$link")" "$api/daylex_server/admin_dist"
  fi
  chmod -R u=rwX,go=rX "$api/daylex_server"
  "$api/venv/bin/python" -m compileall -q "$api/daylex_server" >/dev/null
  mkdir -p /opt/daylex/src/server
  tar -xzf "$bundle" -C /opt/daylex/src/server
  if [[ -d "$retrieval/paperagent_server" ]]; then
    keep retrieval "$retrieval"
    find "$retrieval" -name __pycache__ -prune -exec rm -rf {} +
    grep -rIil paperagent "$retrieval" | xargs -r sed -i "$map"
    find "$retrieval" -depth -name '*paperagent*' -execdir bash -c 'mv -T "$1" "$(sed "$2" <<< "$1")"' _ {} "$map" \;
  fi
}
undo_code() {
  local retrieval=/opt/daylex/retrieval/src path name
  if [[ -f "$journal/retrieval.tar.gz" ]]; then
    rm -rf "$retrieval"
    put_back retrieval
  fi
  rm -rf /opt/daylex/src/server "$api/daylex_server"
  for path in "$journal"/before/*; do
    [[ -e "$path" ]] || continue
    name=${path##*/}
    if [[ "$name" == paper_agent_server ]]; then
      rm -rf "/opt/daylex/src/$name"
      mv -T "$path" "/opt/daylex/src/$name"
    else
      rm -rf "${api:?}/$name"
      mv -T "$path" "$api/$name"
    fi
  done
}

programs() {
  begin programs
  local bin=/opt/daylex/bin elf path
  keep programs "$bin/daylex" "$bin/backup" "$bin/gpu-priority"
  for elf in "$bin"/* /opt/daylex/src/llama.cpp-*/build/bin/*; do
    if [[ -f "$elf" && ! -L "$elf" ]] && path=$(patchelf --print-rpath "$elf" 2>/dev/null) \
        && [[ "$path" == *paperagent* ]]; then
      cp -a --parents "$elf" "$journal/elf/"
      # shellcheck disable=SC2016
      patchelf --set-rpath '$ORIGIN' "$elf"
    fi
  done
  install -m 0755 "$journal/bundle/deploy/daylex.sh" "$bin/daylex"
  install -m 0755 "$journal/bundle/deploy/backup.sh" "$bin/backup"
  install -m 0755 "$journal/bundle/deploy/gpu-priority.sh" "$bin/gpu-priority"
  ln -sfn "$bin/daylex" /usr/local/sbin/daylex
}
undo_programs() {
  if [[ -d "$journal/elf/opt" ]]; then cp -a "$journal/elf/opt/." /opt/; fi
  put_back programs
  if [[ -s "$journal/cli-link" ]]; then ln -sfn "$(cat "$journal/cli-link")" /usr/local/sbin/daylex; fi
}

install_units() {
  begin units
  local unit new
  for unit in $(old_units); do
    new="$units/$(renamed "$unit")"
    rm -rf "$new"
    cp -a "$units/$unit" "$new"
    if [[ -d "$new" ]]; then sed -i "$map" "$new"/*; else sed -i "$map" "$new"; fi
  done
  for unit in $(recorded 2 enabled); do systemctl disable --quiet "$unit"; done
  for unit in "$units"/paperagent-*; do
    if [[ -e "$unit" ]]; then rm -rf "$unit"; fi
  done
  sed -i "$map" "${host_files[@]}"
  systemctl daemon-reload
  for unit in $(recorded 2 enabled); do systemctl enable --quiet "$(renamed "$unit")"; done
}
undo_units() {
  local unit
  for unit in $(recorded 2 enabled); do
    if [[ -e "$units/$(renamed "$unit")" ]]; then systemctl disable --quiet "$(renamed "$unit")"; fi
  done
  for unit in "$journal"/units/*; do
    rm -rf "${units:?}/$(renamed "${unit##*/}")" "${units:?}/${unit##*/}"
    cp -a "$unit" "$units/"
  done
  restore "${host_files[@]}"
  systemctl daemon-reload
  for unit in $(recorded 2 enabled); do systemctl enable --quiet "$unit"; done
}

caddy_config() {
  begin caddy
  sed "$map" /etc/caddy/Caddyfile > "$journal/Caddyfile.new"
  caddy validate --config "$journal/Caddyfile.new" --adapter caddyfile >/dev/null 2>&1 \
    || { note "caddy refuses the renamed Caddyfile"; return 1; }
  cat "$journal/Caddyfile.new" > /etc/caddy/Caddyfile
  systemctl reload caddy
}
undo_caddy() { restore /etc/caddy/Caddyfile; systemctl reload caddy; }

accounts() {
  begin accounts
  sed "$map" /etc/sudoers.d/paperagent > /etc/sudoers.d/daylex.new
  chmod 0440 /etc/sudoers.d/daylex.new
  visudo -cqf /etc/sudoers.d/daylex.new
  mv /etc/sudoers.d/daylex.new /etc/sudoers.d/daylex
  usermod -l daylex -d /home/daylex -m paperagent
  groupmod -n daylex paperagent
  usermod -l daylex-watchdog -d /home/daylex-watchdog paperagent-watchdog
  groupmod -n daylex-watchdog paperagent-watchdog
  groupmod -n daylex-workers paperagent-workers
  sed -i 's/^paperagent:/daylex:/' /etc/subuid /etc/subgid
  rm /etc/sudoers.d/paperagent
}
undo_accounts() {
  if getent group daylex-workers >/dev/null; then groupmod -n paperagent-workers daylex-workers; fi
  if getent group daylex-watchdog >/dev/null; then groupmod -n paperagent-watchdog daylex-watchdog; fi
  if getent passwd daylex-watchdog >/dev/null; then
    usermod -l paperagent-watchdog -d /home/paperagent-watchdog daylex-watchdog
  fi
  if getent group daylex >/dev/null; then groupmod -n paperagent daylex; fi
  if getent passwd daylex >/dev/null; then usermod -l paperagent -d /home/paperagent -m daylex; fi
  restore /etc/sudoers.d/paperagent /etc/subuid /etc/subgid
  rm -f /etc/sudoers.d/daylex /etc/sudoers.d/daylex.new
}

relink() {
  begin links
  local link target new
  while IFS= read -r -d '' link; do
    target=$(readlink "$link")
    new=$(sed -E 's#^/(opt|srv|etc|home)/paperagent(/|$)#/\1/daylex\2#; s#^/var/(lib|log)/(private/)?paperagent#/var/\1/\2daylex#' \
      <<< "$target")
    if [[ "$new" != "$target" ]]; then
      printf '%s\t%s\n' "$link" "$target" >> "$journal/links"
      ln -sfn "$new" "$link"
    fi
  done < <(find /opt/daylex /srv/daylex /etc/daylex /home/daylex /usr/local /var/lib/private/daylex -xdev -type l \
    -lname '*paperagent*' -print0)
}
undo_relink() {
  local link target
  if [[ -f "$journal/links" ]]; then
    while IFS=$'\t' read -r link target; do ln -sfn "$target" "$link"; done < "$journal/links"
  fi
}

archives() {
  begin archives
  local archive name dir=/srv/daylex/backups
  for archive in "$dir"/paperagent-*.tar.gz; do
    [[ -f "$archive" ]] || continue
    name=${archive##*/}
    echo "$name" >> "$journal/archives"
    if [[ -f "$archive.sha256" ]]; then
      sed "s/  $name\$/  $(renamed "$name")/" "$archive.sha256" > "$dir/$(renamed "$name").sha256"
      rm "$archive.sha256"
    fi
    mv "$archive" "$dir/$(renamed "$name")"
  done
}
undo_archives() {
  local name dir=/srv/daylex/backups
  [[ -f "$journal/archives" ]] || return 0
  while read -r name; do
    if [[ -f "$dir/$(renamed "$name")" ]]; then mv "$dir/$(renamed "$name")" "$dir/$name"; fi
    if [[ -f "$dir/$(renamed "$name").sha256" ]]; then
      sed "s/  $(renamed "$name")\$/  $name/" "$dir/$(renamed "$name").sha256" > "$dir/$name.sha256"
      rm "$dir/$(renamed "$name").sha256"
    fi
  done < "$journal/archives"
}

start_all() {
  begin start
  local unit before after
  for unit in $(recorded 3 active .service); do systemctl start "$(renamed "$unit")"; done
  for unit in $(recorded 3 active .timer); do systemctl start "$(renamed "$unit")"; done
  for _ in $(seq 1 150); do
    if [[ "$(curl -fsS -m 2 http://127.0.0.1:8787/health 2>/dev/null || true)" == *'"ok":true'* ]]; then break; fi
    sleep 2
  done
  answers
  before=$(cat "$journal/health")
  after=$(stable_health)
  if [[ "$after" != "$before" ]]; then
    note "/health before: $before"
    note "/health after:  $after"
    return 1
  fi
  for unit in $(recorded 3 active); do
    systemctl is-active --quiet "$(renamed "$unit")" || { note "$(renamed "$unit") is not active"; return 1; }
  done
  note "the host answers as before under the new names; every unit that ran runs"
}
undo_start() {
  local unit
  for unit in $(recorded 3 active .timer) $(recorded 3 active .service); do
    systemctl stop "$(renamed "$unit")" 2>/dev/null || true
  done
}

rollback() {
  [[ -f "$journal/steps" ]] || die "nothing to undo: no $journal/steps"
  local step unit
  while [[ -s "$journal/steps" ]]; do
    step=$(tail -n 1 "$journal/steps")
    note "undo $step"
    case "$step" in
      dirs) undo_dirs ;;
      config) undo_config ;;
      venvs) undo_venvs ;;
      code) undo_code ;;
      programs) undo_programs ;;
      units) undo_units ;;
      caddy) undo_caddy ;;
      accounts) undo_accounts ;;
      links) undo_relink ;;
      archives) undo_archives ;;
      start) undo_start ;;
    esac
    sed -i '$d' "$journal/steps"
  done
  for unit in $(recorded 3 active .service); do systemctl start "$unit"; done
  for unit in $(recorded 3 active .timer); do systemctl start "$unit"; done
  local undone
  undone="$journal.undone.$(date -u +%Y%m%dT%H%M%SZ)"
  if [[ -f "$journal/fingerprint" ]] && ! diff <(cat "$journal/fingerprint") <(fingerprint) > "$journal/fingerprint.diff"; then
    mv "$journal" "$undone"
    die "rolled back, but the host differs from before the run: $undone/fingerprint.diff"
  fi
  mv "$journal" "$undone"
  note "rolled back: the host is as it was; the eval instance, if it ran, is staged again by hand ($undone)"
  if [[ "${FAILED:-}" == 1 ]]; then exit 1; fi
}

on_error() {
  local status=$? line=$1
  [[ "$BASHPID" == "$$" ]] || exit "$status"
  trap - ERR
  if [[ "${REHEARSED:-}" == 1 ]]; then
    note "rehearsal: every check passed; now the way back"
  else
    note "failed (status $status) at line $line: rolling back"
    export FAILED=1
  fi
  exec bash "$self" rollback
}

case "${1:-}" in
  check) preflight "$(realpath "${2:?usage: rename-host.sh check BUNDLE}")" ;;
  run)
    bundle=$(realpath "${2:?usage: rename-host.sh run BUNDLE}")
    preflight "$bundle"
    trap 'on_error $LINENO' ERR
    record
    stop_all
    move_dirs
    configure
    venvs
    code "$bundle"
    programs
    install_units
    caddy_config
    accounts
    relink
    archives
    start_all
    if [[ "${REHEARSAL:-}" == 1 ]]; then REHEARSED=1; false; fi
    trap - ERR
    note "done; the journal stays in $journal until the host has run a week under the new names"
    if [[ -e "$journal/eval-was-running" ]]; then note "the eval instance was running: stage it again at the renamed code"; fi
    ;;
  rollback) rollback ;;
  *) echo "usage: rename-host.sh check BUNDLE | run BUNDLE | rollback" >&2; exit 2 ;;
esac
