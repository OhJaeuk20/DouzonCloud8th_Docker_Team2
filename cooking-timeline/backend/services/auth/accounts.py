"""회원 가입·로그인. 비밀번호는 bcrypt 해시로만 저장하고 응답·로그에 절대 싣지 않는다.
DB의 member 테이블에는 email 열이 없어 login_id에 (소문자로 바꾼) 이메일을 넣는다."""
import bcrypt

from common import db
from common.errors import ApiError

# 없는 아이디로 로그인할 때도 해시 비교 시간을 똑같이 써서 '가입된 이메일인지'가 응답 시간으로 드러나지 않게 한다
_DUMMY_HASH = bcrypt.hashpw(b"dummy-password", bcrypt.gensalt())


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, hashed: str | None) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("ascii") if hashed else _DUMMY_HASH) and hashed is not None


def signup(email: str, password: str, nickname: str) -> dict:
    try:
        (member_id, _), = db.run([("INSERT INTO member (login_id, password_hash, nickname) VALUES (%s, %s, %s)",
                                   (email, hash_password(password), nickname))])
    except db.DuplicateKey as e:
        if "nickname" in e.key:
            raise ApiError(409, "NICKNAME_EXISTS", "이미 사용 중인 닉네임입니다") from None
        raise ApiError(409, "EMAIL_EXISTS", "이미 가입한 이메일입니다") from None
    return {"user_id": member_id, "nickname": nickname}


def authenticate(email: str, password: str) -> dict:
    rows = db.query("SELECT member_id, password_hash, nickname FROM member WHERE login_id = %s AND status = 'ACTIVE'", (email,))
    row = rows[0] if rows else None
    if not verify_password(password, row["password_hash"] if row else None):
        raise ApiError(401, "INVALID_CREDENTIALS", "이메일 또는 비밀번호가 올바르지 않습니다")
    db.run([("UPDATE member SET last_login_at = UTC_TIMESTAMP() WHERE member_id = %s", (row["member_id"],))])
    return {"user_id": row["member_id"], "nickname": row["nickname"]}
