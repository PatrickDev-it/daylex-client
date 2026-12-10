#!/usr/bin/env bash
set -euo pipefail

[[ "$(id -u)" == 0 ]] || { echo "run as root" >&2; exit 1; }

readonly here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly src="$(dirname -- "$here")"
# The reusable modules sit outside the product, at the root beside src/ (rfc/075): the same place here and on the host.
readonly modules_dir="$(dirname -- "$(dirname -- "$src")")/modules"
# What runs on this host, which venv holds which module (rfc/077): one table, read with the host's python3. Assign its
# answer before using it, so that a refusal stops this script.
composition() { PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$src" python3 -m daylex_server.composition "$@"; }
. "${here}/admin-console.sh"
set -a
. "${here}/host.env"
. "${here}/common.env"
. "${here}/llm.env"
. "${here}/api.env"
. "${here}/voice.env"
. "${here}/ocr.env"
set +a
readonly llama_build="${LLAMA_BUILD:-/opt/daylex/src/llama.cpp-${LLAMA_COMMIT:0:12}/build/bin}"
readonly uv="${UV_BIN:-/opt/daylex/src/uv/uv}"
readonly model="${LLM_MODEL_PATH}"
readonly models="$(dirname -- "$model")"
readonly api_root=/opt/daylex/api
readonly ocr_root=/opt/daylex/ocr

wait_healthy() {
  local url=$1 seconds=$2 pattern=$3
  shift 3
  for _ in $(seq 1 "$seconds"); do
    curl --fail --silent --max-time 2 "$@" "$url" | grep -q "$pattern" && return 0
    sleep 1
  done
  echo "not healthy after ${seconds}s: $url" >&2
  return 1
}

install_llama() {
  local build=$1 bin=$2
  [[ -x "${build}/llama-server" ]] || { echo "llama-server build missing: $build" >&2; exit 1; }
  install -d -m 0755 "$bin"
  install -m 0755 "${build}/llama-server" "${bin}/llama-server"
  cp -P --preserve=mode "${build}"/*.so* "${bin}/"
}

echo "== model"
echo "${LLM_MODEL_SHA256}  ${model}" | sha256sum --check --quiet -
chown root:root "$models" "$model"
chmod 0755 "$models"
chmod 0644 "$model"
for weights in VOICE_MODEL OCR_MODEL OCR_MMPROJ OCR_DRAFT; do
  path="${weights}_PATH" sha="${weights}_SHA256"
  echo "${!sha}  ${!path}" | sha256sum --check --quiet -
  chmod 0644 "${!path}"
done
# The adapter is trained, not downloaded: it stays where its catalog keeps it, read only, with that catalog's rights
# (src/reports/docs/modelli-verticalizzati).
echo "${LLM_LORA_SHA256}  ${LLM_LORA_PATH}" | sha256sum --check --quiet - \
    || { echo "the adapter ${LLM_LORA_PATH} is missing or is not the one llm.env pins" >&2; exit 1; }
rm -f "${models}/download.log"

echo "== llama-server runtime"
install_llama "$llama_build" /opt/daylex/bin
install -m 0755 "${here}/gpu-priority.sh" /opt/daylex/bin/gpu-priority
install -m 0755 "${here}/daylex.sh" /opt/daylex/bin/daylex
install -m 0755 "${here}/backup.sh" /opt/daylex/bin/backup
ln -sf /opt/daylex/bin/daylex /usr/local/sbin/daylex
install -m 0755 "${here}/personal-planner.sh" /usr/local/sbin/daylex-personal-planner
chown -R root:root /opt/daylex/bin

echo "== agent API"
install -d -m 0755 "$api_root"
# The new package is made beside the one it replaces, which hands it the admin console's link.
stage=$(mktemp -d "${api_root}/daylex_server.stage.XXXXXX")
cp -r "${src}/daylex_server" "$stage/"
carry_admin_console "$api_root" "$stage"
rm -rf "${api_root}/daylex_server"
mv "$stage/daylex_server" "$api_root/"
rmdir "$stage"
cp "${src}/pyproject.toml" "$api_root/"
find "$api_root" -name __pycache__ -prune -exec rm -rf {} +
command -v openssl >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -q openssl >/dev/null
# LibreOffice without a display reads .doc, .xls and .ppt, and Office files the readers could not parse (rfc/051 R2).
command -v soffice >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends \
    libreoffice-writer-nogui libreoffice-calc-nogui libreoffice-impress-nogui >/dev/null
[[ -x "$uv" ]] || { echo "uv missing: $uv" >&2; exit 1; }
readonly api_python="${api_root}/venv/bin/python"
# uv makes the venv: one `python -m venv` made, as install.sh did before rfc/076, carries pip, which no lock holds and
# `uv pip sync` keeps, so it is made again.
grep -qs '^uv = ' "${api_root}/venv/pyvenv.cfg" \
    || "$uv" venv --quiet --clear --python "$(command -v python3)" "${api_root}/venv"
# One resolution (rfc/076): the venv holds exactly the lock exported from uv.lock, then the server and its modules,
# from their folders and without resolving again.
"$uv" pip sync --quiet --python "$api_python" --require-hashes "${here}/requirements.lock"
api_modules=$(composition modules api)
"$uv" pip install --quiet --python "$api_python" --no-deps "$api_root" $(sed "s#^#${modules_dir}/#" <<<"$api_modules")
"$uv" pip check --quiet --python "$api_python"
planner_cli=$("${api_root}/venv/bin/python" -c 'from importlib.resources import files; print(files("claude_agent_sdk") / "_bundled" / "claude")')
test -x "$planner_cli"
ln -sfn "$planner_cli" /opt/daylex/bin/planner-claude
chown -R root:root "$api_root"

echo "== OCR"
# MiniCPM-OCR reads the pages Tesseract read before (rfc/060 §6), in its own CPython: Paddle has no 3.14 wheel.
tesseract=(tesseract-ocr tesseract-ocr-ita tesseract-ocr-eng tesseract-ocr-osd)
if dpkg-query -W -f '${db:Status-Status}\n' "${tesseract[@]}" 2>/dev/null | grep -qx installed; then
  DEBIAN_FRONTEND=noninteractive apt-get purge -y -q --autoremove "${tesseract[@]}" >/dev/null
fi
install -d -m 0755 "$ocr_root"
rm -rf "${ocr_root}/bin"  # the OCR model's own llama.cpp, until both models ran one build (rfc/074)
export UV_PYTHON_INSTALL_DIR="${ocr_root}/python" UV_NO_CONFIG=1
"$uv" python install --quiet "$OCR_PYTHON"
[[ "$("${ocr_root}/venv/bin/python" -c 'import platform; print(platform.python_version())' 2>/dev/null)" == "$OCR_PYTHON" ]] \
    || "$uv" venv --quiet --clear --managed-python --python "$OCR_PYTHON" "${ocr_root}/venv"
"$uv" pip sync --quiet --python "${ocr_root}/venv/bin/python" --require-hashes "${here}/ocr-requirements.lock"
ocr_modules=$(composition modules ocr)
"$uv" pip install --quiet --python "${ocr_root}/venv/bin/python" --no-deps $(sed "s#^#${modules_dir}/#" <<<"$ocr_modules")
"$uv" pip check --quiet --python "${ocr_root}/venv/bin/python"
"${ocr_root}/venv/bin/python" -c 'import sys; from pathlib import Path
from minicpmvocr.layouts.download import ensure_layout_model, ensure_upright_models
ensure_layout_model(Path(sys.argv[1])); ensure_upright_models(Path(sys.argv[2]))' "$OCR_LAYOUT_DIR" "$OCR_UPRIGHT_DIR"
chown -R root:root "$ocr_root" "$OCR_LAYOUT_DIR" "$OCR_UPRIGHT_DIR"
chmod -R a+rX,go-w "$ocr_root" "$OCR_LAYOUT_DIR" "$OCR_UPRIGHT_DIR"

echo "== config"
install -d -m 0755 /etc/daylex
if [[ ! -e /etc/daylex/planner-profiles.json ]]; then
  (umask 077; printf '%s\n' '{"":{"provider":"claude","auth":"personal","model":"claude-opus-5-5","effort":"high"}}' > /etc/daylex/planner-profiles.json)
fi
install -m 0644 "${here}/common.env" /etc/daylex/common.env
install -m 0644 "${here}/llm.env" /etc/daylex/llm.env
install -m 0644 "${here}/api.env" /etc/daylex/api.env
install -m 0644 "${here}/voice.env" /etc/daylex/voice.env
install -m 0644 "${here}/ocr.env" /etc/daylex/ocr.env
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
# LEGAL_BUILD holds what was built anew (bootstrap.sh, LEGAL-SOURCES.md): the language bias for a new model, a legal
# library with the bias built from it, or neither. What it does not hold stays as installed, and the library that will
# be served is verified before anything is replaced.
built=()
legal_args=("${legal}/legal.sqlite")
if [[ -n "${LEGAL_BUILD:-}" ]]; then
  [[ -d "$LEGAL_BUILD" ]] || { echo "LEGAL_BUILD ${LEGAL_BUILD} is not a folder" >&2; exit 1; }
  if [[ -s "${LEGAL_BUILD}/legal.sqlite" ]]; then
    [[ -s "${LEGAL_BUILD}/lang_bias.json" ]] \
        || { echo "LEGAL_BUILD's legal.sqlite needs the lang_bias.json built from it" >&2; exit 1; }
    legal_args=("${LEGAL_BUILD}/legal.sqlite")
    [[ ! -d "${LEGAL_BUILD}/raw" ]] || legal_args+=(--raw "${LEGAL_BUILD}/raw")
    built+=(legal.sqlite)
  fi
  [[ ! -s "${LEGAL_BUILD}/lang_bias.json" ]] || built+=(lang_bias.json)
fi
if [[ -s "${legal_args[0]}" ]]; then
  PYTHONPATH="$api_root" "${api_root}/venv/bin/python" -m daylex_server.legal.verify "${legal_args[@]}"
fi
for f in "${built[@]}"; do
  install -m 0644 "${LEGAL_BUILD}/${f}" "${legal}/${f}.new"
  mv -f "${legal}/${f}.new" "${legal}/${f}"
done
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
if [[ "$PLANNER_PROVIDER" != local || "$WEB_SEARCH_PROVIDER" == off ]]; then
  install -D -m 0644 "${here}/private-network.conf" /etc/systemd/system/daylex-api.service.d/private-network.conf
else
  rm -f /etc/systemd/system/daylex-api.service.d/private-network.conf
fi
getent passwd daylex-watchdog >/dev/null ||
    useradd --system --user-group --no-create-home --shell /usr/sbin/nologin daylex-watchdog
units=$(composition units install.sh)
boot=$(composition boot install.sh)
daylex=$(composition daylex)
install -m 0644 $(sed "s#^#${here}/#" <<<"$units") /etc/systemd/system/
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
systemctl enable --quiet --now $boot
systemctl disable --quiet $daylex
systemctl restart daylex-tuning.service
systemctl stop daylex-api.service daylex-llm.service daylex-priority.service
systemctl start daylex-llm.service
wait_healthy "http://127.0.0.1:${LLM_PORT}/health" 300 '"status":"ok"'
systemctl start daylex-api.service
wait_healthy "http://127.0.0.1:${API_PORT}/health" 60 '"ok":true'
wait_healthy http://ocr/health 180 '"ok":true' --unix-socket /run/daylex-ocr/worker.sock

echo "DAYLEX_READY=true"
