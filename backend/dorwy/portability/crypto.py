"""Authenticated encrypted database snapshot export & restore (`DORWY_ENC_V1`).

Uses Python's standard library only (scrypt key derivation + SHA-256 CTR
keystream + HMAC-SHA256 encrypt-then-MAC authentication) so encrypted snapshots
always work completely offline with zero external native wheel dependencies.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import shutil
import sqlite3
import tempfile
import zlib
from pathlib import Path

MAGIC = b"DORWYENC1"
SALT_LEN = 16
NONCE_LEN = 16
TAG_LEN = 32


def _derive_keys(passphrase: str, salt: bytes) -> tuple[bytes, bytes]:
    if not passphrase:
        raise ValueError("Passphrase cannot be empty")
    secret = passphrase.encode("utf-8")
    if hasattr(hashlib, "scrypt"):
        master = hashlib.scrypt(secret, salt=salt, n=16384, r=8, p=1, dklen=64)
    else:  # pragma: no cover
        master = hashlib.pbkdf2_hmac("sha256", secret, salt, 200_000, dklen=64)
    return master[:32], master[32:]


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    blocks: list[bytes] = []
    produced = 0
    counter = 0
    while produced < length:
        block = hashlib.sha256(enc_key + nonce + counter.to_bytes(8, "big")).digest()
        blocks.append(block)
        produced += len(block)
        counter += 1
    return b"".join(blocks)[:length]


def encrypt_bytes(plaintext: bytes, passphrase: str) -> bytes:
    salt = os.urandom(SALT_LEN)
    nonce = os.urandom(NONCE_LEN)
    enc_key, mac_key = _derive_keys(passphrase, salt)

    compressed = zlib.compress(plaintext, level=6)
    stream = _keystream(enc_key, nonce, len(compressed))
    ciphertext = bytes(a ^ b for a, b in zip(compressed, stream))

    header_and_body = MAGIC + salt + nonce + ciphertext
    tag = hmac.new(mac_key, header_and_body, hashlib.sha256).digest()
    return header_and_body + tag


def decrypt_bytes(blob: bytes, passphrase: str) -> bytes:
    min_len = len(MAGIC) + SALT_LEN + NONCE_LEN + TAG_LEN
    if len(blob) < min_len or not blob.startswith(MAGIC):
        raise ValueError("Not a valid encrypted Dorwy snapshot")

    header_len = len(MAGIC)
    salt = blob[header_len : header_len + SALT_LEN]
    nonce = blob[header_len + SALT_LEN : header_len + SALT_LEN + NONCE_LEN]
    ciphertext = blob[header_len + SALT_LEN + NONCE_LEN : -TAG_LEN]
    tag = blob[-TAG_LEN:]

    enc_key, mac_key = _derive_keys(passphrase, salt)
    expected_tag = hmac.new(mac_key, blob[:-TAG_LEN], hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Invalid passphrase or corrupted encrypted snapshot")

    stream = _keystream(enc_key, nonce, len(ciphertext))
    compressed = bytes(a ^ b for a, b in zip(ciphertext, stream))
    try:
        return zlib.decompress(compressed)
    except zlib.error as exc:
        raise ValueError("Corrupted encrypted snapshot payload") from exc


def export_encrypted_snapshot(
    db_path: str | Path,
    target_path: str | Path,
    passphrase: str,
) -> dict:
    db_path = Path(db_path)
    target_path = Path(target_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_path = Path(tmp.name)

    try:
        source = sqlite3.connect(str(db_path))
        try:
            dest = sqlite3.connect(str(tmp_path))
            try:
                source.backup(dest)
            finally:
                dest.close()
        finally:
            source.close()

        raw_bytes = tmp_path.read_bytes()
        encrypted = encrypt_bytes(raw_bytes, passphrase)
        target_path.write_bytes(encrypted)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()

    return {
        "target_path": str(target_path),
        "raw_size_bytes": len(raw_bytes),
        "encrypted_size_bytes": target_path.stat().st_size,
        "format": "DORWY_ENC_V1",
    }


def restore_encrypted_snapshot(
    db_path: str | Path,
    source_path: str | Path,
    passphrase: str,
) -> dict:
    db_path = Path(db_path)
    source_path = Path(source_path)
    if not source_path.exists():
        raise FileNotFoundError(f"Encrypted snapshot not found: {source_path}")

    decrypted = decrypt_bytes(source_path.read_bytes(), passphrase)
    if not decrypted.startswith(b"SQLite format 3\x00"):
        raise ValueError("Decrypted payload is not a valid SQLite database")

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_path = Path(tmp.name)

    try:
        tmp_path.write_bytes(decrypted)
        check_conn = sqlite3.connect(str(tmp_path))
        try:
            integrity = [row[0] for row in check_conn.execute("PRAGMA integrity_check").fetchall()]
            if integrity != ["ok"]:
                raise ValueError(f"Restored snapshot failed integrity check: {integrity}")
        finally:
            check_conn.close()

        shutil.copy2(tmp_path, db_path)
        for suffix in ("-wal", "-shm"):
            stale = db_path.with_name(db_path.name + suffix)
            if stale.exists():
                stale.unlink()
    finally:
        if tmp_path.exists():
            tmp_path.unlink()

    return {
        "restored_from": str(source_path),
        "restored_to": str(db_path),
        "size_bytes": db_path.stat().st_size,
    }
