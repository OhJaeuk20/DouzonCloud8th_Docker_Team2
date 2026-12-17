"""병렬 배치 (명세 7장). 제약: 손작업은 한 번에 하나, 화구 단계는 화구 수 이내(오븐 등 다른 기구는 각 1개), 요리 안의 순서 유지.

단계를 하나씩 '가능한 가장 이른 시각'에 넣되, 넣는 순서를 여러 가지로 시도해 총시간이 가장 짧은 것을 고른다.
최적해를 보장하지는 않는다. 난수 시드를 고정해 같은 입력에는 같은 결과가 나온다.

buffer_min: 손작업 단계(hands_min > 0) 뒤에만 더하는 고정 여유시간(분). 자원은 차지하지 않고
해당 레시피의 다음 단계 시작만 늦춘다(다른 레시피나 기구에는 영향 없음).
"""
import random

TRIES = 300


# 불·기구를 쓰는 단계가 차지하는 기구. 화구는 사용자가 정한 개수, 나머지는 각각 1개로 본다(정책: 12-10 제안, 합의 전)
SINGLE_APPLIANCES = ("OVEN", "MICROWAVE", "RICE_COOKER")


def _resource(step: dict) -> str | None:
    """단계가 차지하는 기구. DB 단계는 appliance, 규칙 기반(샘플) 단계는 heat 로 알려 준다."""
    return step.get("appliance") or ("BURNER" if step.get("heat") else None)


def _hands_min(step: dict) -> int:
    """손이 묶이는 시간(분). DB 단계는 '손작업 → 이어서 방치'라 앞부분만 손이 묶인다. 없으면 hands 단계는 전부, wait 단계는 0."""
    if "hands_min" in step:
        return step["hands_min"]
    return step["duration_min"] if step["kind"] == "hands" else 0


def _free(busy: list, t: int, length: int) -> bool:
    return all(t + length <= s or t >= e for s, e in busy)


def _place(ready: int, step: dict, hands: list, lanes: dict) -> tuple[int, int | None]:
    dur, hm, res = step["duration_min"], _hands_min(step), _resource(step)
    # 가능한 가장 이른 시작은 '앞 단계가 끝난 때' 아니면 '자원이 풀리는 때'뿐이다
    candidates = sorted({ready} | {e for busy in [hands, *lanes.get(res, [])] for _, e in busy if e > ready})
    for t in candidates:
        if hm and not _free(hands, t, hm):
            continue
        if res is None:
            return t, None
        for i, busy in enumerate(lanes[res]):
            if _free(busy, t, dur):  # 기구는 손작업과 방치 시간 내내 차지한다
                return t, i
    raise AssertionError("배치할 수 없음")  # 마지막 후보에서는 모든 자원이 비어 있다


def _build(recipes: list[dict], n_burners: int, choose, buffer_min: int = 0) -> list[dict]:
    hands: list = []
    lanes: dict = {"BURNER": [[] for _ in range(n_burners)], **{a: [[]] for a in SINGLE_APPLIANCES}}
    pos = [0] * len(recipes)
    ready = [0] * len(recipes)
    items = []
    while True:
        open_ = [i for i, r in enumerate(recipes) if pos[i] < len(r["steps"])]
        if not open_:
            return items
        i = choose(open_, pos)
        recipe, step = recipes[i], recipes[i]["steps"][pos[i]]
        start, lane = _place(ready[i], step, hands, lanes)
        end = start + step["duration_min"]
        hm, res = _hands_min(step), _resource(step)
        if hm:
            hands.append((start, start + hm))
        if lane is not None:
            lanes[res][lane].append((start, end))
        ready[i], pos[i] = end + (buffer_min if hm else 0), pos[i] + 1
        items.append({
            "key": f"{recipe['recipe_id']}-{step['no']}", "recipe_id": recipe["recipe_id"], "step_no": step["no"],
            "text": step["text"], "kind": "hands" if hm else "wait", "hands_min": hm,
            "burner": lane + 1 if res == "BURNER" and lane is not None else None, "appliance": res,
            "start_min": start, "end_min": end, "duration_source": step["duration_source"],
        })


