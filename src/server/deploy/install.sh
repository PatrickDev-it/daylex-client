#!/usr/bin/env bash
set -euo pipefail

[[ "$(id -u)" == 0 ]] || { echo "run as root" >&2; exit 1; }

readonly here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly src="$(dirname -- "$here")"
set -a
. "${here}/common.env"
. "${here}/llm.env"
. "${here}/api.env"
. "${here}/voice.env"
set +a
readonly llama_build="${LLAMA_BUILD:-/opt/daylex/src/llama.cpp-v0.5.0/build/bin}"
readonly model="${LLM_MODEL_PATH}"
readonly models="$(dirname -- "$model")"
readonly api_root=/opt/daylex/api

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
echo "${VOICE_MODEL_SHA256}  ${VOICE_MODEL_PATH}" | sha256sum --check --quiet -
chmod 0644 "$VOICE_MODEL_PATH"
rm -f "${models}/download.log"

echo "== llama-server runtime"
[[ -x "${llama_build}/llama-server" ]] || { echo "llama-server build missing: $llama_build" >&2; exit 1; }
install -d -m 0755 /opt/daylex/bin
install -m 0755 "${llama_build}/llama-server" /opt/daylex/bin/llama-server
cp -P --preserve=mode "${llama_build}"/*.so* /opt/daylex/bin/
install -m 0755 "${here}/gpu-priority.sh" /opt/daylex/bin/gpu-priority
install -m 0755 "${here}/daylex.sh" /opt/daylex/bin/daylex
install -m 0755 "${here}/backup.sh" /opt/daylex/bin/backup
ln -sf /opt/daylex/bin/daylex /usr/local/sbin/daylex
install -m 0755 "${here}/personal-planner.sh" /usr/local/sbin/daylex-personal-planner
chown -R root:root /opt/daylex/bin

echo "== agent API"
install -d -m 0755 "$api_root"
rm -rf "${api_root}/daylex_server"
cp -r "${src}/daylex_server" "${src}/pyproject.toml" "$api_root/"
find "$api_root" -name __pycache__ -prune -exec rm -rf {} +
command -v tesseract >/dev/null && tesseract --list-langs 2>/dev/null | grep -qx ita \
    || DEBIAN_FRONTEND=noninteractive apt-get install -y -q tesseract-ocr tesseract-ocr-ita openssl >/dev/null
# LibreOffice without a display reads .doc, .xls and .ppt, and Office files the readers could not parse (rfc/051 R2).
command -v soffice >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends \
    libreoffice-writer-nogui libreoffice-calc-nogui libreoffice-impress-nogui >/dev/null
[[ -x "${api_root}/venv/bin/python" ]] || python3 -m venv "${api_root}/venv"
"${api_root}/venv/bin/pip" install --quiet --disable-pip-version-check --require-hashes --no-deps \
    -r "${here}/requirements.lock"
"${api_root}/venv/bin/pip" install --quiet --disable-pip-version-check --no-deps "$api_root"
# Preserve the existing server pins while installing the reusable planner and the three SDKs.
"${api_root}/venv/bin/pip" install --quiet --disable-pip-version-check \
    --constraint <(sed -n 's/^\([^ ]*==[^ ]*\) .*/\1/p' "${here}/requirements.lock") \
    "${src}/../modules/bounded_planner[personal,claude,codex,gemini]"
"${api_root}/venv/bin/pip" check --disable-pip-version-check >/dev/null
planner_cli=$("${api_root}/venv/bin/python" -c 'from importlib.resources import files; print(files("claude_agent_sdk") / "_bundled" / "claude")')
test -x "$planner_cli"
ln -sfn "$planner_cli" /opt/daylex/bin/planner-claude
chown -R root:root "$api_root"

echo "== config"
install -d -m 0755 /etc/daylex
if [[ ! -e /etc/daylex/planner-profiles.json ]]; then
  (umask 077; printf '%s\n' '{"":{"provider":"claude","auth":"personal","model":"claude-opus-5-5","effort":"high"}}' > /etc/daylex/planner-profiles.json)
fi
install -m 0644 "${here}/common.env" /etc/daylex/common.env
install -m 0644 "${here}/llm.env" /etc/daylex/llm.env
install -m 0644 "${here}/api.env" /etc/daylex/api.env
install -m 0644 "${here}/voice.env" /etc/daylex/voice.env
install -m 0644 "${here}/watchdog.env" /etc/daylex/watchdog.env
install -m 0644 "${here}/desktop.env" /etc/daylex/desktop.env
if [[ ! -s /etc/daylex/admin.env ]]; then
  (umask 077; printf 'ADMIN_TOKEN=%s\n' "$(openssl rand -hex 32)" > /etc/daylex/admin.env)
  echo "generated a separate admin credential in /etc/daylex/admin.env"
fi
chmod 0600 /etc/daylex/admin.env
install -m 0644 "${here}/priority.env" /etc/daylex/priority.env
if [[ ! -s /etc/daylex/token.env ]]; then
  (umask 077; printf 'API_TOKEN=%s\n' "$(openssl rand -hex 32)" > /etc/daylex/token.env)
  echo "generated a new API token in /etc/daylex/token.env"
