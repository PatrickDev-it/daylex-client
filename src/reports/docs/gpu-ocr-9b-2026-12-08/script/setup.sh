#!/usr/bin/env bash
# rfc/074, once per run: the tree on stdin (git archive, then the modules' export, as check.py sends them) into
# $P/tree; the API venv as check.py makes it; the OCR venv as install.sh makes it (OCR_PYTHON, ocr-requirements.lock
# by hash, the OCR modules --no-deps); the benches' pages and truths copied in. Every cache stays under $P.
# usage: setup.sh P < tree.tar
set -euo pipefail
export P=$1
mkdir -p -m 700 "$P"
cd "$P"
mkdir -p tree log run home cache tmp sets
export TMPDIR=$P/tmp XDG_CACHE_HOME=$P/cache UV_CACHE_DIR=$P/cache/uv UV_NO_CONFIG=1 PYTHONDONTWRITEBYTECODE=1 \
  UV_PYTHON_INSTALL_DIR=$P/python
tar -x --ignore-zeros -C tree
deploy=$P/tree/src/server/deploy
curl -fsSL -o uv.tar.gz "$(sed -n 's/^UV_URL=//p' "$deploy/host.env")"
echo "$(sed -n 's/^UV_SHA256=//p' "$deploy/host.env")  uv.tar.gz" | sha256sum --check --quiet -
mkdir -p uv && tar -xzf uv.tar.gz --strip-components=1 -C uv
composition() { PYTHONPATH=$P/tree/src/server python3 -m daylex_server.composition "$@"; }

uv/uv venv --quiet --python "$(command -v python3)" apivenv
uv/uv pip sync --quiet --python apivenv/bin/python --require-hashes "$deploy/requirements.lock"
uv/uv pip install --quiet --python apivenv/bin/python --no-deps $(composition modules api | sed "s#^#$P/tree/modules/#")
uv/uv pip check --quiet --python apivenv/bin/python

ocr_python=$(sed -n 's/^OCR_PYTHON=//p' "$deploy/ocr.env")
uv/uv python install --quiet "$ocr_python"
uv/uv venv --quiet --managed-python --python "$ocr_python" ocrvenv
uv/uv pip sync --quiet --python ocrvenv/bin/python --require-hashes "$deploy/ocr-requirements.lock"
uv/uv pip install --quiet --python ocrvenv/bin/python --no-deps $(composition modules ocr | sed "s#^#$P/tree/modules/#")
uv/uv pip check --quiet --python ocrvenv/bin/python
ocrvenv/bin/python -c 'import minicpmvocr, page_ocr; print("ocr venv: sdk", minicpmvocr.__version__)'

F=/srv/daylex/experiments/vert-20261127/fidelity
for set in hard1 set4; do
  mkdir -p "sets/$set"
  cp "$F/$set/truth.json" "$F/$set/"*__* "sets/$set/"
  cp -r "$F/$set/read-106v4d" "sets/$set/ref-106v4d"  # 08-12's GPU reading with V4 + deform (rfc/070)
done
echo "setup done: $(ls sets/hard1 | grep -c __) + $(ls sets/set4 | grep -c __) files"
