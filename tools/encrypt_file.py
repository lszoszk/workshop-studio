#!/usr/bin/env python3
"""Encrypt a file for the public site with the workshop password, so the repository holds only unreadable bytes.

The studio decrypts it in the browser when a participant types the password (site/studio.js, openCheatsheet). Format:
b"GRENC1" + salt (16 bytes) + nonce (12) + AES-256-GCM ciphertext with its tag; the key is PBKDF2-HMAC-SHA256 of the
password, 600,000 iterations. It hides a file from anyone browsing the repository; it is not strong protection: the
password is printed on the seat cards, and site/gate.js holds its unsalted hash.

    python3 tools/encrypt_file.py ~/Downloads/Scurrell_2026_StayingtheExpertCheatSheet.pdf site/data/cheatsheet.pdf.enc \\
        --password-file tools/out/gate-password.txt

The password file stays out of the repository (tools/out/ is git-ignored); it must open the gate (site/gate.js).
"""
import argparse
import hashlib
import os
import re
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROOT = Path(__file__).resolve().parent.parent
MAGIC, ITERATIONS = b"GRENC1", 600_000


def key_of(password: str, salt: bytes) -> bytes:
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS).derive(password.encode())


def encrypt(data: bytes, password: str) -> bytes:
    salt, nonce = os.urandom(16), os.urandom(12)
    return MAGIC + salt + nonce + AESGCM(key_of(password, salt)).encrypt(nonce, data, None)


def decrypt(blob: bytes, password: str) -> bytes:
    if blob[:6] != MAGIC:
        raise ValueError("not a file made by encrypt_file.py")
    salt, nonce = blob[6:22], blob[22:34]
    return AESGCM(key_of(password, salt)).decrypt(nonce, blob[34:], None)   # a wrong password raises InvalidTag


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--password-file", type=Path, required=True)
    a = ap.parse_args()
    password = a.password_file.read_text(encoding="utf-8").strip()
    want = re.search(r"var HASH = '([0-9a-f]{64})'", (ROOT / "site/gate.js").read_text()).group(1)
    if hashlib.sha256(password.encode()).hexdigest() != want:
        raise SystemExit(f"The password in {a.password_file} does not open the gate (site/gate.js): nothing written")
    blob = encrypt(a.src.read_bytes(), password)
    assert decrypt(blob, password) == a.src.read_bytes()
    a.out.write_bytes(blob)
    print(f"{a.src.name} ({a.src.stat().st_size:,} bytes) -> {a.out} ({len(blob):,} bytes, encrypted)")


if __name__ == "__main__":
    main()
