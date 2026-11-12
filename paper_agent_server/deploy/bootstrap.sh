#!/usr/bin/env bash
# Rebuilds the PaperAgent GPU host from a fresh Ubuntu image, or brings a running one back to exactly
# what deploy/ describes. Idempotent: every step checks first and only redoes what is missing or changed.
# deploy/rebuild.ps1 on the workstation uploads the source tree and runs it:
#   sudo bash deploy/bootstrap.sh [UPLOAD_DIR]
# UPLOAD_DIR may hold token.env (the app's token, kept across rebuilds) and legal.sqlite (the saved legal
# library, used only when the host has none). LEGAL_FRESH=1 downloads and rebuilds the legal library.
# FORCE=1 restarts the services even while runs or evals are in progress.
# Exit 75: the NVIDIA driver was just installed and is not loaded yet; reboot and run it again. (Not 100:
# that is what apt exits with on any error.)
set -euo pipefail
readonly REBOOT_EXIT=75

[[ "$(id -u)" == 0 ]] || { echo "run as root" >&2; exit 1; }
readonly here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly upload="${1:-}"
set -a
# shellcheck source=/dev/null
. "${here}/host.env"
# shellcheck source=/dev/null
. "${here}/common.env"
# shellcheck source=/dev/null
. "${here}/llm.env"
# shellcheck source=/dev/null
. "${here}/voice.env"
set +a
readonly tree=/opt/paperagent/src/paper_agent_server
readonly llama_src="/opt/paperagent/src/llama.cpp-${LLAMA_TAG}"
readonly llama_bin="${llama_src}/build/bin"
readonly legal=/opt/paperagent/legal
readonly staging=/var/tmp/paperagent-build
readonly tools="${staging}/tools"

step() { echo "== $*"; }
cleanup() {
  pkill -f "[l]lama-server.*--port ${BIAS_PORT}" 2>/dev/null || true
  rm -rf "$staging"
}
trap cleanup EXIT

tools_python() {  # throwaway build venv: the API's locked dependencies plus the build-only tools
  if [[ ! -x "${tools}/bin/python" ]]; then
    python3 -m venv "$tools"
    "${tools}/bin/pip" install --quiet --disable-pip-version-check --require-hashes --no-deps \
        -r "${tree}/deploy/requirements.lock"
    # shellcheck disable=SC2086
    "${tools}/bin/pip" install --quiet --disable-pip-version-check $BUILD_TOOLS
  fi
  echo "${tools}/bin/python"
}

step "preflight"
# shellcheck source=/dev/null
os_version="$(. /etc/os-release && echo "$VERSION_ID")"
[[ "$os_version" == "$UBUNTU_VERSION" ]] || { echo "expected Ubuntu ${UBUNTU_VERSION}, found ${os_version}" >&2; exit 1; }
# The services restart below: never under someone's run or an eval.
if pgrep -f "[e]vals\." >/dev/null \
    || curl -fs --max-time 2 "http://127.0.0.1:${API_PORT}/health" | grep -q '"activeRuns":[1-9]'; then
  [[ "${FORCE:-}" == 1 ]] || { echo "runs or evals in progress: retry later, or FORCE=1" >&2; exit 1; }
fi
install -d -m 0755 "$staging"

step "packages"
export DEBIAN_FRONTEND=noninteractive
gpu_installed() {  # the installed driver and CUDA packages, whatever their branch
  dpkg-query -W -f '${db:Status-Abbrev} ${Package}\n' 'nvidia-*' 'libnvidia-*' 'linux-modules-nvidia-*' \
      'linux-objects-nvidia-*' 'linux-signatures-nvidia-*' 'cuda-*' 'libcublas*' 2>/dev/null \
      | awk '$1 ~ /^[ih]i$/ {print $2}'  # installed, held or not
}
installed() { [[ "$(dpkg-query -W -f '${db:Status-Status}' "$1" 2>/dev/null)" == installed ]]; }
if ! installed cuda-keyring; then
  curl -fsSL -o "${staging}/cuda-keyring.deb" "$CUDA_KEYRING_URL"
  dpkg -i "${staging}/cuda-keyring.deb"
