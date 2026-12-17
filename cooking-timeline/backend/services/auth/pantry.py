"""내 냉장고(member_ingredient). 저장은 '통째로 바꾸기': 같은 트랜잭션에서 지우고 다시 넣는다."""
from common import db
from common.errors import ApiError

MAX_ITEMS = 500


def get_items(member_id: int) -> list[dict]:
    return db.query("SELECT i.ingredient_id, i.name FROM member_ingredient m JOIN ingredient i ON i.ingredient_id = m.ingredient_id "
                    "WHERE m.member_id = %s ORDER BY i.name, i.ingredient_id", (member_id,))


def replace_items(member_id: int, ingredient_ids: list[int]) -> list[dict]:
    ids = list(dict.fromkeys(ingredient_ids))
    if ids:
        marks = ",".join(["%s"] * len(ids))
        known = {r["ingredient_id"] for r in db.query(f"SELECT ingredient_id FROM ingredient WHERE ingredient_id IN ({marks})", tuple(ids))}
        unknown = [i for i in ids if i not in known]
        if unknown:
            raise ApiError(422, "INGREDIENT_NOT_FOUND", "재료 사전에 없는 번호가 있습니다", {"ingredient_ids": unknown})
    statements = [("DELETE FROM member_ingredient WHERE member_id = %s", (member_id,))]
    if ids:
        values = ",".join(["(%s, %s)"] * len(ids))
        statements.append((f"INSERT INTO member_ingredient (member_id, ingredient_id) VALUES {values}",
                           tuple(x for i in ids for x in (member_id, i))))
    db.run(statements)
    return get_items(member_id)
