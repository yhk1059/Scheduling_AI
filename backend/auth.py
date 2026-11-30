"""Supabase Auth에서 LLM 요청의 로그인 토큰을 확인한다."""

import json
import os
import re
from http.client import HTTPException
from urllib import error, request

from backend.domain.constants import AUTH_TIMEOUT_S


class AuthRejected(Exception):
    """토큰 누락 또는 인증 거절."""


class AuthUnavailable(Exception):
    """인증 서버 연결 실패, 시간 초과 또는 예상 밖 응답."""


class AuthConfigError(Exception):
    """Supabase Auth 환경 변수 누락."""


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """다른 주소에 인증 헤더를 보내지 않는다."""
        return None


def bearer_token(authorization: str | None) -> str:
    match = re.fullmatch(r"Bearer +([A-Za-z0-9._~+/-]+=*)", authorization or "", re.IGNORECASE | re.ASCII)
    if match is None:
        raise AuthRejected
    return match[1]


def fetch_user_id(token: str, *, url: str, anon_key: str, timeout: float) -> str:
    try:
        req = request.Request(
            f"{url.rstrip('/')}/auth/v1/user",
            headers={"apikey": anon_key, "Authorization": f"Bearer {token}"},
            method="GET",
        )
        with request.build_opener(_NoRedirect()).open(req, timeout=timeout) as response:
            if response.status != 200:
                raise AuthUnavailable
            user = json.loads(response.read())
    except error.HTTPError as exc:
        exc.close()
        if exc.code in (401, 403):
            raise AuthRejected from None
        raise AuthUnavailable from None
    except (OSError, HTTPException, ValueError):
        raise AuthUnavailable from None

    user_id = user.get("id") if isinstance(user, dict) else None
    if not isinstance(user_id, str) or not user_id:
        raise AuthUnavailable
    return user_id


def verify_token(token: str) -> str:
    url = os.environ.get("NEXT_PUBLIC_SUPABASE_URL")
    anon_key = os.environ.get("NEXT_PUBLIC_SUPABASE_ANON_KEY")
    if not url or not anon_key:
        raise AuthConfigError
    return fetch_user_id(token, url=url, anon_key=anon_key, timeout=AUTH_TIMEOUT_S)
