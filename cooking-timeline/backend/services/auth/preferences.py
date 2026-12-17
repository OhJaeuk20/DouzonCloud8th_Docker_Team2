"""취향 온보딩(PUT /users/me/preferences, 명세 4장). 보낸 필드만 갱신하고 나머지는 그대로 둔다.
burners는 기존 member.burner_count 그대로 쓴다(별도 열 없이)."""
from common import db
from common.errors import ApiError

from .pantry import MAX_ITEMS


def get(member_id: int) -> dict:
    row = db.query("SELECT taste_spicy, taste_soup_vs_dry, household_size, burner_count FROM member "
                   "WHERE member_id = %s", (member_id,))[0]
    excluded = db.query(
        "SELECT i.ingredient_id, i.name FROM member_excluded_ingredient m JOIN ingredient i ON i.ingredient_id = m.ingredient_id "
        "WHERE m.member_id = %s ORDER BY i.name, i.ingredient_id", (member_id,))
    return {
        "taste": {"spicy": row["taste_spicy"], "soup_vs_dry": row["taste_soup_vs_dry"]},
        "excluded_ingredients": excluded,  # 12-15: 번호만 오던 것을 냉장고(pantry) 응답과 같은 모양({ingredient_id,name})으로
        "household_size": row["household_size"],
        "burners": row["burner_count"],
    }


def update(member_id: int, body) -> dict:
    sets, args = [], []
    if body.taste is not None:
        if body.taste.spicy is not None:
            sets.append("taste_spicy = %s")
            args.append(body.taste.spicy)
        if body.taste.soup_vs_dry is not None:
            sets.append("taste_soup_vs_dry = %s")
            args.append(body.taste.soup_vs_dry)
    if body.household_size is not None:
        sets.append("household_size = %s")
        args.append(body.household_size)
    if body.burners is not None:
        sets.append("burner_count = %s")
        args.append(body.burners)

    statements = []
    if sets:
        statements.append((f"UPDATE member SET {', '.join(sets)} WHERE member_id = %s", (*args, member_id)))
    if body.excluded_ingredient_ids is not None:
        ids = list(dict.fromkeys(body.excluded_ingredient_ids))
        if len(ids) > MAX_ITEMS:
            raise ApiError(422, "VALIDATION_FAILED", f"excluded_ingredient_ids는 {MAX_ITEMS}개 이하여야 합니다")
        if ids:
            marks = ",".join(["%s"] * len(ids))
            known = {r["ingredient_id"] for r in db.query(f"SELECT ingredient_id FROM ingredient WHERE ingredient_id IN ({marks})", tuple(ids))}
            unknown = [i for i in ids if i not in known]
            if unknown:
                raise ApiError(422, "INGREDIENT_NOT_FOUND", "재료 사전에 없는 번호가 있습니다", {"ingredient_ids": unknown})
        statements.append(("DELETE FROM member_excluded_ingredient WHERE member_id = %s", (member_id,)))
        if ids:
            values = ",".join(["(%s, %s)"] * len(ids))
            statements.append((f"INSERT INTO member_excluded_ingredient (member_id, ingredient_id) VALUES {values}",
                               tuple(x for i in ids for x in (member_id, i))))
    if statements:
        db.run(statements)
    return get(member_id)
