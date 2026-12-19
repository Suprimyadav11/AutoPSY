"""SHA-256 integrity helpers."""
from __future__ import annotations

import hashlib
from pathlib import Path


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def verify_file(path: str | Path, expected_hash: str) -> dict:
    """Recompute the hash of a stored original and compare with the recorded value."""
    actual = sha256_file(path)
    match = actual == expected_hash
    return {
        "match": match,
        "expected": expected_hash,
        "actual": actual,
        "message": (
            "Hash matches the recorded value — the file has not changed since it was hashed."
            if match
            else "Hash mismatch — the stored file differs from the recorded hash."
        ),
    }
