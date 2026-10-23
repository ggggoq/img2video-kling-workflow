from __future__ import annotations

import time

import jwt


class AuthError(RuntimeError):
    """A token-generation failure with no key material in its message."""


def encode_token(access_key: str, secret_key: str, now: int | None = None) -> str:
    if not isinstance(access_key, str) or not access_key:
        raise AuthError("无法生成可灵访问令牌：Access Key 为空")
    if not isinstance(secret_key, str) or not secret_key:
        raise AuthError("无法生成可灵访问令牌：Secret Key 为空")
    if now is not None and (not isinstance(now, int) or isinstance(now, bool)):
        raise AuthError("无法生成可灵访问令牌：时间参数无效")

    issued = int(time.time()) if now is None else now
    try:
        return jwt.encode(
            {"iss": access_key, "exp": issued + 1800, "nbf": issued - 5},
            secret_key,
            algorithm="HS256",
            headers={"alg": "HS256", "typ": "JWT"},
        )
    except Exception:
        raise AuthError("无法生成可灵访问令牌") from None