def schedule(recipes: list[dict], n_burners: int, buffer_min: int = 0) -> dict:
    def longest_remaining(open_, pos):
        return max(open_, key=lambda i: sum(s["duration_min"] for s in recipes[i]["steps"][pos[i]:]))

    rng = random.Random(0)
    plans = [_build(recipes, n_burners, longest_remaining, buffer_min)]
    plans += [_build(recipes, n_burners, lambda open_, _: rng.choice(open_), buffer_min) for _ in range(TRIES)]
    best = min(plans, key=lambda p: max(x["end_min"] for x in p))
    total = max(x["end_min"] for x in best)
    sequential = sum(s["duration_min"] for r in recipes for s in r["steps"])
    return {
        "total_min": total, "sequential_min": sequential, "saved_min": sequential - total,
        "items": sorted(best, key=lambda x: (x["start_min"], x["recipe_id"], x["step_no"])),
    }


def replan(items: list[dict], now_min: float, n_burners: int, buffer_min: int = 0) -> list[dict]:
    """진행 중인 타임라인의 남은 항목만 now_min(분, 조리 시작 기준) 이후로 다시 배치한다. 끝난 항목(status == "done")은 바꾸지 않는다.

    이미 방치 단계에 들어가 있는 항목(앞 단계가 제때 끝났고 계획상 시작이 now 이전인 wait 항목)은 시작을 되돌릴 수 없으므로
    시간과 화구를 그대로 두고 자원만 차지하게 한다. 나머지 남은 항목은 now 이후 가장 이른 시각에 다시 넣는다.
    """
    by_recipe: dict[int, list[dict]] = {}
    for it in sorted(items, key=lambda x: (x["recipe_id"], x["step_no"])):
        by_recipe.setdefault(it["recipe_id"], []).append(it)

    hands: list = []
    lanes: dict = {"BURNER": [[] for _ in range(n_burners)], **{a: [[]] for a in SINGLE_APPLIANCES}}
    queues, ready, fixed_items = [], [], []
    for its in by_recipe.values():
        done = [x for x in its if x["status"] == "done"]
        pending = [x for x in its if x["status"] != "done"]
        if not pending:
            continue
        r = max([now_min] + [x["completed_min"] for x in done])
        last_done = max((x["completed_min"] for x in done), default=0)
        head = pending[0]
        if head["kind"] == "wait" and last_done <= head["start_min"] < now_min:
            fixed_items.append(head)  # 이미 방치 중
            lane = (head["burner"] - 1) if head["appliance"] == "BURNER" and head["burner"] else 0
            if head["appliance"]:
                lanes[head["appliance"]][min(lane, len(lanes[head["appliance"]]) - 1)].append((head["start_min"], head["end_min"]))
            if head["hands_min"] and head["start_min"] + head["hands_min"] > now_min:
                hands.append((head["start_min"], head["start_min"] + head["hands_min"]))
            r = max(r, head["end_min"])
            pending = pending[1:]
        queues.append([{**x, "duration_min": x["end_min"] - x["start_min"]} for x in pending])
        ready.append(r)

    def build(choose) -> list[dict]:
        h, ln = list(hands), {k: [list(b) for b in v] for k, v in lanes.items()}
        pos, rd, out = [0] * len(queues), list(ready), []
        while True:
            open_ = [i for i, q in enumerate(queues) if pos[i] < len(q)]
            if not open_:
                return out
            i = choose(open_, pos)
            step = queues[i][pos[i]]
            start, lane = _place(rd[i], step, h, ln)
            end = start + step["duration_min"]
            res, hm = _resource(step), _hands_min(step)
            if hm:
                h.append((start, start + hm))
            if lane is not None:
                ln[res][lane].append((start, end))
            rd[i], pos[i] = end + (buffer_min if hm else 0), pos[i] + 1
            out.append({**step, "start_min": start, "end_min": end,
                        "burner": lane + 1 if res == "BURNER" and lane is not None else None})

    def longest_remaining(open_, pos):
        return max(open_, key=lambda i: sum(s["duration_min"] for s in queues[i][pos[i]:]))

    rng = random.Random(0)
    plans = [build(longest_remaining)] + [build(lambda open_, _: rng.choice(open_)) for _ in range(TRIES)]
    best = min(plans, key=lambda p: max((x["end_min"] for x in p), default=0))
    moved = {x["key"]: x for x in best}
    result = []
    for it in items:
        m = moved.get(it["key"])
        if m:
            it = {**it, "start_min": m["start_min"], "end_min": m["end_min"], "burner": m["burner"]}
        result.append(it)
    return sorted(result, key=lambda x: (x["start_min"], x["recipe_id"], x["step_no"]))
