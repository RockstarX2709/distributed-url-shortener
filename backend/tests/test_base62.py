import pytest
from app.utils.base62 import encode_base62, decode_base62, generate_random_short_code, BASE62_ALPHABET

def test_base62_bijective_encoding():
    test_numbers = [0, 1, 61, 62, 100, 3844, 123456789, 9876543210]
    for num in test_numbers:
        encoded = encode_base62(num)
        decoded = decode_base62(encoded)
        assert decoded == num, f"Mismatch for {num}: encoded {encoded} -> decoded {decoded}"

def test_base62_invalid_characters():
    with pytest.raises(ValueError):
        decode_base62("invalid-chars!@#")

def test_random_short_code_generation():
    codes = set()
    for _ in range(1000):
        code = generate_random_short_code(7)
        assert len(code) == 7
        assert all(c in BASE62_ALPHABET for c in code)
        codes.add(code)
    
    # 1000 generated codes should be unique
    assert len(codes) == 1000
