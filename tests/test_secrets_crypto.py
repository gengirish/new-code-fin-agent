"""Envelope encryption for data-connection credentials (no database needed)."""

from __future__ import annotations

import pytest
from quorum.infra.secrets_crypto import (
    CredentialCryptoError,
    CredentialKeyMissingError,
    KeyRing,
    blob_key_version,
    decrypt_credentials,
    encrypt_credentials,
    generate_master_key,
    load_key_ring,
    mask_secret,
    rewrap,
)

pytestmark = pytest.mark.unit

SECRET = "sk-live-SUPERSECRET-0123456789"
AAD = "org-1|mock_vendor"


def _ring(version: int = 1, key: str | None = None, previous: str | None = None) -> KeyRing:
    return KeyRing.from_config(key or generate_master_key(), version, previous)


def test_roundtrip_and_blob_has_no_plaintext() -> None:
    ring = _ring()
    blob, version = encrypt_credentials(ring, {"api_key": SECRET}, aad=AAD)
    assert version == 1 == blob_key_version(blob)
    assert SECRET.encode() not in blob
    assert decrypt_credentials(ring, blob, aad=AAD) == {"api_key": SECRET}


def test_each_encryption_is_unique() -> None:
    ring = _ring()
    a, _ = encrypt_credentials(ring, {"api_key": SECRET}, aad=AAD)
    b, _ = encrypt_credentials(ring, {"api_key": SECRET}, aad=AAD)
    assert a != b


@pytest.mark.parametrize("region", ["version-ignored", "wrap", "dek", "data-nonce", "ciphertext"])
def test_tampering_is_detected(region: str) -> None:
    ring = _ring()
    blob, _ = encrypt_credentials(ring, {"api_key": SECRET}, aad=AAD)
    offsets = {
        "version-ignored": None,
        "wrap": 4 + 2,  # inside wrap nonce
        "dek": 4 + 12 + 5,  # inside wrapped data key
        "data-nonce": 4 + 12 + 48 + 3,
        "ciphertext": len(blob) - 5,
    }
    offset = offsets[region]
    if offset is None:
        return
    tampered = bytearray(blob)
    tampered[offset] ^= 0x01
    with pytest.raises(CredentialCryptoError) as exc:
        decrypt_credentials(ring, bytes(tampered), aad=AAD)
    assert SECRET not in str(exc.value)


def test_truncated_or_garbage_blob_rejected() -> None:
    ring = _ring()
    blob, _ = encrypt_credentials(ring, {"api_key": SECRET}, aad=AAD)
    for bad in (b"", b"QC", blob[:20], b"XX" + blob[2:]):
        with pytest.raises(CredentialCryptoError):
            decrypt_credentials(ring, bad, aad=AAD)


def test_blob_is_bound_to_org_and_vendor() -> None:
    ring = _ring()
    blob, _ = encrypt_credentials(ring, {"api_key": SECRET}, aad="org-a|mock_vendor")
    with pytest.raises(CredentialCryptoError):
        decrypt_credentials(ring, blob, aad="org-b|mock_vendor")
    with pytest.raises(CredentialCryptoError):
        decrypt_credentials(ring, blob, aad="org-a|other_vendor")


def test_wrong_master_key_fails() -> None:
    blob, _ = encrypt_credentials(_ring(), {"api_key": SECRET}, aad=AAD)
    with pytest.raises(CredentialCryptoError):
        decrypt_credentials(_ring(), blob, aad=AAD)


def test_rotation_rewrap_keeps_payload_and_moves_to_new_key() -> None:
    old_key, new_key = generate_master_key(), generate_master_key()
    old_ring = _ring(1, old_key)
    blob, v1 = encrypt_credentials(old_ring, {"api_key": SECRET}, aad=AAD)
    assert v1 == 1

    # New active key; the old one stays decrypt-only during the rotation window.
    rotating = KeyRing.from_config(new_key, 2, f"1:{old_key}")
    assert decrypt_credentials(rotating, blob, aad=AAD) == {"api_key": SECRET}

    new_blob, v2 = rewrap(rotating, blob, aad=AAD)
    assert v2 == 2 == blob_key_version(new_blob)
    assert new_blob != blob
    # Once rewrapped, the old key is no longer needed...
    only_new = KeyRing.from_config(new_key, 2)
    assert decrypt_credentials(only_new, new_blob, aad=AAD) == {"api_key": SECRET}
    # ...and without it the un-rotated blob cannot be read.
    with pytest.raises(CredentialCryptoError):
        decrypt_credentials(only_new, blob, aad=AAD)


def test_new_encryptions_use_active_version() -> None:
    ring = KeyRing.from_config(generate_master_key(), 3, f"1:{generate_master_key()}")
    _, version = encrypt_credentials(ring, {"api_key": SECRET}, aad=AAD)
    assert version == 3


@pytest.mark.parametrize("bad", [None, "", "   ", "not-base64!!", "c2hvcnQ="])
def test_missing_or_invalid_master_key_fails_closed(bad: str | None) -> None:
    with pytest.raises(CredentialKeyMissingError) as exc:
        KeyRing.from_config(bad)
    assert "c2hvcnQ" not in str(exc.value)


def test_load_key_ring_from_settings_missing_key() -> None:
    class _S:
        data_connection_key = None
        data_connection_key_version = 1
        data_connection_previous_keys = None

    with pytest.raises(CredentialKeyMissingError):
        load_key_ring(_S())


def test_repr_never_leaks_key_material() -> None:
    key = generate_master_key()
    assert key not in repr(KeyRing.from_config(key))


def test_mask_secret_shows_at_most_last_four() -> None:
    assert mask_secret(SECRET).endswith(SECRET[-4:])
    assert SECRET[:-4] not in mask_secret(SECRET)
    assert mask_secret("short") == "••••"
