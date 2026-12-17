# -*- coding: utf-8 -*-
"""팀장 크롤러 v2 형식(parser_version 2) 원문 -> MariaDB 확정본(v7)용 정형 CSV

  python normalize_v2.py                                   # ../data/raw/sample-v2.jsonl -> ../data/normalized_v2/
  python normalize_v2.py <입력.jsonl> <출력 폴더>

기존 normalize.py(v5, 우리 크롤러 형식)는 그대로 두고, 그 안의 규칙(요리 이름 찾기, 동작 추정)을 가져다 쓴다.
v5 와 달라진 점
 - 칸 이름: views, registered_at, difficulty_text. 인분·조리 시간은 숫자(servings, cook_time_min)를 그대로 쓴다.
 - material_id, is_seasoning 은 원문 값을 recipe_ingredient 에 그대로 넣는다.
 - 재료 사전(ingredient)은 material_id 가 같은 줄을 같은 재료로 묶는다. 번호가 없는 재료만 이름으로 묶는다.
 - 단계 시간은 원문 minutes 를 쓴다. 숫자가 여러 개면 가장 큰 값 하나만 쓴다.  [추정 규칙]
 - 원문에 없는 author, image, tip 은 만들지 않는다. 분류(categories)는 원문에 오면 recipe_category.csv 로 낸다.
 - 후기는 쓰지 않는다(12/9 팀 결정). 원문의 reviews, rating, review_count 는 읽지 않고 review.csv 도 만들지 않는다.
 - 재료나 단계 수집이 빠진 레시피(parse_flags 가 missing)는 is_active=0 으로 표시한다.
"""
import json, os, re, sys
from collections import Counter, OrderedDict

import normalize as base
from normalize import (RULES, BENTO_RE, estimate_step, guess_dish, merge_dish,
                       norm_name, parse_amount, dt, cell)

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "data", "raw", "sample-v2.jsonl")
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "..", "data", "normalized_v2")
DIFFS = ("아무나", "초급", "중급", "고급", "신의경지")


def write(name, header, rows):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name + ".csv"), "w", encoding="utf-8", newline="") as f:
        f.write(",".join(header) + "\n")
        for r in rows:
            f.write(",".join(cell(v) for v in r) + "\n")
    print(f"  {name}.csv  {len(rows):>8}행")


def step_time(text, minutes):
    """-> (action_id, active_sec, passive_sec, time_source)
    동작은 v5 와 같은 문장 규칙으로 추정한다. 시간은 원문 minutes 가 있으면 그중 가장 큰 값을 쓴다.
    (예: [30,30,30] -> 30분, "8분~10분" [8,10] -> 10분). minutes 가 비어 있으면 v5 방식 그대로."""
    aid, act, pas, src = estimate_step(text)
    act = min(act, base.MAX_ACTIVE)      # "3시간 이상 불려둔 녹두"처럼 지난 일을 말한 시간이 손작업으로 들어가는 것을 막는다
    mins = [m for m in (minutes or []) if isinstance(m, (int, float)) and 0 < m <= 720]
    if not mins:
        return aid, act, pas, src
    total = int(max(mins) * 60)
    _, _, _, appliance, is_passive, d_act, _ = base.ACTION[aid]
    hits = [i for i, pat in base.COMPILED if pat.search(base.DONE_RE.sub(" ", text or ""))] or [17]
    active = min(sum(base.ACTION[i][5] for i in hits if not base.ACTION[i][4]) + (d_act if is_passive else 0), base.MAX_ACTIVE)
    if is_passive:
        return aid, active, total, "TEXT"
    if appliance != "NONE" and total >= 180:
        return aid, max(60, active - d_act), total, "TEXT"
    return aid, min(max(total, active - d_act + total) if len(hits) > 1 else total, base.MAX_ACTIVE), 0, "TEXT"


