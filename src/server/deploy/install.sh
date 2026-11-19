#!/usr/bin/env bash
# Installs or updates the PaperAgent backend on the GPU host. Idempotent; run as root
# from the synced source tree:  sudo bash deploy/install.sh
set -euo pipefail

[[ "$(id -u)" == 0 ]] || { echo "run as root" >&2; exit 1; }

readonly here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly src="$(dirname -- "$here")"
# Ports, public address, model file and its hash, access-key file: from the env files the services read,
# never written twice.
set -a
# shellcheck source=/dev/null
. "${here}/common.env"
# shellcheck source=/dev/null
. "${here}/llm.env"
# shellcheck source=/dev/null
. "${here}/api.env"
# shellcheck source=/dev/null
. "${here}/voice.env"
set +a
readonly llama_build="${LLAMA_BUILD:-/opt/paperagent/src/llama.cpp-v0.5.0/build/bin}"
readonly model="${LLM_MODEL_PATH}"
readonly models="$(dirname -- "$model")"
readonly api_root=/opt/paperagent/api

wait_healthy() {
  local url=$1 seconds=$2
  for _ in $(seq 1 "$seconds"); do
    curl --fail --silent --max-time 2 "$url" | grep -q "$3" && return 0
    sleep 1
  done
  echo "not healthy after ${seconds}s: $url" >&2
  return 1
}

echo "== model"
echo "${LLM_MODEL_SHA256}  ${model}" | sha256sum --check --quiet -
chown root:root "$models" "$model"
chmod 0755 "$models"
chmod 0644 "$model"
# The voice (rfc/039): checked like the main model, served on the CPU by paperagent-voice.
echo "${VOICE_MODEL_SHA256}  ${VOICE_MODEL_PATH}" | sha256sum --check --quiet -
chmod 0644 "$VOICE_MODEL_PATH"
rm -f "${models}/download.log"

