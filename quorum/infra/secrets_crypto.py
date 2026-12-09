"""Envelope encryption for customer-supplied vendor credentials.

Each credential gets its own random 256-bit data key (DEK). The DEK encrypts the
payload with AES-256-GCM and is itself wrapped (AES-256-GCM) under a master key
that comes from the environment (``DATA_CONNECTION_KEY``), never from the DB.
Both layers bind ``aad`` (``org_id|vendor``), so a ciphertext copied to another
org's row fails authentication.

Blob layout (bytes): ``magic(2) | key_version(2, big-endian) | wrap_nonce(12) |
wrapped_dek(48) | data_nonce(12) | ciphertext+tag``. The ``key_version`` is also
stored in its own column so a rotation job can find stale rows without
decrypting anything. Rotation = ``rewrap``: unwrap the DEK with the old master
and wrap it under the new one; the payload ciphertext is untouched.

Security rules for this module: plaintext and key material never appear in log
lines, exception messages or reprs. ``CredentialCryptoError`` carries only a
fixed, generic message.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_MAGIC = b"QC"
_NONCE_LEN = 12
_DEK_LEN = 32
_WRAPPED_DEK_LEN = _DEK_LEN + 16
_HEADER_LEN = len(_MAGIC) + 2
_MIN_BLOB_LEN = _HEADER_LEN + _NONCE_LEN + _WRAPPED_DEK_LEN + _NONCE_LEN + 16


class CredentialCryptoError(Exception):
    """Encryption/decryption failed. The message is deliberately generic."""


class CredentialKeyMissingError(CredentialCryptoError):
    """No usable master key is configured (fail closed)."""


def generate_master_key() -> str:
    """A fresh urlsafe-base64 256-bit key, suitable for ``DATA_CONNECTION_KEY``."""
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


def _decode_key(raw: str) -> bytes:
    text = raw.strip()
    try:
        key = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError):
        raise CredentialKeyMissingError("Invalid credential master key") from None
    if len(key) != 32:
        raise CredentialKeyMissingError("Invalid credential master key")
    return key


@dataclass(frozen=True)
class KeyRing:
    """The active master key plus decrypt-only previous versions."""

    active_version: int
    keys: Mapping[int, bytes] = field(repr=False)

    @classmethod
    def from_config(
        cls,
        active_key: str | None,
        active_version: int = 1,
        previous: str | None = None,
    ) -> KeyRing:
        """Build from settings; ``previous`` is ``"1:<key>,2:<key>"`` (decrypt-only)."""
        if not active_key or not active_key.strip():
            raise CredentialKeyMissingError("DATA_CONNECTION_KEY is not configured")
        if not 0 < active_version < 65536:
            raise CredentialKeyMissingError("Invalid credential key version")
        keys: dict[int, bytes] = {}
        for part in (previous or "").split(","):
            if not part.strip():
                continue
            version_text, _, raw = part.partition(":")
            try:
                version = int(version_text)
            except ValueError:
                raise CredentialKeyMissingError("Invalid previous credential keys") from None
            keys[version] = _decode_key(raw)
        keys[active_version] = _decode_key(active_key)
        return cls(active_version=active_version, keys=keys)

    def key_for(self, version: int) -> bytes:
        try:
            return self.keys[version]
        except KeyError:
            raise CredentialCryptoError("Unknown credential key version") from None


def _aad(aad: str) -> bytes:
    return aad.encode()


def encrypt_credentials(
    ring: KeyRing, credentials: Mapping[str, str], *, aad: str
) -> tuple[bytes, int]:
    """Encrypt ``credentials`` -> ``(blob, key_version)``."""
    dek = AESGCM.generate_key(bit_length=256)
    wrap_nonce, data_nonce = os.urandom(_NONCE_LEN), os.urandom(_NONCE_LEN)
    plaintext = json.dumps(dict(credentials), separators=(",", ":")).encode()
    ciphertext = AESGCM(dek).encrypt(data_nonce, plaintext, _aad(aad))
    wrapped = AESGCM(ring.key_for(ring.active_version)).encrypt(wrap_nonce, dek, _aad(aad))
    version = ring.active_version
    blob = _MAGIC + version.to_bytes(2, "big") + wrap_nonce + wrapped + data_nonce + ciphertext
    return blob, version


def _split(blob: bytes) -> tuple[int, bytes, bytes, bytes, bytes]:
    if len(blob) < _MIN_BLOB_LEN or blob[: len(_MAGIC)] != _MAGIC:
        raise CredentialCryptoError("Credential blob is malformed")
    version = int.from_bytes(blob[2:4], "big")
    pos = _HEADER_LEN
    wrap_nonce = blob[pos : pos + _NONCE_LEN]
    pos += _NONCE_LEN
    wrapped = blob[pos : pos + _WRAPPED_DEK_LEN]
    pos += _WRAPPED_DEK_LEN
    data_nonce = blob[pos : pos + _NONCE_LEN]
    return version, wrap_nonce, wrapped, data_nonce, blob[pos + _NONCE_LEN :]


def decrypt_credentials(ring: KeyRing, blob: bytes, *, aad: str) -> dict[str, str]:
    version, wrap_nonce, wrapped, data_nonce, ciphertext = _split(bytes(blob))
    try:
        dek = AESGCM(ring.key_for(version)).decrypt(wrap_nonce, wrapped, _aad(aad))
        data = json.loads(AESGCM(dek).decrypt(data_nonce, ciphertext, _aad(aad)))
    except (InvalidTag, CredentialCryptoError, ValueError):
        # ``from None``: keep the chain free of anything that could echo key material.
        raise CredentialCryptoError("Credential decryption failed") from None
    if not isinstance(data, dict):
        raise CredentialCryptoError("Credential decryption failed")
    return {str(k): str(v) for k, v in data.items()}


def blob_key_version(blob: bytes) -> int:
    return _split(bytes(blob))[0]


def rewrap(ring: KeyRing, blob: bytes, *, aad: str) -> tuple[bytes, int]:
    """Re-wrap the data key under the active master key (payload untouched)."""
    version, wrap_nonce, wrapped, data_nonce, ciphertext = _split(bytes(blob))
    try:
        dek = AESGCM(ring.key_for(version)).decrypt(wrap_nonce, wrapped, _aad(aad))
    except (InvalidTag, CredentialCryptoError):
        raise CredentialCryptoError("Credential rotation failed") from None
    new_nonce = os.urandom(_NONCE_LEN)
    new_wrapped = AESGCM(ring.key_for(ring.active_version)).encrypt(new_nonce, dek, _aad(aad))
    version = ring.active_version
    blob = _MAGIC + version.to_bytes(2, "big") + new_nonce + new_wrapped + data_nonce + ciphertext
    return blob, version


def mask_secret(value: str) -> str:
    """Display hint for a secret: last 4 chars only when the value is long enough."""
    if len(value) >= 12:
        return f"••••{value[-4:]}"
    return "••••"


def load_key_ring(settings: object) -> KeyRing:
    """The key ring from ``Settings``; raises ``CredentialKeyMissingError`` (fail closed)."""
    return KeyRing.from_config(
        getattr(settings, "data_connection_key", None),
        getattr(settings, "data_connection_key_version", 1),
        getattr(settings, "data_connection_previous_keys", None),
    )
