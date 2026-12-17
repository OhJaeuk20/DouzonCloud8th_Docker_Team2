"""로그인 확인 (명세 2장: 세션 쿠키 sid). 다른 서비스도 `Depends(current_member)`로 쓴다."""
from fastapi import Request

from common import db, session
from common.errors import ApiError

COOKIE = "sid"


def _find_member(member_id: int) -> dict | None:
    rows = db.query("SELECT member_id, login_id, nickname, burner_count, is_admin FROM member "
                    "WHERE member_id = %s AND status = 'ACTIVE'", (member_id,))
    return rows[0] if rows else None


def current_member(request: Request) -> dict:
    """세션 쿠키가 유효하고 탈퇴하지 않은 회원이면 회원 행을, 아니면 401 LOGIN_REQUIRED."""
    member_id = session.get(request.cookies.get(COOKIE))
    member = _find_member(member_id) if member_id else None
    if member is None:
        raise ApiError(401, "LOGIN_REQUIRED", "로그인이 필요합니다")
    return member


def current_member_optional(request: Request) -> dict | None:
    """current_member와 같지만 로그인하지 않았으면(쿠키 없음·만료) 401 대신 None."""
    member_id = session.get(request.cookies.get(COOKIE))
    return _find_member(member_id) if member_id else None