echo "== llama-server runtime"
[[ -x "${llama_build}/llama-server" ]] || { echo "llama-server build missing: $llama_build" >&2; exit 1; }
install -d -m 0755 /opt/paperagent/bin
install -m 0755 "${llama_build}/llama-server" /opt/paperagent/bin/llama-server
cp -P --preserve=mode "${llama_build}"/*.so* /opt/paperagent/bin/
# The shared host: Daylex's GPU priority, and turning Daylex on and off.
install -m 0755 "${here}/gpu-priority.sh" /opt/paperagent/bin/gpu-priority
install -m 0755 "${here}/daylex.sh" /opt/paperagent/bin/daylex
# The backup (rfc/046 E3): paperagent-backup.timer runs it every day.
install -m 0755 "${here}/backup.sh" /opt/paperagent/bin/backup
# On sudo's secure_path, so "sudo daylex ..." works from any shell.
ln -sf /opt/paperagent/bin/daylex /usr/local/sbin/daylex
chown -R root:root /opt/paperagent/bin

echo "== agent API"
install -d -m 0755 "$api_root"
rm -rf "${api_root}/paperagent_server"
cp -r "${src}/paperagent_server" "${src}/pyproject.toml" "$api_root/"
find "$api_root" -name __pycache__ -prune -exec rm -rf {} +
# OCR for scanned attachments (Italian), and openssl for signed .p7m envelopes.
command -v tesseract >/dev/null && tesseract --list-langs 2>/dev/null | grep -qx ita \
    || DEBIAN_FRONTEND=noninteractive apt-get install -y -q tesseract-ocr tesseract-ocr-ita openssl >/dev/null
[[ -x "${api_root}/venv/bin/python" ]] || python3 -m venv "${api_root}/venv"
# Exactly the locked versions, checked by hash; never --upgrade. The package itself goes in without
# its dependencies: they are the lock's.
"${api_root}/venv/bin/pip" install --quiet --disable-pip-version-check --require-hashes --no-deps \
    -r "${here}/requirements.lock"
"${api_root}/venv/bin/pip" install --quiet --disable-pip-version-check --no-deps "$api_root"
"${api_root}/venv/bin/pip" check --disable-pip-version-check >/dev/null
chown -R root:root "$api_root"

echo "== config"
install -d -m 0755 /etc/paperagent
install -m 0644 "${here}/common.env" /etc/paperagent/common.env
install -m 0644 "${here}/llm.env" /etc/paperagent/llm.env
install -m 0644 "${here}/api.env" /etc/paperagent/api.env
install -m 0644 "${here}/voice.env" /etc/paperagent/voice.env
install -m 0644 "${here}/watchdog.env" /etc/paperagent/watchdog.env
install -m 0644 "${here}/desktop.env" /etc/paperagent/desktop.env
if [[ ! -s /etc/paperagent/admin.env ]]; then
  (umask 077; printf 'ADMIN_TOKEN=%s\n' "$(openssl rand -hex 32)" > /etc/paperagent/admin.env)
  echo "generated a separate admin credential in /etc/paperagent/admin.env"
fi
chmod 0600 /etc/paperagent/admin.env
install -m 0644 "${here}/priority.env" /etc/paperagent/priority.env
if [[ ! -s /etc/paperagent/token.env ]]; then
  (umask 077; printf 'API_TOKEN=%s\n' "$(openssl rand -hex 32)" > /etc/paperagent/token.env)
  echo "generated a new API token in /etc/paperagent/token.env"
fi
chmod 0600 /etc/paperagent/token.env

echo "== legal sources"
# Built on this host (python -m paperagent_server.legal.build / .language) and handed over with
# LEGAL_BUILD=<dir>; without it the installed library is kept. Read-only for the API.
readonly legal=/opt/paperagent/legal
install -d -m 0755 "$legal"
if [[ -n "${LEGAL_BUILD:-}" ]]; then
  [[ -s "${LEGAL_BUILD}/legal.sqlite" && -s "${LEGAL_BUILD}/lang_bias.json" ]] \
      || { echo "LEGAL_BUILD needs legal.sqlite and lang_bias.json" >&2; exit 1; }
  legal_args=("${LEGAL_BUILD}/legal.sqlite")
  [[ ! -d "${LEGAL_BUILD}/raw" ]] || legal_args+=(--raw "${LEGAL_BUILD}/raw")
  PYTHONPATH="$api_root" "${api_root}/venv/bin/python" -m paperagent_server.legal.verify "${legal_args[@]}"
  for f in legal.sqlite lang_bias.json; do
    install -m 0644 "${LEGAL_BUILD}/${f}" "${legal}/${f}.new"
    mv -f "${legal}/${f}.new" "${legal}/${f}"
  done
elif [[ -s "${legal}/legal.sqlite" ]]; then
  PYTHONPATH="$api_root" "${api_root}/venv/bin/python" -m paperagent_server.legal.verify "${legal}/legal.sqlite"
fi
install -m 0644 "${here}/LEGAL-SOURCES.md" "${legal}/LEGAL-SOURCES.md"
chown -R root:root "$legal"
[[ -s "${legal}/legal.sqlite" ]] || echo "warning: no legal library in ${legal}; runs work without verified sources" >&2

echo "== access keys"
# Hashes only, world-readable for the API's dynamic user; written by "daylex key", kept across deploys.
[[ -e "$ACCESS_KEYS" ]] || access_keys_file="$ACCESS_KEYS" "${api_root}/venv/bin/python" -c \
    'import os, pathlib; from paperagent_server import access; access.write(pathlib.Path(os.environ["access_keys_file"]), [])'
chmod 0644 "$ACCESS_KEYS"

echo "== app updates"
# Written only by "daylex publish" (scripts/release.py, retired by rfc/048); kept across deploys, readable by Caddy.
install -d -m 0755 -o root -g root "$UPDATES_DIR"

echo "== backups"
# Root only: the archives hold the case files and /etc/paperagent. BACKUP_DIR is in common.env, and the unit's
# ReadWritePaths (a test holds the two together).
install -d -m 0700 -o root -g root "$BACKUP_DIR"

echo "== public address"
# PUBLIC_HOST (common.env) is the only place the domain is written. Empty: nothing is public.
if [[ -n "${PUBLIC_HOST:-}" ]]; then
  command -v caddy >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -q caddy >/dev/null
  sed -e "s|@PUBLIC_HOST@|${PUBLIC_HOST}|g" -e "s|@API_PORT@|${API_PORT}|g" \
      -e "s|@UPDATES_PATH@|${UPDATES_PATH}|g" -e "s|@UPDATES_DIR@|${UPDATES_DIR}|g" "${here}/Caddyfile.in" \
      > /etc/caddy/Caddyfile.new
  caddy validate --adapter caddyfile --config /etc/caddy/Caddyfile.new >/dev/null 2>&1 \
      || { caddy validate --adapter caddyfile --config /etc/caddy/Caddyfile.new; exit 1; }
  mv /etc/caddy/Caddyfile.new /etc/caddy/Caddyfile
  systemctl enable --quiet caddy.service
  systemctl reload-or-restart caddy.service
elif systemctl is-enabled --quiet caddy.service 2>/dev/null; then
  systemctl disable --now --quiet caddy.service
fi

echo "== host tuning"
install -m 0644 "${here}/90-paperagent.conf" /etc/sysctl.d/90-paperagent.conf
sysctl --quiet --load=/etc/sysctl.d/90-paperagent.conf

echo "== services"
bash "${here}/install-grammar.sh"
getent group paperagent-workers >/dev/null || groupadd --system paperagent-workers
# The watchdog's own user: it asks systemd over dbus, which a DynamicUser cannot (paperagent-watchdog.service).
getent passwd paperagent-watchdog >/dev/null ||
    useradd --system --user-group --no-create-home --shell /usr/sbin/nologin paperagent-watchdog
install -m 0644 "${here}"/paperagent-{tuning,priority,llm,ocr,api,voice,backup,watchdog}.service /etc/systemd/system/
install -m 0644 "${here}"/paperagent-{backup,watchdog}.timer /etc/systemd/system/
systemctl daemon-reload
# The host is shared: Daylex does not start at boot, only with "daylex on" (and here, for the smoke
# test that follows a deploy; "daylex off" frees the GPU again).
systemctl enable --quiet paperagent-tuning.service
# The timer runs at 03:30 whether Daylex is on or off; it starts nothing else.
systemctl enable --quiet --now paperagent-backup.timer
# The watchdog (rfc/046 E2) too, on or off: it reports a deliberate "daylex off" as off, and alerts on what differs.
systemctl enable --quiet --now paperagent-watchdog.timer
systemctl disable --quiet paperagent-llm.service paperagent-api.service
systemctl restart paperagent-tuning.service
# Stopped together so that the priority unit runs the script just installed.
systemctl stop paperagent-api.service paperagent-llm.service paperagent-priority.service
systemctl start paperagent-llm.service
wait_healthy "http://127.0.0.1:${LLM_PORT}/health" 300 '"status":"ok"'
systemctl start paperagent-api.service
wait_healthy "http://127.0.0.1:${API_PORT}/health" 60 '"ok":true'

echo "PAPERAGENT_READY=true"
