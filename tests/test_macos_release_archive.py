"""The publisher rejects incomplete macOS packages before signing an update manifest."""

import plistlib
import zipfile

import pytest

from scripts.release import check_macos


def _archive(path, *, include_helper: bool) -> None:
    plist = plistlib.dumps({"CFBundleShortVersionString": "0.1.0", "CFBundleVersion": "2"})
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("Daylex.app/Contents/Info.plist", plist)
        zf.writestr("Daylex.app/Contents/_CodeSignature/CodeResources", b"sealed")
        zf.writestr("Daylex.app/Contents/Resources/whatsapp_bridge/bridge.js", b"bridge")
        if include_helper:
            zf.writestr("Daylex.app/Contents/Helpers/daylex-whatsapp-node", b"node")


def test_publisher_accepts_complete_macos_bundle(tmp_path) -> None:
    archive = tmp_path / "daylex-macos-0.1.0-b2.zip"
    _archive(archive, include_helper=True)
    check_macos(archive, "0.1.0", 2)


def test_publisher_rejects_bundle_without_whatsapp_runtime(tmp_path) -> None:
    archive = tmp_path / "daylex-macos-0.1.0-b2.zip"
    _archive(archive, include_helper=False)
    with pytest.raises(SystemExit, match="daylex-whatsapp-node"):
        check_macos(archive, "0.1.0", 2)
