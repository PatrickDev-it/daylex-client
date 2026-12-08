#!/usr/bin/env bash
set -euo pipefail
readonly REBOOT_EXIT=75

[[ "$(id -u)" == 0 ]] || { echo "run as root" >&2; exit 1; }
readonly here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly upload="${1:-}"
set -a
. "${here}/host.env"
. "${here}/common.env"
. "${here}/llm.env"
. "${here}/voice.env"
. "${here}/ocr.env"
set +a
readonly tree=/opt/daylex/src/server
readonly llama_src="/opt/daylex/src/llama.cpp-${LLAMA_TAG}"
readonly llama_bin="${llama_src}/build/bin"
readonly ocr_llama_src="/opt/daylex/src/llama.cpp-ocr-${OCR_LLAMA_COMMIT:0:12}"
readonly uv_dir=/opt/daylex/src/uv
readonly legal=/opt/daylex/legal
readonly staging=/var/tmp/daylex-build
readonly tools="${staging}/tools"

step() { echo "== $*"; }
cleanup() {
  pkill -f "[l]lama-server.*--port ${BIAS_PORT}" 2>/dev/null || true
  rm -rf "$staging"
}
trap cleanup EXIT

tools_python() {
  if [[ ! -x "${tools}/bin/python" ]]; then
    python3 -m venv "$tools"
    "${tools}/bin/pip" install --quiet --disable-pip-version-check --require-hashes --no-deps \
        -r "${tree}/deploy/requirements.lock"
    "${tools}/bin/pip" install --quiet --disable-pip-version-check $BUILD_TOOLS
  fi
  echo "${tools}/bin/python"
}

step "preflight"
os_version="$(. /etc/os-release && echo "$VERSION_ID")"
[[ "$os_version" == "$UBUNTU_VERSION" ]] || { echo "expected Ubuntu ${UBUNTU_VERSION}, found ${os_version}" >&2; exit 1; }
if pgrep -f "[e]vals\." >/dev/null \
    || curl -fs --max-time 2 "http://127.0.0.1:${API_PORT}/health" | grep -q '"activeRuns":[1-9]'; then
  [[ "${FORCE:-}" == 1 ]] || { echo "runs or evals in progress: retry later, or FORCE=1" >&2; exit 1; }
fi
install -d -m 0755 "$staging"

step "packages"
export DEBIAN_FRONTEND=noninteractive
gpu_installed() {
  dpkg-query -W -f '${db:Status-Abbrev} ${Package}\n' 'nvidia-*' 'libnvidia-*' 'linux-modules-nvidia-*' \
      'linux-objects-nvidia-*' 'linux-signatures-nvidia-*' 'cuda-*' 'libcublas*' 2>/dev/null \
      | awk '$1 ~ /^[ih]i$/ {print $2}'
}
installed() { [[ "$(dpkg-query -W -f '${db:Status-Status}' "$1" 2>/dev/null)" == installed ]]; }
if ! installed cuda-keyring; then
  curl -fsSL -o "${staging}/cuda-keyring.deb" "$CUDA_KEYRING_URL"
  dpkg -i "${staging}/cuda-keyring.deb"
