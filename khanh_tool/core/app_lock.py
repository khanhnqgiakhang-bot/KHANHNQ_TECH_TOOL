"""
khanh_tool.core.app_lock
Bam va kiem tra mat khau mo tool. Dang luu: pbkdf2$<so vong>$<salt hex>$<hash hex>.
Ban cu luu SHA-256 khong salt (64 ky tu hex): van mo duoc, app tu doi sang dang moi.
"""
from __future__ import annotations

import hashlib
import hmac
import os

_ITERATIONS = 300_000


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ITERATIONS)
    return f"pbkdf2${_ITERATIONS}${salt.hex()}${digest.hex()}"


def is_legacy(stored: str) -> bool:
    return not stored.startswith("pbkdf2$")


def verify_password(password: str, stored: str) -> bool:
    raw = password.encode("utf-8")
    if is_legacy(stored):
        return hmac.compare_digest(hashlib.sha256(raw).hexdigest().encode(), stored.lower().encode())
    try:
        _, rounds, salt, digest = stored.split("$")
        actual = hashlib.pbkdf2_hmac("sha256", raw, bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(actual, bytes.fromhex(digest))
    except ValueError:
        return False
