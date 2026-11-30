"""Encryption for the API keys inside backups (core/desktop/backup.py) and for remembering the backup
password on this PC.

encrypt / decrypt: AES-256-GCM with a key derived from your backup password by scrypt (random salt and
nonce each time; GCM also detects a wrong password or a changed file). Library: pycryptodomex.
protect / unprotect: Windows DPAPI (CryptProtectData) - only your Windows account on this PC can read it;
used to keep the backup password so the automatic backups can encrypt without asking.
"""
import base64
import ctypes
import json
from ctypes import wintypes

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 1


class WrongPassword(Exception):
    pass


def _key(password, salt):
    from Cryptodome.Protocol.KDF import scrypt
    return scrypt(password.encode("utf-8"), salt, 32, N=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P)


def encrypt(data, password):
    """bytes + password -> a small JSON document (bytes) holding the encrypted data."""
    from Cryptodome.Cipher import AES
    from Cryptodome.Random import get_random_bytes
    if not password:
        raise ValueError("A backup password is needed")
    salt = get_random_bytes(16)
    c = AES.new(_key(password, salt), AES.MODE_GCM)
    ct, tag = c.encrypt_and_digest(data)
    b64 = lambda x: base64.b64encode(x).decode("ascii")
    return json.dumps({"v": 1, "kdf": "scrypt", "n": SCRYPT_N, "r": SCRYPT_R, "p": SCRYPT_P, "cipher": "AES-256-GCM",
                       "salt": b64(salt), "nonce": b64(c.nonce), "tag": b64(tag), "data": b64(ct)}).encode("utf-8")


def decrypt(blob, password):
    """The document from encrypt() + password -> bytes. Raises WrongPassword (or ValueError for a broken file)."""
    from Cryptodome.Cipher import AES
    from Cryptodome.Protocol.KDF import scrypt
    try:
        d = json.loads(blob)
        unb = lambda k: base64.b64decode(d[k])
        n, r, p = int(d.get("n", SCRYPT_N)), int(d.get("r", SCRYPT_R)), int(d.get("p", SCRYPT_P))
        if not (2 ** 10 <= n <= 2 ** 20 and 1 <= r <= 16 and 1 <= p <= 4):     # a crafted file can't make it eat all memory
            raise ValueError("unexpected scrypt parameters")
        key = scrypt((password or "").encode("utf-8"), unb("salt"), 32, N=n, r=r, p=p)
        c = AES.new(key, AES.MODE_GCM, nonce=unb("nonce"))
    except (ValueError, KeyError, TypeError) as e:
        raise ValueError("The encrypted keys in this backup are damaged") from e
    try:
        return c.decrypt_and_verify(unb("data"), unb("tag"))
    except ValueError as e:
        raise WrongPassword("Wrong backup password") from e


# ---------------------------------------------------------------- DPAPI (this Windows account only)
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data):
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _take(blob):
    out = ctypes.string_at(blob.pbData, blob.cbData)
    ctypes.windll.kernel32.LocalFree(blob.pbData)
    return out


def protect(data):
    src, _buf = _blob(data)
    out = _Blob()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(src), "Streamlink YouTube GUI", None, None, None, 0x1, ctypes.byref(out)):
        raise OSError("Windows couldn't protect the data")
    return _take(out)


def unprotect(data):
    src, _buf = _blob(data)
    out = _Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(out)):
        raise OSError("Windows couldn't read the protected data (another Windows account or PC?)")
    return _take(out)
