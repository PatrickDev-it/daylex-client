#!/usr/bin/env bash
# 07-12: MiniCPM-OCR-Jev (the authors' OCR judge) and its renderer, installed under engines/jev without touching the
# system: no apt, no /etc. What the reference image (serve/Dockerfile, ubuntu:24.04) gets from apt comes from noble's
# own packages unpacked here; fonts reach Chromium through a private FONTCONFIG_FILE that leaves out
# 10-sub-pixel-rgb.conf and the three fonts the image purges. Re-running skips what is already in place.
# usage: jev_setup.sh   (as trainer; writes engines/jev/env.sh to source before starting the services)
set -euo pipefail
E=/srv/daylex/experiments/vert-20261127/fidelity/engines
J=$E/jev
SRC=$E/minicpm-ocr-src/scripts/minicpm-ocr-jev
PY=/home/trainer/.local/share/uv/python/cpython-3.12.15-linux-x86_64-gnu/bin/python3.12
REV=6bd2b4b932bbab92de97cea4cc6a754db96fc848
NODE=v18.19.1  # noble's nodejs is 18.19.1
mkdir -p $J/models $J/debs $J/fonts $J/tmp
export TMPDIR=$J/tmp

say() { printf '\n==> %s\n' "$*"; }

say "weights at $REV"
while read -r file sha; do
  target=$J/models/$file
  if [[ ! -f $target ]] || ! echo "$sha  $target" | sha256sum -c --quiet; then
    curl -fL --retry 5 -o "$target.part" "https://huggingface.co/openbmb/MiniCPM-OCR-Jev-gguf/resolve/$REV/$file"
    echo "$sha  $target.part" | sha256sum -c --quiet
    mv "$target.part" "$target"
  fi
  echo "$file ok"
done <<'LIST'
MiniCPM-OCR-Jev-F16.gguf 34c8b3216e614a92193898c68bac0cdcf28cf31b44ae470006fc2ae28033b4eb
mmproj-model-f16.gguf cad9364b900f79a90c12e371aa07a7cb901966c9f673262379c31b051eeb313a
LIST

say "renderer environment"
[[ -x $J/venv/bin/python ]] || $PY -m venv $J/venv
$J/venv/bin/pip install -q -U pip
$J/venv/bin/pip install -q -r $SRC/requirements.txt -r $SRC/serve/requirements-serve.txt -r $SRC/sdk/requirements-score.txt
$J/venv/bin/pip freeze > $J/venv.freeze.txt
export PLAYWRIGHT_BROWSERS_PATH=$J/ms-playwright
$J/venv/bin/python -m playwright install chromium
echo "font packages Playwright 1.62 installs on ubuntu24.04:"
$J/venv/bin/python -I -c "import re, sys; s = open(sys.argv[1]).read(); i = s.index('\"ubuntu24.04-x64\": {');
print(re.findall(r'\"(fonts-[a-z0-9-]+)\"', s[i:s.index('chromium:', i)]))" \
  $J/venv/lib/python3.12/site-packages/playwright/driver/package/lib/coreBundle.js

say "node $NODE"
if [[ ! -x $J/node/bin/node ]]; then
  tarball=node-$NODE-linux-x64.tar.xz
  curl -fsSL -o $J/tmp/SHASUMS256.txt https://nodejs.org/dist/$NODE/SHASUMS256.txt
  curl -fsSL -o $J/tmp/$tarball https://nodejs.org/dist/$NODE/$tarball
  (cd $J/tmp && grep " $tarball\$" SHASUMS256.txt | sha256sum -c --quiet)
  mkdir -p $J/node
  tar -xJf $J/tmp/$tarball -C $J/node --strip-components=1
fi
$J/node/bin/node --version

say "fonts: noble's, as the image has them after its purge"
# fonts-noto-cjk and fonts-droid-fallback are the image's own; fonts-dejavu-core comes with fontconfig there;
# the rest are Playwright's --with-deps fonts for ubuntu24.04 minus fonts-wqy-zenhei, fonts-unifont and
# fonts-ipafont-gothic, which the image purges.
$PY -I $E/../probe/fetch_debs.py $J/debs fonts-noto-cjk fonts-droid-fallback fonts-dejavu-core \
  fonts-noto-color-emoji fonts-liberation fonts-tlwg-loma-otf fonts-freefont-ttf | tee $J/debs/manifest.txt
rm -rf $J/fonts/root && mkdir -p $J/fonts/root
for deb in $J/debs/*.deb; do dpkg-deb -x "$deb" $J/fonts/root; done
rm -rf $J/fonts/conf.d && mkdir -p $J/fonts/conf.d $J/fonts/cache
for conf in /etc/fonts/conf.d/*.conf; do
  [[ $(basename "$conf") == 10-sub-pixel-rgb.conf ]] || cp -L "$conf" $J/fonts/conf.d/
done
for conf in $J/fonts/root/etc/fonts/conf.d/*.conf; do
  [[ -e $conf ]] && cp -L "$conf" $J/fonts/conf.d/
done
cat > $J/fonts/fonts.conf <<CONF
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>$J/fonts/root/usr/share/fonts</dir>
  <cachedir>$J/fonts/cache</cachedir>
  <include ignore_missing="yes">$J/fonts/conf.d</include>
</fontconfig>
CONF

cat > $J/env.sh <<ENV
export PATH=$J/venv/bin:$J/node/bin:\$PATH
export PLAYWRIGHT_BROWSERS_PATH=$J/ms-playwright
export FONTCONFIG_FILE=$J/fonts/fonts.conf
export PYTHONPYCACHEPREFIX=$J/tmp/pycache
export TMPDIR=$J/tmp
ENV
. $J/env.sh
fc-cache -f >/dev/null
echo "families:"; fc-list : family | sort -u
echo "missing Chromium libraries:"
find $J/ms-playwright -name 'headless_shell' -o -name chrome -type f | head -2 \
  | xargs -r -n1 ldd | grep 'not found' | sort -u || true

say "renderer check against the bundled references"
cd $SRC
python -c "import sys; sys.path.insert(0, '.'); import rm_render; rm_render.check_assets(require_node=True); print('assets ok')"
python renderer/check_renderer.py
