import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any, Optional

from core.config import config


def _secret_bytes() -> bytes:
    secret = (config.CREOVA_SECRET_KEY or os.getenv("CREOVA_SECRET_KEY") or "creova-dev-secret").encode("utf-8")
    return hashlib.sha256(secret).digest()


def hash_password(password: str) -> str:
    """Hash a user password using scrypt with a random 16-byte salt."""
    if not password or len(password) < 4:
        raise ValueError("Password must be at least 4 characters.")
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(derived).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against its stored scrypt hash in constant time."""
    if not password or not stored_hash or "$" not in stored_hash:
        return False
    try:
        scheme, salt_b64, hash_b64 = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode())
        expected = base64.urlsafe_b64decode(hash_b64.encode())
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=len(expected))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def create_session_token(user_id: int, email: str, ttl_hours: Optional[int] = None) -> str:
    """Create an HMAC-SHA256 signed session token (JWT-compatible compact payload)."""
    ttl = ttl_hours if ttl_hours is not None else config.TOKEN_TTL_HOURS
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "email": email,
        "iat": int(time.time()),
        "exp": int(time.time() + ttl * 3600),
    }
    h_b64 = base64.urlsafe_b64encode(json.dumps(header, separators=(",", ":")).encode()).rstrip(b"=").decode()
    p_b64 = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).rstrip(b"=").decode()
    signing_input = f"{h_b64}.{p_b64}".encode("utf-8")
    sig = hmac.new(_secret_bytes(), signing_input, hashlib.sha256).digest()
    s_b64 = base64.urlsafe_b64encode(sig).rstrip(b"=").decode()
    return f"{h_b64}.{p_b64}.{s_b64}"


def decode_session_token(token: str) -> Optional[dict[str, Any]]:
    """Verify signature & expiration of a session token and return payload or None."""
    if not token or token.count(".") != 2:
        return None
    try:
        h_b64, p_b64, s_b64 = token.split(".", 2)
        signing_input = f"{h_b64}.{p_b64}".encode("utf-8")
        expected_sig = hmac.new(_secret_bytes(), signing_input, hashlib.sha256).digest()
        padded_sig = s_b64 + "=" * (-len(s_b64) % 4)
        actual_sig = base64.urlsafe_b64decode(padded_sig.encode())
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        padded_payload = p_b64 + "=" * (-len(p_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded_payload.encode()).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def _xor_keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    """Derive deterministic CTR-mode SHA-256 keystream for authenticated fallback encryption."""
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def encrypt_token(plaintext: str) -> str:
    """Encrypt an OAuth token or secret before persisting it to the database."""
    if not plaintext:
        return ""
    if plaintext.startswith("enc:"):
        return plaintext
    try:
        from cryptography.fernet import Fernet

        fkey = base64.urlsafe_b64encode(_secret_bytes())
        ct = Fernet(fkey).encrypt(plaintext.encode("utf-8")).decode("utf-8")
        return f"enc:fernet:{ct}"
    except ImportError:
        nonce = secrets.token_bytes(16)
        key = _secret_bytes()
        data = plaintext.encode("utf-8")
        stream = _xor_keystream(key, nonce, len(data))
        cipher = bytes(a ^ b for a, b in zip(data, stream))
        mac = hmac.new(key, nonce + cipher, hashlib.sha256).digest()
        blob = base64.urlsafe_b64encode(nonce + mac + cipher).decode("utf-8")
        return f"enc:hmacctr:{blob}"


def decrypt_token(stored: str) -> str:
    """Decrypt an encrypted OAuth token stored in the database."""
    if not stored:
        return ""
    if stored.startswith("enc:fernet:"):
        from cryptography.fernet import Fernet

        fkey = base64.urlsafe_b64encode(_secret_bytes())
        ct = stored[len("enc:fernet:"):].encode("utf-8")
        return Fernet(fkey).decrypt(ct).decode("utf-8")
    if stored.startswith("enc:hmacctr:"):
        raw = base64.urlsafe_b64decode(stored[len("enc:hmacctr:"):].encode("utf-8"))
        nonce, mac, cipher = raw[:16], raw[16:48], raw[48:]
        key = _secret_bytes()
        expected_mac = hmac.new(key, nonce + cipher, hashlib.sha256).digest()
        if not hmac.compare_digest(mac, expected_mac):
            raise ValueError("Encrypted token authentication failed.")
        stream = _xor_keystream(key, nonce, len(cipher))
        return bytes(a ^ b for a, b in zip(cipher, stream)).decode("utf-8")
    return stored


def mask_secret(secret: str) -> str:
    """Return a masked display representation without exposing the secret value."""
    if not secret:
        return ""
    if len(secret) <= 8:
        return "****"
    return f"{secret[:4]}...{secret[-4:]}"
