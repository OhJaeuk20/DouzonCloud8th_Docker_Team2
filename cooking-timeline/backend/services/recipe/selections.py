"""검색 결과에서 고른 레시피 기록(search_selection, 명세 11장). 로그인은 선택: 로그인했으면 member_id를 같이 남긴다."""
from common import db
from common.errors import ApiError


def record(search_id: str, recipe_id: int, member_id: int | None) -> None:
    if not db.query("SELECT recipe_id FROM recipe WHERE recipe_id = %s", (recipe_id,)):
        raise ApiError(404, "RECIPE_NOT_FOUND", "레시피를 찾을 수 없습니다", {"recipe_id": recipe_id})
    db.run([("INSERT INTO search_selection (search_id, recipe_id, member_id) VALUES (%s, %s, %s)",
             (search_id, recipe_id, member_id))])
