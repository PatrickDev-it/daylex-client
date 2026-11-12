#!/usr/bin/env bash
# Private, version-pinned Italian engine. Preserve the distribution's LGPL and third-party notices.
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
root=/opt/paperagent/grammar
archive=/tmp/daylex-languagetool-6.6.zip
sha=53600506b399bb5ffe1e4c8dec794fd378212f14aaf38ccef9b6f89314d11631
apt-get install -y --no-install-recommends openjdk-21-jre-headless
if ! echo "$sha  $archive" | sha256sum --check --status; then
    curl --fail --location --retry 3 https://languagetool.org/download/LanguageTool-6.6.zip -o "$archive"
fi
echo "$sha  $archive" | sha256sum --check
mkdir -p "$root"
python3 - "$archive" "$root" <<'PY'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as archive:
    archive.extractall(sys.argv[2])
PY
install -m 644 "$here/paperagent-grammar.service" /etc/systemd/system/paperagent-grammar.service
install -m 644 "$here/grammar.properties" /etc/paperagent/grammar.properties
systemctl daemon-reload
systemctl enable --now paperagent-grammar
systemctl is-active --quiet paperagent-grammar
