"""MariaDB 읽기 조회 (pymysql, 요청마다 연결). 연결 실패는 503 DB_UNAVAILABLE."""
from common.config import get_settings
from common.errors import ApiError


def enabled() -> bool:
    return bool(get_settings().mariadb_host)


def query(sql: str, args: tuple = ()) -> list[dict]:
    import pymysql  # aiomysql 의존성으로 함께 설치됨. DB를 쓸 때만 import

    s = get_settings()
    try:
        conn = pymysql.connect(host=s.mariadb_host, port=s.mariadb_port, user=s.mariadb_user,
                               password=s.mariadb_password or "", database=s.mariadb_database, charset="utf8mb4",
                               connect_timeout=3, read_timeout=5, cursorclass=pymysql.cursors.DictCursor)
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                return list(cur.fetchall())
        finally:
            conn.close()
    except pymysql.MySQLError:
        raise ApiError(503, "DB_UNAVAILABLE", "레시피 DB에 연결할 수 없습니다") from None


LAST_ID = object()  # run()의 문장 인자로 쓰면 앞 문장이 만든 AUTO_INCREMENT 값으로 바뀐다


class DuplicateKey(Exception):
    """UNIQUE 키 중복(1062). key는 위반한 인덱스 이름."""

    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


def run(statements: list[tuple[str, tuple]]) -> list[tuple[int, int]]:
    """쓰기 문장들을 한 트랜잭션으로 실행한다. 반환은 문장별 (lastrowid, 영향 행 수). 중간에 실패하면 전부 되돌린다."""
    import pymysql

    s = get_settings()
    try:
        conn = pymysql.connect(host=s.mariadb_host, port=s.mariadb_port, user=s.mariadb_user,
                               password=s.mariadb_password or "", database=s.mariadb_database, charset="utf8mb4",
                               connect_timeout=3, read_timeout=5, autocommit=False)
        try:
            results = []
            with conn.cursor() as cur:
                last_id = 0
                for sql, args in statements:
                    cur.execute(sql, tuple(last_id if a is LAST_ID else a for a in args))
                    last_id = cur.lastrowid or last_id
                    results.append((cur.lastrowid, cur.rowcount))
            conn.commit()
            return results
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    except pymysql.err.IntegrityError as e:
        if e.args and e.args[0] == 1062:
            key = str(e.args[1]).rsplit("for key ", 1)[-1].strip("'` ")
            raise DuplicateKey(key.split(".")[-1]) from None
        raise ApiError(409, "CONFLICT", "데이터 제약에 맞지 않습니다") from None
    except pymysql.MySQLError:
        raise ApiError(503, "DB_UNAVAILABLE", "DB에 연결할 수 없습니다") from None