fi
mapfile -t gpu_packages < <(gpu_installed)
if (( ${#gpu_packages[@]} )); then apt-mark unhold "${gpu_packages[@]}" >/dev/null; fi
# Another driver branch or CUDA release than host.env names is purged: two never mix.
stale=()
for p in "${gpu_packages[@]}"; do
  if [[ "$p" =~ -([0-9]{3})(-|$) && "${BASH_REMATCH[1]}" != "${DRIVER_BRANCH%%-*}" ]]; then
    stale+=("$p")
  elif [[ "$p" =~ ^(cuda|libcublas).*-([0-9]+-[0-9]+)$ && "${BASH_REMATCH[2]}" != "${CUDA_VERSION/./-}" ]]; then
    stale+=("$p")
  fi
done
changed=0
if (( ${#stale[@]} )); then
  echo "purging ${stale[*]}"
  apt-get purge -y -q "${stale[@]}"
  changed=1
fi
missing=()
# shellcheck disable=SC2086
for p in $HOST_PACKAGES $CUDA_PACKAGES $DRIVER_PACKAGES; do
  installed "$p" || missing+=("$p")
done
if (( ${#missing[@]} )); then
  apt-get update -q
  apt-get install -y -q "${missing[@]}"
  changed=1
fi
if (( changed )); then
  apt-get autoremove -y -q --purge
  apt-get clean
fi
# Driver and CUDA move only when host.env says so.
mapfile -t gpu_packages < <(gpu_installed)
if (( ${#gpu_packages[@]} )); then apt-mark hold "${gpu_packages[@]}" >/dev/null; fi
driver="$(dpkg-query -W -f '${Version}' "${DRIVER_PACKAGES%% *}")"
loaded="$(sed -n 's/.*x86_64 *\([0-9][0-9.]*\).*/\1/p' /proc/driver/nvidia/version 2>/dev/null || true)"
if [[ -z "$loaded" || "$driver" != "$loaded"* ]]; then
  echo "driver ${driver} installed but ${loaded:-none} loaded: reboot, then run this again" >&2
  exit "$REBOOT_EXIT"
fi

step "source"
src="$(dirname -- "$here")"
if [[ "$src" != "$tree" ]]; then
  install -d -m 0755 "$tree"
  # evals/out holds every past eval report and is never part of the upload.
  rsync -rlpt --delete --chown=root:root --exclude=evals/out --exclude=__pycache__ "${src}/" "${tree}/"
fi

step "state"
# Case files, run log and eval reports: put back from the workstation's copy on a host that has none.
if [[ -n "$upload" && -s "${upload}/state.tgz" && ! -d /var/lib/private/paperagent ]]; then
  install -d -m 0700 /var/lib/private /var/log/private
  tar -xzf "${upload}/state.tgz" -C /
fi

step "llama.cpp ${LLAMA_TAG}"
# Rebuilt when the tag, the CUDA release or the GPU architecture changes.
stamp="${LLAMA_COMMIT} cuda-${CUDA_VERSION} sm_${CUDA_ARCH}"
if [[ ! -x "${llama_bin}/llama-server" || "$(cat "${llama_bin}/BUILD_STAMP" 2>/dev/null)" != "$stamp" ]]; then
  rm -rf "$llama_src"
  git clone --quiet --depth 1 --branch "$LLAMA_TAG" "$LLAMA_REPO" "$llama_src"
  [[ "$(git -C "$llama_src" rev-parse HEAD)" == "$LLAMA_COMMIT" ]] || { echo "${LLAMA_TAG} is not ${LLAMA_COMMIT}" >&2; exit 1; }
  cmake -S "$llama_src" -B "${llama_src}/build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
      -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES="$CUDA_ARCH" \
      -DCMAKE_CUDA_COMPILER="/usr/local/cuda-${CUDA_VERSION}/bin/nvcc" \
      -DGGML_NATIVE=ON -DLLAMA_CURL=OFF -DBUILD_SHARED_LIBS=ON > /opt/paperagent/src/build.log
  cmake --build "${llama_src}/build" --target llama-server -j "$(nproc)" >> /opt/paperagent/src/build.log
  echo "$stamp" > "${llama_bin}/BUILD_STAMP"
fi
find /opt/paperagent/src -mindepth 1 -maxdepth 1 -name 'llama.cpp-*' ! -name "llama.cpp-${LLAMA_TAG}" -exec rm -rf {} +

# A model file at its path, downloaded only when the file there is not the one its hash names.
model_file() {
  local path=$1 url=$2 sha=$3 part="${1}.part"
  install -d -m 0755 "$(dirname -- "$path")"
  echo "${sha}  ${path}" | sha256sum --check --status - 2>/dev/null && return 0
  aria2c --quiet --continue --max-connection-per-server=8 --split=8 --file-allocation=none \
      --dir="$(dirname -- "$path")" --out="$(basename -- "$part")" "$url"
  echo "${sha}  ${part}" | sha256sum --check --quiet - \
      || { rm -f "$part"; echo "the download does not match the hash of $(basename -- "$path")" >&2; exit 1; }
  mv -f "$part" "$path"
}

step "model ${LLM_MODEL}"
model_file "$LLM_MODEL_PATH" "$LLM_MODEL_URL" "$LLM_MODEL_SHA256"
# The voice (rfc/039), served on the CPU by paperagent-voice.
model_file "$VOICE_MODEL_PATH" "$VOICE_MODEL_URL" "$VOICE_MODEL_SHA256"
# Keep separately served models (for example the small capability classifier) across rebuilds.
# A partial download is removed only when its checksum fails above.

step "legal library"
install -d -m 0755 "$legal"
db="${legal}/legal.sqlite"
if [[ "${LEGAL_FRESH:-}" == 1 || ! -s "$db" ]]; then
  if [[ "${LEGAL_FRESH:-}" != 1 && -n "$upload" && -s "${upload}/legal.sqlite" ]]; then
    cp "${upload}/legal.sqlite" "${staging}/legal.sqlite"
  else
    python="$(tools_python)"
    (cd "$tree" && "$python" -m paperagent_server.legal.build --raw "${staging}/raw" \
        --out "${staging}/legal.sqlite" --download)
  fi
  db="${staging}/legal.sqlite"
fi

step "language bias"
# The bias names token ids of one vocabulary: rebuilt whenever the model (its first 16 MiB, as
# paperagent_server.language_bias records them) or the legal corpus changes.
head_sha="$(head -c 16777216 "$LLM_MODEL_PATH" | sha256sum | cut -d' ' -f1)"
have="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["sha256_head"])' \
    "${legal}/lang_bias.json" 2>/dev/null || true)"
if [[ "$have" != "$head_sha" || "$db" == "${staging}/legal.sqlite" ]]; then
  python="$(tools_python)"
  # A CPU-only copy of the model, for /tokenize: the GPU keeps serving.
  CUDA_VISIBLE_DEVICES="" LD_LIBRARY_PATH="$llama_bin" "${llama_bin}/llama-server" --model "$LLM_MODEL_PATH" \
      --host 127.0.0.1 --port "$BIAS_PORT" --n-gpu-layers 0 --ctx-size 2048 --parallel 1 --threads 4 \
      --no-webui > "${staging}/bias-server.log" 2>&1 &
  for _ in $(seq 1 300); do
    curl -fs --max-time 2 "http://127.0.0.1:${BIAS_PORT}/health" | grep -q '"status":"ok"' && break
    sleep 1
  done
  (cd "$tree" && "$python" -m paperagent_server.language_bias --gguf "$LLM_MODEL_PATH" --db "$db" \
      --llm-url "http://127.0.0.1:${BIAS_PORT}" --out "${staging}/lang_bias.json")
  pkill -f "[l]lama-server.*--port ${BIAS_PORT}" || true
fi

step "token"
install -d -m 0755 /etc/paperagent
if [[ -n "$upload" && -s "${upload}/token.env" ]]; then
  install -m 0600 "${upload}/token.env" /etc/paperagent/token.env
fi

step "install"
LLAMA_BUILD="$llama_bin" LEGAL_BUILD="$staging" bash "${tree}/deploy/install.sh"

step "verify"
health="$(curl -fs --max-time 5 "http://127.0.0.1:${API_PORT}/health")"
echo "$health"
grep -q "\"model\":\"${LLM_MODEL}\"" <<< "$health" || { echo "the API reports another model" >&2; exit 1; }
(cd "$tree" && /opt/paperagent/api/venv/bin/python scripts/smoke.py --users 1)
echo "PAPERAGENT_REBUILT=true"
