"""tools/encrypt_file.py: Jennifer's cheat sheet is in the public repository only encrypted with the workshop password
(3.12.2026); the studio decrypts it in the browser (site/studio.js, decryptFile; tested in tests/e2e)."""
import importlib.util
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidTag

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("encrypt_file", ROOT / "tools" / "encrypt_file.py")
ef = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ef)
ENC = ROOT / "site" / "data" / "cheatsheet.pdf.enc"


def test_a_round_trip_and_a_wrong_password():
    blob = ef.encrypt(b"%PDF-1.4 test", "open sesame")
    assert blob[:6] == b"GRENC1" and b"%PDF" not in blob and ef.decrypt(blob, "open sesame") == b"%PDF-1.4 test"
    with pytest.raises(InvalidTag):
        ef.decrypt(blob, "open sesam")


def test_the_cheat_sheet_in_the_repository_is_unreadable_without_the_password():
    blob = ENC.read_bytes()
    assert blob[:6] == b"GRENC1" and b"%PDF" not in blob and b"Scurrell" not in blob and len(blob) > 100_000
    pw = ROOT / "tools" / "out" / "gate-password.txt"   # on the facilitator's laptop only (git-ignored)
    if pw.exists():
        assert ef.decrypt(blob, pw.read_text().strip())[:5] == b"%PDF-"
