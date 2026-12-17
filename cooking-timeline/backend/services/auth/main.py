import re
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, field_validator

from common import auth as common_auth
from common import session
from common.app import create_app
from common.config import get_settings
from common.errors import ApiError

from . import accounts, pantry, preferences

router = APIRouter()
# 4장 인증·사용자 (+ 냉장고: /users/me/* 는 auth가 맡는다 — 안)
router.tags = ["인증·사용자"]

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _email(value: str) -> str:
    value = value.strip().lower()
    if not EMAIL.match(value) or len(value) > 50:
        raise ValueError("이메일 형식이 아니거나 50자를 넘습니다")
    return value


class SignupRequest(BaseModel):
    email: str
    password: str = Field(min_length=8)
    nickname: str = Field(min_length=2, max_length=20)

    _check_email = field_validator("email")(_email)

    @field_validator("password")
    @classmethod
    def _password(cls, v: str) -> str:
        if len(v.encode("utf-8")) > 72:  # bcrypt는 72바이트까지만 본다
            raise ValueError("비밀번호는 72바이트(영문 기준 72자) 이하여야 합니다")
        return v

    @field_validator("nickname")
    @classmethod
    def _nickname(cls, v: str) -> str:
        v = v.strip()
        if not 2 <= len(v) <= 20:
            raise ValueError("닉네임은 공백을 뺀 2~20자여야 합니다")
        return v


class LoginRequest(BaseModel):
    email: str
    password: str = Field(min_length=1, max_length=200)


@router.post("/auth/signup", status_code=201, summary="회원가입")
def signup(body: SignupRequest):
    return {"data": accounts.signup(body.email, body.password, body.nickname)}


@router.post("/auth/login", summary="로그인, 세션 쿠키(sid) 발급")
def login(body: LoginRequest, response: Response):
    user = accounts.authenticate(body.email.strip().lower(), body.password)
    settings = get_settings()
    sid = session.create(user["user_id"])
    response.set_cookie(common_auth.COOKIE, sid, max_age=settings.session_ttl_sec, httponly=True,
                        secure=settings.cookie_secure, samesite=settings.cookie_samesite, path="/")
    return {"data": user}


@router.post("/auth/logout", status_code=204, summary="로그아웃 (세션 삭제)")
def logout(request: Request, response: Response, _member: dict = Depends(common_auth.current_member)):
    session.delete(request.cookies[common_auth.COOKIE])
    response.delete_cookie(common_auth.COOKIE, path="/")


@router.get("/users/me", summary="내 정보")
def me(member: dict = Depends(common_auth.current_member)):
    return {"data": {"user_id": member["member_id"], "email": member["login_id"], "nickname": member["nickname"],
                     "preferences": preferences.get(member["member_id"])}}


class TasteRequest(BaseModel):
    spicy: int | None = Field(default=None, ge=0, le=3)
    soup_vs_dry: Literal["soup", "dry", "both"] | None = None


class PreferencesRequest(BaseModel):
    taste: TasteRequest | None = None
    excluded_ingredient_ids: list[int] | None = Field(default=None, description="안 먹는 재료. 보내면 통째로 바뀐다")
    household_size: int | None = Field(default=None, ge=1, le=10)
    burners: int | None = Field(default=None, ge=1, le=4)


@router.put("/users/me/preferences", summary="취향 저장 (보낸 필드만 갱신, 나머지는 유지)")
def put_preferences(body: PreferencesRequest, member: dict = Depends(common_auth.current_member)):
    return {"data": preferences.update(member["member_id"], body)}


class PantryRequest(BaseModel):
    ingredient_ids: list[int] = Field(max_length=pantry.MAX_ITEMS, description="가진 재료 전체. 빈 배열이면 냉장고를 비운다")


@router.get("/users/me/pantry", summary="내 냉장고 조회")
def get_pantry(member: dict = Depends(common_auth.current_member)):
    return {"data": {"items": pantry.get_items(member["member_id"])}}


@router.put("/users/me/pantry", summary="내 냉장고 저장 (보낸 목록으로 통째로 바꿈)")
def put_pantry(body: PantryRequest, member: dict = Depends(common_auth.current_member)):
    return {"data": {"items": pantry.replace_items(member["member_id"], body.ingredient_ids)}}

app = create_app("auth", deps=["mariadb", "redis"], routers=[router])
