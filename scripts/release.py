"""Publishes a new version of the app: every installed Daylex finds it within half an hour and updates itself.

Run on the publishing workstation (the one holding the release key), from paper_agent_server:

    python scripts/release.py keygen                          once: the signing key, see below
    python scripts/release.py publish windows [--notes TEXT]  packs paper_agent/build/windows/x64/runner/Release
    python scripts/release.py publish macos ARCHIVE [--notes TEXT]
                                                              the zip build_macos.sh wrote on the Mac
    python scripts/release.py source macos                    the sources to build from on a Mac:
                                                              unzip there, then `bash build_macos.sh`

The version is paper_agent/pubspec.yaml's `version: X.Y.Z+BUILD`: raise BUILD, build, then publish. The app
compares builds only, and the archive must have been built from that same version (checked here, in the
binary): an archive older than its manifest would offer itself again after every update.

A release is a zip and a manifest, `{"payload": "<json>", "signature": "<base64>"}`, uploaded over ssh to
UPDATES_DIR on the host ("daylex publish") and served by Caddy at https://PUBLIC_HOST/UPDATES_PATH/
(deploy/common.env). The payload is signed with the Ed25519 key in ~/.daylex/release-signing.pem; the app
accepts only what RELEASE_PUBLIC_KEY verifies, so a server that is broken into cannot hand it other code.
Lose that key and every computer needs one manual install of a build trusting the new one: keep a copy of it
offline.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import plistlib
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.gen_dart import channel_url  # the address the app is built with

APP = ROOT.parent / "paper_agent"
COMMON_ENV = ROOT / "deploy" / "common.env"
SIGNING_KEY = Path.home() / ".daylex" / "release-signing.pem"
WINDOWS_BUILD = APP / "build" / "windows" / "x64" / "runner" / "Release"
WINDOWS_EXE = "paper_agent.exe"  # BINARY_NAME in paper_agent/windows/CMakeLists.txt
MAC_PLIST = "Daylex.app/Contents/Info.plist"
DIST = APP / "dist"
# What a Mac needs to build the app, and nothing else: no build output, no caches, no other platform.
MAC_SOURCES = [
    "pubspec.yaml",
    "pubspec.lock",
    "analysis_options.yaml",
    "l10n.yaml",
    ".metadata",
    "README.md",
    "LEGGIMI-MAC.txt",
    "build_macos.sh",
    "tool/check_macos_runtime.sh",
    "lib",
    "assets",
    "macos",
    "whatsapp_bridge",
]
MAC_SKIPPED = {"ephemeral", "Pods", "xcuserdata", ".DS_Store", "node_modules"}


def env() -> dict[str, str]:
    from paperagent_server.config import read_env_file

    return read_env_file(COMMON_ENV)


def app_version() -> tuple[str, int]:
    text = (APP / "pubspec.yaml").read_text(encoding="utf-8")
    match = re.search(r"^version:\s*(\d+\.\d+\.\d+)\+(\d+)\s*$", text, re.MULTILINE)
    if not match:
        sys.exit("paper_agent/pubspec.yaml: no `version: X.Y.Z+BUILD`")
    return match[1], int(match[2])


def archive_name(platform: str, version: str, build: int) -> str:
    return f"daylex-{platform}-{version}-b{build}.zip"


def keygen(force: bool) -> None:
    if SIGNING_KEY.exists() and not force:
        sys.exit(f"{SIGNING_KEY} exists. A new key cuts every installed app off its updates until a manual "
                 "install: --force only if that is meant.")
    key = Ed25519PrivateKey.generate()
    SIGNING_KEY.parent.mkdir(parents=True, exist_ok=True)
    SIGNING_KEY.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                              serialization.NoEncryption()))
    public = base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw,
                                                            serialization.PublicFormat.Raw)).decode()
    text = COMMON_ENV.read_text(encoding="utf-8")
    text, count = re.subn(r"^RELEASE_PUBLIC_KEY=.*$", f"RELEASE_PUBLIC_KEY={public}", text, flags=re.MULTILINE)
    if count != 1:
        sys.exit(f"{COMMON_ENV}: expected one RELEASE_PUBLIC_KEY= line")
    COMMON_ENV.write_text(text, encoding="utf-8", newline="\n")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "gen_dart.py")], check=True)
    print(f"wrote {SIGNING_KEY}: copy it somewhere offline now.\n"
          f"RELEASE_PUBLIC_KEY={public} is in deploy/common.env and the app: build it, install it by hand once.")


def pack_windows(version: str, build: int) -> Path:
    exe = WINDOWS_BUILD / WINDOWS_EXE
    if not exe.exists():
        sys.exit(f"no build at {WINDOWS_BUILD}: flutter build windows --release")
    # Flutter writes pubspec's version into the exe's version resource as "X.Y.Z+BUILD".
    built = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Item '{exe}').VersionInfo.ProductVersion"],
                           capture_output=True, text=True, check=True).stdout.strip()
    if built != f"{version}+{build}":
        sys.exit(f"{exe} is version {built}, pubspec.yaml says {version}+{build}: rebuild")
    bridge = APP / "whatsapp_bridge"
    node = shutil.which("node")
    if not node or not (bridge / "node_modules" / "whatsapp-web.js").exists():
        sys.exit("WhatsApp bridge requires Node and npm ci --omit=dev in paper_agent/whatsapp_bridge")
    DIST.mkdir(exist_ok=True)
    archive = DIST / archive_name("windows", version, build)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for file in sorted(WINDOWS_BUILD.rglob("*")):
            if file.is_file():
                zf.write(file, file.relative_to(WINDOWS_BUILD).as_posix())
        for file in sorted(bridge.rglob("*")):
            if file.is_file() and "node_modules/.cache" not in file.as_posix():
                zf.write(file, f"whatsapp_bridge/{file.relative_to(bridge).as_posix()}")
        zf.write(node, "whatsapp_bridge/node.exe")
    return archive


def check_macos(archive: Path, version: str, build: int) -> None:
    with zipfile.ZipFile(archive) as zf:
        required = (
            MAC_PLIST,
            "Daylex.app/Contents/_CodeSignature/CodeResources",
            "Daylex.app/Contents/Helpers/daylex-whatsapp-node",
            "Daylex.app/Contents/Resources/whatsapp_bridge/bridge.js",
        )
        members = set(zf.namelist())
        missing = [name for name in required if name not in members or not zf.getinfo(name).file_size]
        if missing:
            sys.exit(f"{archive.name} is missing release components: {', '.join(missing)}")
        corrupt = zf.testzip()
        if corrupt:
            sys.exit(f"{archive.name} has a corrupt entry: {corrupt}")
        try:
            info = plistlib.loads(zf.read(MAC_PLIST))
        except KeyError:
            sys.exit(f"{archive.name} has no {MAC_PLIST}: build it with build_macos.sh")
    built = f"{info.get('CFBundleShortVersionString')}+{info.get('CFBundleVersion')}"
    if built != f"{version}+{build}":
        sys.exit(f"{archive.name} is version {built}, pubspec.yaml says {version}+{build}")


def manifest(platform: str, archive: Path, version: str, build: int, notes: str) -> str:
    data = archive.read_bytes()
    payload = json.dumps({
        "platform": platform,
        "version": version,
        "build": build,
        "file": archive.name,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "notes": notes,
        "published": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }, ensure_ascii=False, separators=(",", ":"))
    pem = SIGNING_KEY.read_bytes() if SIGNING_KEY.exists() else sys.exit(f"no {SIGNING_KEY}: release.py keygen")
    key = serialization.load_pem_private_key(pem, password=None)
    assert isinstance(key, Ed25519PrivateKey)
    signature = key.sign(payload.encode())
    return json.dumps({"payload": payload, "signature": base64.b64encode(signature).decode()}, ensure_ascii=False)


def verify(text: str, public_key: str) -> dict:
    """The release a manifest describes, as the app reads it: only if [public_key] signed it."""
    outer = json.loads(text)
    Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key)).verify(
        base64.b64decode(outer["signature"]), outer["payload"].encode())
    return json.loads(outer["payload"])


def ssh(host: str, *command: str) -> str:
    return subprocess.run(["ssh", host, *command], stdout=subprocess.PIPE, text=True, check=True).stdout.strip()


def publish(platform: str, archive: Path | None, notes: str, host: str) -> None:
    values = env()
    url = channel_url(values)
    if url is None:
        sys.exit("deploy/common.env: PUBLIC_HOST, UPDATES_PATH and RELEASE_PUBLIC_KEY are needed (release.py keygen)")
    version, build = app_version()
    if platform == "windows" and archive is None:
        archive = pack_windows(version, build)
    if archive is None or not archive.is_file():
        sys.exit(f"no archive to publish for {platform}")
    if archive.name != archive_name(platform, version, build):
        sys.exit(f"{archive.name}: expected {archive_name(platform, version, build)} for pubspec's version")
    if platform == "macos":
        check_macos(archive, version, build)
    text = manifest(platform, archive, version, build, notes)
    verify(text, values["RELEASE_PUBLIC_KEY"])  # the key the app trusts, not only the one that signed
    staged = archive.with_name(f"{platform}.json")
    staged.write_text(text, encoding="utf-8", newline="\n")
    remote = ssh(host, "mktemp", "-d")
    subprocess.run(["scp", "-q", str(archive), str(staged), f"{host}:{remote}/"], check=True)
    staged.unlink()
    print(ssh(host, "sudo", "/opt/paperagent/bin/daylex", "publish", platform, remote))
    # What every app will read from now on.
    with urllib.request.urlopen(f"{url}/{platform}.json", timeout=20) as response:
        served = verify(response.read().decode(), values["RELEASE_PUBLIC_KEY"])
    if served["build"] != build:
        sys.exit(f"{url}/{platform}.json still serves build {served['build']}")
    print(f"{url}/{platform}.json: {served['version']}+{served['build']}, {served['size']} bytes, signed")


def pack_mac_sources(version: str, build: int) -> Path:
    """dist/Daylex-mac-X.Y.Z-bBUILD.zip: one Daylex-mac folder, scripts executable once unzipped on the Mac."""
    out = DIST / f"Daylex-mac-{version}-b{build}.zip"
    DIST.mkdir(exist_ok=True)
    files = []
    for name in MAC_SOURCES:
        path = APP / name
        if not path.exists():
            sys.exit(f"paper_agent/{name}: missing")
        found = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
        files += [p for p in found if not MAC_SKIPPED & set(p.relative_to(APP).parts)]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            info = zipfile.ZipInfo.from_file(path, f"Daylex-mac/{path.relative_to(APP).as_posix()}")
            info.create_system = 3  # unix: the mode below is read
            info.external_attr = (0o100755 if path.suffix == ".sh" else 0o100644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, path.read_bytes())
    print(f"{out} ({len(files)} files, {out.stat().st_size // 1024} KB)")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("keygen")
    gen.add_argument("--force", action="store_true")
    pub = sub.add_parser("publish")
    pub.add_argument("platform", choices=["windows", "macos"])
    pub.add_argument("archive", nargs="?", type=Path)
    pub.add_argument("--notes", default="")
    pub.add_argument("--host", default="gpu")
    src = sub.add_parser("source")
    src.add_argument("platform", choices=["macos"])
    args = parser.parse_args()
    if args.command == "keygen":
        keygen(args.force)
    elif args.command == "source":
        pack_mac_sources(*app_version())
    else:
        publish(args.platform, args.archive, args.notes, args.host)


if __name__ == "__main__":
    main()
