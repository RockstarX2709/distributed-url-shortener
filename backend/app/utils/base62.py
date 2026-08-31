import secrets
import string

# 62-character alphabet
BASE62_ALPHABET = string.digits + string.ascii_lowercase + string.ascii_uppercase
BASE = len(BASE62_ALPHABET)

def encode_base62(num: int) -> str:
    """Encodes an integer into a Base62 string."""
    if num == 0:
        return BASE62_ALPHABET[0]
    
    chars = []
    while num > 0:
        num, rem = divmod(num, BASE)
        chars.append(BASE62_ALPHABET[rem])
    
    return "".join(reversed(chars))

def decode_base62(s: str) -> int:
    """Decodes a Base62 string back into an integer."""
    num = 0
    for char in s:
        idx = BASE62_ALPHABET.find(char)
        if idx == -1:
            raise ValueError(f"Invalid Base62 character: {char}")
        num = num * BASE + idx
    return num

def generate_random_short_code(length: int = 7) -> str:
    """
    Generates a cryptographically secure random Base62 short code.
    7 chars provide 62^7 ≈ 3.52 trillion unique combinations.
    """
    return "".join(secrets.choice(BASE62_ALPHABET) for _ in range(length))