fi
mapfile -t gpu_packages < <(gpu_installed)
if (( ${#gpu_packages[@]} )); then apt-mark unhold "${gpu_packages[@]}" >/dev/null; fi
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
  rsync -rlpt --delete --chown=root:root --exclude=evals/out --exclude=__pycache__ "${src}/" "${tree}/"
  # The reusable modules sit at the root beside src/, here as in the repository (rfc/075): /opt/daylex/modules.
  install -d -m 0755 "${tree}/../../modules"
  rsync -rlpt --delete --chown=root:root --exclude=__pycache__ "${src}/../../modules/" "${tree}/../../modules/"
fi

step "state"
if [[ -n "$upload" && -s "${upload}/state.tgz" && ! -d /var/lib/private/daylex ]]; then
  install -d -m 0700 /var/lib/private /var/log/private
  tar -xzf "${upload}/state.tgz" -C /
fi

build_llama() {
  local dir=$1 ref=$2 commit=$3 bin="${1}/build/bin"
  local stamp="${commit} cuda-${CUDA_VERSION} sm_${CUDA_ARCH}"
  [[ -x "${bin}/llama-server" && "$(cat "${bin}/BUILD_STAMP" 2>/dev/null)" == "$stamp" ]] && return 0
  rm -rf "$dir"
  git init --quiet "$dir"
  git -C "$dir" fetch --quiet --depth 1 "$LLAMA_REPO" "$ref"
  git -C "$dir" checkout --quiet FETCH_HEAD
  [[ "$(git -C "$dir" rev-parse HEAD)" == "$commit" ]] || { echo "${ref} is not ${commit}" >&2; exit 1; }
  cmake -S "$dir" -B "${dir}/build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
      -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES="$CUDA_ARCH" \
      -DCMAKE_CUDA_COMPILER="/usr/local/cuda-${CUDA_VERSION}/bin/nvcc" \
      -DGGML_NATIVE=ON -DLLAMA_CURL=OFF -DBUILD_SHARED_LIBS=ON -DCMAKE_BUILD_RPATH_USE_ORIGIN=ON \
      > "${dir}/build.log"
  cmake --build "${dir}/build" --target llama-server -j "$(nproc)" >> "${dir}/build.log"
  echo "$stamp" > "${bin}/BUILD_STAMP"
}

step "llama.cpp ${LLAMA_TAG}"
build_llama "$llama_src" "$LLAMA_TAG" "$LLAMA_COMMIT"
# MiniCPM-OCR's projector is newer than LLAMA_TAG: the OCR model runs the build it was measured on (rfc/060 §6).
step "llama.cpp ${OCR_LLAMA_COMMIT:0:12} for the OCR model"
build_llama "$ocr_llama_src" "$OCR_LLAMA_COMMIT" "$OCR_LLAMA_COMMIT"
find /opt/daylex/src -mindepth 1 -maxdepth 1 -name 'llama.cpp-*' ! -name "llama.cpp-${LLAMA_TAG}" \
    ! -name "$(basename -- "$ocr_llama_src")" -exec rm -rf {} +

step "uv"
if [[ "$(cat "${uv_dir}/STAMP" 2>/dev/null)" != "$UV_SHA256" ]]; then
  curl -fsSL -o "${staging}/uv.tar.gz" "$UV_URL"
  echo "${UV_SHA256}  ${staging}/uv.tar.gz" | sha256sum --check --quiet -
  rm -rf "$uv_dir"
  install -d -m 0755 "$uv_dir"
  tar -xzf "${staging}/uv.tar.gz" -C "$uv_dir" --strip-components=1 --no-same-owner
  echo "$UV_SHA256" > "${uv_dir}/STAMP"
fi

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

step "models"
for weights in LLM_MODEL VOICE_MODEL OCR_MODEL OCR_MMPROJ OCR_DRAFT; do
  path="${weights}_PATH" url="${weights}_URL" sha="${weights}_SHA256"
  model_file "${!path}" "${!url}" "${!sha}"
done

step "legal library"
install -d -m 0755 "$legal"
db="${legal}/legal.sqlite"
if [[ "${LEGAL_FRESH:-}" == 1 || ! -s "$db" ]]; then
  if [[ "${LEGAL_FRESH:-}" != 1 && -n "$upload" && -s "${upload}/legal.sqlite" ]]; then
    cp "${upload}/legal.sqlite" "${staging}/legal.sqlite"
  else
    python="$(tools_python)"
    (cd "$tree" && "$python" -m daylex_server.legal.build --raw "${staging}/raw" \
        --out "${staging}/legal.sqlite" --download)
  fi
  db="${staging}/legal.sqlite"
fi

step "language bias"
head_sha="$(head -c 16777216 "$LLM_MODEL_PATH" | sha256sum | cut -d' ' -f1)"
have="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["sha256_head"])' \
    "${legal}/lang_bias.json" 2>/dev/null || true)"
if [[ "$have" != "$head_sha" || "$db" == "${staging}/legal.sqlite" ]]; then
  python="$(tools_python)"
  CUDA_VISIBLE_DEVICES="" LD_LIBRARY_PATH="$llama_bin" "${llama_bin}/llama-server" --model "$LLM_MODEL_PATH" \
      --host 127.0.0.1 --port "$BIAS_PORT" --n-gpu-layers 0 --ctx-size 2048 --parallel 1 --threads 4 \
      --no-webui > "${staging}/bias-server.log" 2>&1 &
  for _ in $(seq 1 300); do
    curl -fs --max-time 2 "http://127.0.0.1:${BIAS_PORT}/health" | grep -q '"status":"ok"' && break
    sleep 1
  done
  (cd "$tree" && "$python" -m daylex_server.language --gguf "$LLM_MODEL_PATH" --db "$db" \
      --llm-url "http://127.0.0.1:${BIAS_PORT}" --out "${staging}/lang_bias.json")
  pkill -f "[l]lama-server.*--port ${BIAS_PORT}" || true
fi

step "token"
install -d -m 0755 /etc/daylex
if [[ -n "$upload" && -s "${upload}/token.env" ]]; then
  install -m 0600 "${upload}/token.env" /etc/daylex/token.env
fi

step "install"
LLAMA_BUILD="$llama_bin" OCR_LLAMA_BUILD="${ocr_llama_src}/build/bin" UV_BIN="${uv_dir}/uv" LEGAL_BUILD="$staging" \
    bash "${tree}/deploy/install.sh"

step "verify"
health="$(curl -fs --max-time 5 "http://127.0.0.1:${API_PORT}/health")"
echo "$health"
grep -q "\"model\":\"${LLM_MODEL}\"" <<< "$health" || { echo "the API reports another model" >&2; exit 1; }
(cd "$tree" && /opt/daylex/api/venv/bin/python scripts/smoke.py --users 1)
echo "DAYLEX_REBUILT=true"
