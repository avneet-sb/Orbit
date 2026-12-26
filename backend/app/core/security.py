import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt

from app.core.config import get_settings

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_KEY_LEN = 32

BUSINESS_JWT_AUDIENCE = "orbit-business"
DEVELOPER_JWT_AUDIENCE = "orbit-developer"
JWT_ISSUER = "orbit"

SENSITIVE_KEY_FRAGMENTS: tuple[str, ...] = (
    "password",
    "token",
    "secret",
    "jwt",
    "authorization",
    "cookie",
    "api_key",
    "hash",
    "credential",
    "private_key",
    "database_url",
)

_SENSITIVE_TEXT_PATTERN = re.compile(
    r"""(?i)(["']?[\w.-]*(?:"""
    + "|".join(SENSITIVE_KEY_FRAGMENTS)
    + r""")[\w.-]*["']?\s*[:=]\s*)(?:Bearer\s+\S+|"[^"]*"|'[^']*'|[^\s,;}\]]+)"""
)

_POSTGRES_URI_CREDENTIALS_PATTERN = re.compile(
    r"(?i)(postgres(?:ql)?(?:\+[a-z0-9_]+)?://[^:\s/@]+:)([^/\s]+)(@[^\s/@:]+)"
)


def redact_sensitive_metadata(value: Any) -> Any:
    """Recursively redact sensitive keys in structured metadata before Console display."""
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for k, v in value.items():
            key_lower = str(k).lower()
            if any(frag in key_lower for frag in SENSITIVE_KEY_FRAGMENTS):
                redacted[k] = "[REDACTED]"
            else:
                redacted[k] = redact_sensitive_metadata(v)
        return redacted
    if isinstance(value, list):
        return [redact_sensitive_metadata(item) for item in value]
    if isinstance(value, str):
        return _POSTGRES_URI_CREDENTIALS_PATTERN.sub(r"\1[REDACTED]\3", value)
    return value


def redact_sensitive_text(text: str | None) -> str | None:
    """Redact key=value, Header: value, JSON secret patterns, and DB URI credentials."""
    if text is None:
        return None

    def _replace(match: re.Match[str]) -> str:
        prefix = match.group(1)
        full = match.group(0)
        value_part = full[len(prefix) :]
        if value_part.startswith('"'):
            return f'{prefix}"[REDACTED]"'
        if value_part.startswith("'"):
            return f"{prefix}'[REDACTED]'"
        return f"{prefix}[REDACTED]"

    redacted = _SENSITIVE_TEXT_PATTERN.sub(_replace, text)
    return _POSTGRES_URI_CREDENTIALS_PATTERN.sub(r"\1[REDACTED]\3", redacted)


def hash_token(token: str) -> str:
    """Return a SHA-256 hex digest for a raw session token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(
    *,
    subject: str,
    session_id: str,
    audience: str = BUSINESS_JWT_AUDIENCE,
    expires_delta: timedelta | None = None,
) -> tuple[str, datetime]:
    """Create a signed JWT access token bound to a server-side session ID."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire_at = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.jwt_access_token_expire_minutes)
    )
    payload: dict[str, Any] = {
        "sub": subject,
        "sid": session_id,
        "aud": audience,
        "iss": JWT_ISSUER,
        "iat": int(now.timestamp()),
        "exp": int(expire_at.timestamp()),
    }
    token = jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return token, expire_at


def decode_access_token(
    token: str,
    *,
    audience: str = BUSINESS_JWT_AUDIENCE,
) -> dict[str, Any]:
    """Decode and validate a signed JWT access token."""
    settings = get_settings()
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        audience=audience,
        issuer=JWT_ISSUER,
    )


def hash_password(password: str) -> str:
    """Hash a plaintext password using scrypt with a random 16-byte salt."""
    if not password:
        raise ValueError("Password must not be empty.")
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_KEY_LEN,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash."""
    try:
        scheme, n_str, r_str, p_str, salt_hex, hash_hex = stored_hash.split("$")
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_str),
            r=int(r_str),
            p=int(p_str),
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except (ValueError, TypeError):
        return False
