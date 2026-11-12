#!/bin/bash
# Run on the existing Daylex host as root; only the static site and Caddy change.
set -euo pipefail
archive=${1:?Usage: deploy.sh uploaded-site.tar.gz release-id}
release=${2:?Missing release id}
[[ "$release" =~ ^[a-zA-Z0-9._-]+$ ]] || exit 2
base=/srv/daylex-site
target="$base/releases/$release"
test ! -e "$target"
mkdir -p "$target" /etc/caddy/sites-enabled
tar -xzf "$archive" -C "$target"
test -s "$target/index.html"
test -s "$target/release.json"
python3 - "$target" <<'PY'
import hashlib, json, pathlib, sys
root = pathlib.Path(sys.argv[1])
release = json.loads((root / 'release.json').read_text())
entry = release['windows']
artifact = root / entry['url']
assert artifact.resolve().is_relative_to(root.resolve())
assert artifact.stat().st_size == entry['bytes']
assert hashlib.sha256(artifact.read_bytes()).hexdigest() == entry['sha256']
assert release['macos'] is None
current = pathlib.Path('/srv/daylex-site/current/release.json')
if current.exists():
    prior = json.loads(current.read_text())['windows']
    if prior['url'] == entry['url'] and prior['sha256'] != entry['sha256']:
        raise ValueError('Immutable download URL changed: increment release build before publishing')
print('ARTIFACT_VERIFIED')
PY
chmod -R a+rX "$target"
backup="$base/rollback-$release"
mkdir "$backup"
cp /etc/caddy/Caddyfile "$backup/Caddyfile"
template=/opt/paperagent/src/paper_agent_server/deploy/Caddyfile.in
if test -f "$template"; then cp "$template" "$backup/backend-Caddyfile.in"; fi
if test -f /etc/caddy/sites-enabled/daylex.caddy; then cp /etc/caddy/sites-enabled/daylex.caddy "$backup/daylex.caddy"; fi
readlink "$base/current" > "$backup/previous-target" || true
rollback() {
  cp "$backup/Caddyfile" /etc/caddy/Caddyfile
  if test -f "$backup/backend-Caddyfile.in"; then cp "$backup/backend-Caddyfile.in" "$template"; fi
  if test -f "$backup/daylex.caddy"; then cp "$backup/daylex.caddy" /etc/caddy/sites-enabled/daylex.caddy; else rm -f /etc/caddy/sites-enabled/daylex.caddy; fi
  previous=$(cat "$backup/previous-target")
  if test -n "$previous"; then ln -sfn "$previous" "$base/current.rollback"; mv -Tf "$base/current.rollback" "$base/current"; else rm -f "$base/current"; fi
  caddy validate --adapter caddyfile --config /etc/caddy/Caddyfile && systemctl reload caddy
}
trap rollback ERR
install -m 644 "$target/site.caddy" /etc/caddy/sites-enabled/daylex.caddy
rm "$target/site.caddy"
if ! grep -qF 'import /etc/caddy/sites-enabled/*.caddy' /etc/caddy/Caddyfile; then
  printf '\nimport /etc/caddy/sites-enabled/*.caddy\n' >> /etc/caddy/Caddyfile
fi
if test -f "$template" && ! grep -qF 'import /etc/caddy/sites-enabled/*.caddy' "$template"; then
  printf '\n# Independently deployed static sites.\nimport /etc/caddy/sites-enabled/*.caddy\n' >> "$template"
fi
ln -s "$target" "$base/current.next"
mv -Tf "$base/current.next" "$base/current"
caddy validate --adapter caddyfile --config /etc/caddy/Caddyfile
systemctl reload caddy
# Existing HTTPS download host is available while the owner updates apex DNS.
test ! -e /opt/paperagent/updates/app || test -L /opt/paperagent/updates/app
ln -sfn "$base/current" /opt/paperagent/updates/app
curl --fail --silent https://api.daylex.it/updates/app/release.json
trap - ERR
printf '\nDEPLOYED %s; rollback files %s\n' "$release" "$backup"