fi
chmod 0600 /etc/daylex/token.env

echo "== legal sources"
readonly legal=/opt/daylex/legal
install -d -m 0755 "$legal"
if [[ -n "${LEGAL_BUILD:-}" ]]; then
  [[ -s "${LEGAL_BUILD}/legal.sqlite" && -s "${LEGAL_BUILD}/lang_bias.json" ]] \
      || { echo "LEGAL_BUILD needs legal.sqlite and lang_bias.json" >&2; exit 1; }
  legal_args=("${LEGAL_BUILD}/legal.sqlite")
  [[ ! -d "${LEGAL_BUILD}/raw" ]] || legal_args+=(--raw "${LEGAL_BUILD}/raw")
  PYTHONPATH="$api_root" "${api_root}/venv/bin/python" -m daylex_server.legal.verify "${legal_args[@]}"
  for f in legal.sqlite lang_bias.json; do
    install -m 0644 "${LEGAL_BUILD}/${f}" "${legal}/${f}.new"
    mv -f "${legal}/${f}.new" "${legal}/${f}"
  done
elif [[ -s "${legal}/legal.sqlite" ]]; then
  PYTHONPATH="$api_root" "${api_root}/venv/bin/python" -m daylex_server.legal.verify "${legal}/legal.sqlite"
fi
install -m 0644 "${here}/LEGAL-SOURCES.md" "${legal}/LEGAL-SOURCES.md"
chown -R root:root "$legal"
[[ -s "${legal}/legal.sqlite" ]] || echo "warning: no legal library in ${legal}; runs work without verified sources" >&2

echo "== access keys"
[[ -e "$ACCESS_KEYS" ]] || access_keys_file="$ACCESS_KEYS" "${api_root}/venv/bin/python" -c \
    'import os, pathlib; from daylex_server import access; access.write(pathlib.Path(os.environ["access_keys_file"]), [])'
chmod 0644 "$ACCESS_KEYS"

echo "== app updates"
install -d -m 0755 -o root -g root "$UPDATES_DIR"

echo "== backups"
install -d -m 0700 -o root -g root "$BACKUP_DIR"

echo "== public address"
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
install -m 0644 "${here}/90-daylex.conf" /etc/sysctl.d/90-daylex.conf
sysctl --quiet --load=/etc/sysctl.d/90-daylex.conf

echo "== services"
bash "${here}/install-grammar.sh"
getent group daylex-workers >/dev/null || groupadd --system daylex-workers
getent group daylex-planning >/dev/null || groupadd --system daylex-planning
id daylex-planner >/dev/null 2>&1 || useradd --system --user-group --create-home --home-dir /var/lib/daylex-planner \
    --shell /usr/sbin/nologin daylex-planner
chmod 0700 /var/lib/daylex-planner
install -m 0644 "${here}/daylex-planner.socket" "${here}/daylex-planner@.service" /etc/systemd/system/
if [[ "$PLANNER_PROVIDER" != local || "$WEB_SEARCH_PROVIDER" == off ]]; then
  install -D -m 0644 "${here}/private-network.conf" /etc/systemd/system/daylex-api.service.d/private-network.conf
else
  rm -f /etc/systemd/system/daylex-api.service.d/private-network.conf
fi
getent passwd daylex-watchdog >/dev/null ||
    useradd --system --user-group --no-create-home --shell /usr/sbin/nologin daylex-watchdog
install -m 0644 "${here}"/daylex-{tuning,priority,llm,ocr,api,voice,backup,watchdog}.service /etc/systemd/system/
install -m 0644 "${here}"/daylex-{backup,watchdog}.timer /etc/systemd/system/
systemctl daemon-reload
planner_mode="$PLANNER_PROVIDER"
if [[ -f /etc/daylex/owner-planner.env ]]; then
  planner_mode=$(sed -n 's/^PLANNER_PROVIDER=//p' /etc/daylex/owner-planner.env | tail -1)
  planner_mode=${planner_mode:-$PLANNER_PROVIDER}
fi
if [[ "$planner_mode" != local ]]; then
  systemctl enable --quiet --now daylex-planner.socket
else
  systemctl disable --quiet --now daylex-planner.socket
fi
systemctl enable --quiet daylex-tuning.service
systemctl enable --quiet --now daylex-backup.timer
systemctl enable --quiet --now daylex-watchdog.timer
systemctl disable --quiet daylex-llm.service daylex-api.service
systemctl restart daylex-tuning.service
systemctl stop daylex-api.service daylex-llm.service daylex-priority.service
systemctl start daylex-llm.service
wait_healthy "http://127.0.0.1:${LLM_PORT}/health" 300 '"status":"ok"'
systemctl start daylex-api.service
wait_healthy "http://127.0.0.1:${API_PORT}/health" 60 '"ok":true'

echo "DAYLEX_READY=true"
