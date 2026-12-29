import pytest

from app.services.shortcode import (
    AliasValidationError,
    encode_base62,
    obfuscate_sequence_id,
    validate_custom_alias,
)
from app.services.url_validator import URLValidationError, validate_destination_url


def test_base62_and_bijective_permutation_uniqueness():
    assert encode_base62(0, min_length=6) == "000000"
    assert len(encode_base62(1000000, min_length=6)) == 6

    seen = {obfuscate_sequence_id(i) for i in range(1, 5001)}
    assert len(seen) == 5000
    assert all(len(code) == 6 and code.isalnum() for code in seen)


@pytest.mark.parametrize(
    "bad_url",
    [
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "file:///etc/passwd",
        "vbscript:msgbox(1)",
        "ftp://example.com/resource",
        "https://user:secret@example.com/path",
        "http://127.0.0.1:8000/admin",
        "http://localhost:5432/db",
        "http://10.0.0.1/internal",
        "http://192.168.1.1/router",
        "https://example.com/has space",
        "http://localhost:8000/loop",
        "not-a-url",
    ],
)
def test_url_validator_rejects_malicious_or_invalid_urls(bad_url):
    with pytest.raises(URLValidationError):
        validate_destination_url(bad_url)


def test_url_validator_accepts_valid_http_https():
    assert validate_destination_url("  https://example.com/docs?q=1  ") == "https://example.com/docs?q=1"
    assert validate_destination_url("http://news.ycombinator.com/item?id=1") == "http://news.ycombinator.com/item?id=1"


@pytest.mark.parametrize("alias", ["api", "health", "metrics", "docs", "admin", "ab", "bad alias!"])
def test_custom_alias_validation_rejects_reserved_or_invalid(alias):
    with pytest.raises(AliasValidationError):
        validate_custom_alias(alias)


def test_create_url_rejects_invalid_destination_and_reserved_alias(client, user_headers):
    bad_url_res = client.post(
        "/api/urls",
        json={"long_url": "javascript:alert(document.cookie)"},
        headers=user_headers,
    )
    assert bad_url_res.status_code == 422

    reserved_res = client.post(
        "/api/urls",
        json={"long_url": "https://example.com", "custom_alias": "health"},
        headers=user_headers,
    )
    assert reserved_res.status_code == 422
