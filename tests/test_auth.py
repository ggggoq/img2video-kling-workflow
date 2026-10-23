from __future__ import annotations

import jwt
import pytest

from kling_workflow.auth import AuthError, encode_token


def test_token_has_exact_short_lived_hs256_claims():
    token = encode_token("test-ak", "test-sk", now=1_800_000_000)

    claims = jwt.decode(
        token,
        "test-sk",
        algorithms=["HS256"],
        options={"verify_exp": False, "verify_nbf": False},
    )

    assert claims == {
        "iss": "test-ak",
        "exp": 1_800_001_800,
        "nbf": 1_799_999_995,
    }
    assert jwt.get_unverified_header(token) == {"alg": "HS256", "typ": "JWT"}


def test_token_generation_rejects_empty_keys_without_echoing_values():
    with pytest.raises(AuthError) as caught:
        encode_token("", "private-sk", now=100)

    assert "private-sk" not in str(caught.value)