def main():
    alias, seasoning = {}, set()
    if os.path.exists(base.DICT):
        for d in json.load(open(base.DICT, encoding="utf-8")):
            std = norm_name(d["std_name"])
            alias[std] = std
            for a in d.get("aliases", []):
                alias.setdefault(norm_name(a), std)
            if d.get("is_seasoning"):
                seasoning.add(std)
    dish_keys = {}
    if os.path.exists(base.DISH_DICT):
        for d in json.load(open(base.DISH_DICT, encoding="utf-8")):
            for a in [d["menu"]] + d.get("aliases", []):
                k = re.sub(r"\s+", "", a)
                if len(k) >= 2:
                    dish_keys.setdefault(k, d["menu"])
    dish_sorted = sorted(dish_keys, key=len, reverse=True)

    recipes = OrderedDict()
    with open(RAW, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                recipes[r["recipe_id"]] = r

    # ---- 재료 사전: 사이트 재료 번호(material_id)가 같은 줄은 같은 재료로 본다 ----
    # 번호별 대표 이름 = 그 번호로 가장 자주 적힌 이름(예전 OMM 재료 사전의 표준 이름 우선, 같으면 짧은 이름).
    # [추정] 사이트의 공식 재료명은 원문에 없어서 이렇게 고른다. 대표 이름이 같은 번호끼리는 재료 하나로 합친다.
    mid_names = {}
    for r in recipes.values():
        for g in r.get("ingredients", []):
            n = norm_name(g.get("name"))
            if n and g.get("material_id") is not None:
                mid_names.setdefault(g["material_id"], Counter())[alias.get(n, n)] += 1
    mid_pick = {m: sorted(c.items(), key=lambda x: (-x[1], x[0] not in alias, len(x[0]), x[0]))[0][0][:100]
                for m, c in mid_names.items()}
    ings = OrderedDict()      # 재료 이름 -> ingredient_id

    dishes = OrderedDict()
    t_recipe, t_ri, t_step, t_rc = [], [], [], []
    line_seas, seen_names = {}, OrderedDict()

    for rid, r in recipes.items():
        flags = r.get("parse_flags") or {}
        diff = r.get("difficulty_text") if r.get("difficulty_text") in DIFFS else None
        tnorm = re.sub(r"\s+", "", r["title"])
        dname = merge_dish(next((dish_keys[k] for k in dish_sorted if k in tnorm), None) or guess_dish(r["title"]))
        step_list = [s for s in r.get("steps", []) if s.get("text")]
        ing_list = r.get("ingredients", [])
        # 서비스 제외: 재료나 단계가 수집되지 않은 글, 도시락 글(v2 에는 분류가 없어 제목만 보고 판단)
        active = 0 if (not step_list or not ing_list or flags.get("steps") == "missing"
                       or flags.get("ingredients") == "missing" or BENTO_RE.search(r["title"])) else 1
        if not active:
            dname = None
        if dname and dname not in dishes:
            dishes[dname] = len(dishes) + 1
        t_recipe.append((rid, dishes.get(dname), r["title"][:300], r.get("intro"), r.get("servings"), r.get("cook_time_min"), diff,
                         r.get("views"),
                         dt(r.get("registered_at")), dt(r.get("crawled_at")), r.get("parser_version"), active))
        # 분류: v2 원문에는 categories 가 없다. 크롤러가 나중에 주면 이름을 그대로 넣는다(v7 의 recipe_category 표).
        for c in r.get("categories") or []:
            nm = (c.get("name") if isinstance(c, dict) else str(c) or "").strip()[:50]
            if nm:
                t_rc.append((rid, nm))
        steps = []
        for i, s in enumerate(step_list, 1):
            aid, act, pas, src = step_time(s["text"], s.get("minutes"))
            steps.append([rid, i, s["text"], (s.get("image") or "")[:500] or None, aid, act, pas, src])   # 번호는 1부터 다시 매긴다(원문 no 가 비거나 겹쳐도 안전)
        cm = r.get("cook_time_min")
        more = "이상" in (r.get("cook_time_text") or "")      # "2시간 이상" = 120분보다 길 수 있음
        rule_total = sum(x[5] + x[6] for x in steps if x[7] == "RULE")
        if cm and rule_total:
            target = cm * 60 * (1.5 if more else 0.85)          # v5 와 같은 목표: 2시간 이상 -> 180분, 그 외 상한의 85%
            text_total = sum(x[5] + x[6] for x in steps if x[7] == "TEXT")
            f = min(2.0, max(0.2, (target - text_total) / rule_total))
            for x in steps:
                if x[7] == "RULE":
                    x[5] = max(10, int(round(x[5] * f / 10.0)) * 10)
                    x[6] = int(round(x[6] * f / 10.0)) * 10
        t_step += [tuple(x) for x in steps]
        seq = 0
        for g in ing_list:
            n = norm_name(g.get("name"))
            if not n:
                continue
            mid = g.get("material_id")
            key = mid_pick[mid] if mid is not None else alias.get(n, n)[:100]
            if key not in ings:
                ings[key] = len(ings) + 1
            seen_names.setdefault(n[:100], key)        # 원문에 적힌 이름 -> 묶인 재료 (별칭 표에 쓴다)
            seq += 1
            val, unit = parse_amount(g.get("amount"))
            seas = 1 if g.get("is_seasoning") else 0
            line_seas.setdefault(key, []).append(seas)
            t_ri.append((rid, seq, ings[key], mid, (g.get("group") or "")[:100] or None, g["name"][:200],
                         (g.get("amount") or "")[:100] or None, val, unit, (g.get("note") or "")[:200] or None, seas))

    # 별칭 = (1) 원문에서 같은 material_id 로 묶인 다른 이름(고추가루 -> 고춧가루, 알마늘 -> 마늘)
    #        (2) 예전 OMM 재료 사전의 별칭. 재료 이름과 같은 말은 별칭으로 넣지 않는다.
    al = OrderedDict((n, ings[k]) for n, k in seen_names.items() if n not in ings)
    for a, std in alias.items():
        if a and a != std and std in ings and a not in ings:
            al.setdefault(a, ings[std])
    t_alias = sorted(al.items())
    # 사전의 양념 여부: 예전 OMM 재료 사전에 양념으로 올라 있거나, 원문에서 절반 넘게 양념으로 표시된 재료
    ing_rows = [(i, n, int(n in seasoning or sum(line_seas[n]) * 2 > len(line_seas[n]))) for n, i in ings.items()]

    print(f"레시피 {len(recipes)}개 정형화 ->", os.path.abspath(OUT))
    step_cnt, text_cnt = Counter(s[0] for s in t_step), Counter(s[0] for s in t_step if s[7] == "TEXT")
    ing_cnt, amt_cnt = Counter(x[0] for x in t_ri), Counter(x[0] for x in t_ri if x[6])
    by_dish = {}
    for row in t_recipe:
        if row[1]:
            by_dish.setdefault(row[1], []).append(row)
    rep = {}
    for did, rows in by_dish.items():
        ok = [x for x in rows if step_cnt[x[0]] >= 3 and ing_cnt[x[0]] and amt_cnt[x[0]] * 2 >= ing_cnt[x[0]]]
        # 대표 레시피: 단계 3개 이상이고 재료 절반 이상에 분량이 있는 것 중, 시간이 적힌 단계가 많은 순 -> 조회수 순 -> 최근 등록 순
        best = max(ok or rows, key=lambda x: (text_cnt[x[0]], x[7] or 0, x[8] or ""))
        rep[did] = best[0]
    write("dish", ["dish_id", "name", "rep_recipe_id"], [(i, n, rep.get(i)) for n, i in dishes.items()])
    write("recipe", ["recipe_id", "dish_id", "title", "intro", "servings", "cook_time_min", "difficulty", "views",
                     "registered_at", "crawled_at", "parser_version", "is_active"], t_recipe)
    write("recipe_category", ["recipe_id", "category_name"], sorted(set(t_rc)))
    write("ingredient", ["ingredient_id", "name", "is_seasoning"], ing_rows)
    write("ingredient_alias", ["alias", "ingredient_id"], t_alias)
    write("recipe_ingredient", ["recipe_id", "seq", "ingredient_id", "material_id", "group_name", "raw_name", "amount_text", "amount_value",
                                "unit", "note", "is_seasoning"], t_ri)
    write("cook_action", ["action_id", "name", "appliance", "is_passive", "default_active_sec", "default_passive_sec"],
          [(r[0], r[1], r[3], r[4], r[5], r[6]) for r in RULES])
    write("recipe_step", ["recipe_id", "step_no", "description", "image_url", "action_id", "active_sec", "passive_sec",
                          "time_source"], t_step)
    print("서비스 제외 레시피:", [x[0] for x in t_recipe if not x[-1]])
    print("요리 없는 레시피:", [x[0] for x in t_recipe if x[-1] and not x[1]])
    src = Counter(s[7] for s in t_step)
    print(f"단계 시간 출처: 문장·minutes {src['TEXT']} / 규칙 기본값 {src['RULE']}")


if __name__ == "__main__":
    main()
