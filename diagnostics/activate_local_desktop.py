"""One-time owner-authorized setup; secrets stay in memory and Windows Credential Manager."""
import ctypes
import json
import subprocess
import urllib.request
from ctypes import wintypes as W
from pathlib import Path


class Credential(ctypes.Structure):
    _fields_ = [('Flags', W.DWORD), ('Type', W.DWORD), ('TargetName', W.LPWSTR),
                ('Comment', W.LPWSTR), ('LastWritten', W.FILETIME),
                ('CredentialBlobSize', W.DWORD), ('CredentialBlob', ctypes.POINTER(ctypes.c_ubyte)),
                ('Persist', W.DWORD), ('AttributeCount', W.DWORD), ('Attributes', W.LPVOID),
                ('TargetAlias', W.LPWSTR), ('UserName', W.LPWSTR)]


api = ctypes.WinDLL('Advapi32.dll', use_last_error=True)
api.CredReadW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.POINTER(ctypes.POINTER(Credential))]
api.CredReadW.restype = W.BOOL
api.CredWriteW.argtypes = [ctypes.POINTER(Credential), W.DWORD]
api.CredWriteW.restype = W.BOOL
api.CredDeleteW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD]
api.CredDeleteW.restype = W.BOOL
api.CredFree.argtypes = [W.LPVOID]


def read(target):
    pointer = ctypes.POINTER(Credential)()
    if not api.CredReadW(target, 1, 0, ctypes.byref(pointer)):
        if ctypes.get_last_error() == 1168:
            return None
        raise OSError('Credential read failed')
    try:
        value = pointer.contents
        return ctypes.string_at(value.CredentialBlob, value.CredentialBlobSize)
    finally:
        api.CredFree(pointer)


def write(target, value):
    buffer = (ctypes.c_ubyte * len(value)).from_buffer_copy(value)
    credential = Credential(Type=1, TargetName=target, CredentialBlobSize=len(value),
                            CredentialBlob=buffer, Persist=2)
    if not api.CredWriteW(ctypes.byref(credential), 0) or read(target) != value:
        raise OSError('Credential write verification failed')


def main():
    active = 'Daylex/daylex.access.v1'
    pending = 'Daylex/daylex.access.qa.pending'
    backup = 'Daylex/daylex.access.before-qa-20261107'
    holder = 'Patrick-Windows-QA-20261107'
    old = read(active)
    record = json.loads(old) if old else {}
    key = read(pending)
    if not key:
        issued = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', 'gpu',
                                 f'sudo daylex key add {holder}'], capture_output=True, check=True)
        key = issued.stdout.strip()
        if not key.startswith(b'dlx_') or len(key) != 47:
            raise RuntimeError('Issuer returned an unexpected key format')
        write(pending, key)
    request = urllib.request.Request('https://api.daylex.it/v1/tools',
                                     headers={'Authorization': 'Bearer ' + key.decode('ascii')})
    with urllib.request.urlopen(request, timeout=20) as response:
        if response.status != 200:
            raise RuntimeError('Server did not accept the issued key')
    if old and read(backup) is None:
        write(backup, old)
    # The owner checked the disclosure in the attached login screenshot.
    record.update(key=key.decode('ascii'), validated=True, disclosure='1')
    write(active, json.dumps(record).encode('utf-8'))
    if not api.CredDeleteW(pending, 1, 0):
        raise OSError('Pending credential cleanup failed')
    evidence = {'holder': holder, 'httpStatus': 200, 'format': 'dlx_', 'storedInWindowsVault': True,
                'previousCredentialBackedUpInVault': old is not None, 'deviceBindingEnforcedOnServer': False}
    Path('diagnostics/backtest/local-activation.json').write_text(json.dumps(evidence, indent=2), encoding='utf-8')
    print('Dedicated desktop key accepted by the server and saved in Windows Credential Manager; no key printed.')


if __name__ == '__main__':
    main()
