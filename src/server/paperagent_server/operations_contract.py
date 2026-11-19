"""Desktop operations v1. Dart constants are generated from this contract."""

from .access import KEY_BYTES, PREFIX

DEVICE_HEADER = "X-Daylex-Device"
CONSENT_HEADER = "X-Daylex-Disclosure"
AREA_HEADER = "X-Daylex-Area"
DISCLOSURE_VERSION = "1"
STATUS_PATH = "/v1/client/status"
PRESENCE_PATH = "/v1/client/presence"
HEARTBEAT_SECONDS = 30
ONLINE_SECONDS = 90
AREAS = ("chat", "settings", "document", "review", "library", "sources")

DART_CONSTANTS = {
    "accessKeyPrefix": PREFIX,
    "accessKeyLength": len(PREFIX) + (KEY_BYTES * 8 + 5) // 6,
    "deviceHeader": DEVICE_HEADER,
    "disclosureHeader": CONSENT_HEADER,
    "areaHeader": AREA_HEADER,
    "disclosureVersion": DISCLOSURE_VERSION,
    "serviceStatusPath": STATUS_PATH,
    "presencePath": PRESENCE_PATH,
    "heartbeatSeconds": HEARTBEAT_SECONDS,
}
