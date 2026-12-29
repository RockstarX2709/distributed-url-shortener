"""Collision-safe Base62 short-code generation and custom alias validation."""

import math
import re
import secrets

from sqlalchemy import text
from sqlalchemy.orm import Session

BASE62_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
BASE = 62
CODE_SPACE_6 = BASE**6  # 56,800,235,584 unique 6-character codes
# Affine permutation parameters coprime to 62^6 = 2^6 * 31^6 (odd and not divisible by 31)
PERM_MULT = 34987654321
PERM_OFFSET = 19283746501
assert math.gcd(PERM_MULT, CODE_SPACE_6) == 1

ALIAS_REGEX = re.compile(r"^[a-zA-Z0-9_-]{3,32}$")
RESERVED_ALIASES = {
    "api",
    "health",
    "metrics",
    "docs",
    "redoc",
    "openapi.json",
    "auth",
    "admin",
    "dashboard",
    "settings",
    "analytics",
    "urls",
    "keys",
    "login",
    "register",
    "logout",
    "static",
    "assets",
    "favicon.ico",
    "robots.txt",
}


class AliasValidationError(ValueError):
    """Raised when a custom alias fails format or reservation rules."""


def encode_base62(num: int, min_length: int = 6) -> str:
    """Encode a non-negative integer into a Base62 string."""
    if num < 0:
        raise ValueError("Number must be non-negative")
    if num == 0:
        return BASE62_ALPHABET[0] * min_length

    chars = []
    while num > 0:
        num, rem = divmod(num, BASE)
        chars.append(BASE62_ALPHABET[rem])
    encoded = "".join(reversed(chars))
    if len(encoded) < min_length:
        encoded = (BASE62_ALPHABET[0] * (min_length - len(encoded))) + encoded
    return encoded


def obfuscate_sequence_id(seq_id: int) -> str:
    """Bijectively permute a monotonic sequence ID before Base62 encoding.

    For the first 56.8 billion sequence IDs, (seq_id * PERM_MULT + PERM_OFFSET) mod 62^6
    is a strict 1-to-1 permutation, guaranteeing zero collisions while preventing
    sequential enumeration of generated URLs.
    """
    if seq_id < CODE_SPACE_6:
        permuted = (seq_id * PERM_MULT + PERM_OFFSET) % CODE_SPACE_6
        return encode_base62(permuted, min_length=6)
    return encode_base62(seq_id, min_length=7)


def validate_custom_alias(alias: str) -> str:
    """Validate user-supplied custom alias against allowed characters and reserved routes."""
    if not ALIAS_REGEX.match(alias):
        raise AliasValidationError(
            "Custom alias must be 3-32 characters and contain only letters, digits, '-' or '_'"
        )
    if alias.lower() in RESERVED_ALIASES:
        raise AliasValidationError(f"Alias '{alias}' is reserved and cannot be used")
    return alias


def next_short_code(db: Session) -> str:
    """Generate a guaranteed collision-safe short code using PostgreSQL sequence + Base62."""
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "postgresql":
        seq_id = db.execute(text("SELECT nextval('short_code_id_seq')")).scalar_one()
        return obfuscate_sequence_id(int(seq_id))

    # Fallback for SQLite unit tests without PostgreSQL sequences
    rand_id = secrets.randbelow(CODE_SPACE_6)
    return encode_base62(rand_id, min_length=6)
