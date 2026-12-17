"""수집한 레시피(JSONL)에 분류(종류별)를 붙여 새 파일로 저장한다. 원본 파일은 건드리지 않는다.

사용:
    python3 tools/merge_category.py [--data-dir data] [--out data/merged/recipes-with-category.jsonl] [--group 종류별]
    python3 tools/merge_category.py --in-place     # data/out/*.jsonl 의 각 줄에 category 를 직접 추가 (수집기를 멈춘 상태에서)

- 입력: data/out/*.jsonl, data/categories/recipe_categories.csv (python -m recipe_crawler categories 의 결과)
- 같은 recipe_id가 여러 줄이면 parser_version이 큰 것, 같으면 crawled_at이 늦은 것 하나만 남긴다.
- 각 레시피에 category(이름), category_code(코드) 칸을 더한다. 분류가 없으면 둘 다 null.
- 파일 두 번 읽기(고를 줄 정하기 → 쓰기)라서 메모리를 거의 쓰지 않는다. 다시 실행하면 새 글까지 반영된 파일로 바뀐다.
"""
import argparse
import csv
import glob
import json
import os
import sys
from collections import Counter


def load_categories(path: str, group: str) -> tuple[dict[int, tuple[str, str]], int]:
    """recipe_id → (코드, 이름). 한 레시피가 둘 이상의 분류로 나오면 처음 것을 쓰고 개수를 센다."""
    cats: dict[int, tuple[str, str]] = {}
    conflicts = 0
    with open(path, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["group"] != group:
                continue
            rid, val = int(r["recipe_id"]), (r["code"], r["name"])
            if rid in cats and cats[rid] != val:
                conflicts += 1
            else:
                cats.setdefault(rid, val)
    return cats, conflicts


def pick_lines(files: list[str]) -> dict[int, tuple]:
    """recipe_id → (우선순위, 파일 번호, 줄 번호) 가장 좋은 줄."""
    best: dict[int, tuple] = {}
    for fi, f in enumerate(files):
        with open(f, encoding="utf-8") as fh:
            for ln, line in enumerate(fh):
                r = json.loads(line)
                key = (r.get("parser_version") or 0, r.get("crawled_at") or "")
                cur = best.get(r["recipe_id"])
                if cur is None or key >= cur[0]:
                    best[r["recipe_id"]] = (key, fi, ln)
    return best


def merge(data_dir: str, out: str, group: str) -> dict:
    cats, conflicts = load_categories(os.path.join(data_dir, "categories", "recipe_categories.csv"), group)
    files = sorted(glob.glob(os.path.join(data_dir, "out", "*.jsonl")))
    best = pick_lines(files)
    want = {(fi, ln) for _, fi, ln in best.values()}
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    tmp = out + ".tmp"
    per = Counter()
    n = 0
    with open(tmp, "w", encoding="utf-8") as fo:
        for fi, f in enumerate(files):
            with open(f, encoding="utf-8") as fh:
                for ln, line in enumerate(fh):
                    if (fi, ln) not in want:
                        continue
                    r = json.loads(line)
                    code, name = cats.get(r["recipe_id"]) or (r.get("category_code"), r.get("category"))
                    r["category"], r["category_code"] = name, code
                    per[name] += 1
                    n += 1
                    fo.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, out)
    return {"records": n, "with_category": n - per[None], "without": per[None], "per": per,
            "unused_category_rows": len(set(cats) - set(best)), "conflicts": conflicts,
            "input_lines": sum(1 for f in files for _ in open(f, encoding="utf-8"))}


def annotate_in_place(data_dir: str, group: str) -> dict:
    """data/out/*.jsonl 의 모든 줄에 category·category_code 를 직접 넣는다. 줄 순서·중복은 그대로 둔다.
    파일마다 임시 파일에 쓴 뒤 바꿔치기한다. 수집기가 같은 파일에 쓰고 있으면 안 되므로 멈춘 상태에서 실행."""
    cats, conflicts = load_categories(os.path.join(data_dir, "categories", "recipe_categories.csv"), group)
    files = sorted(glob.glob(os.path.join(data_dir, "out", "*.jsonl")))
    per, n = Counter(), 0
    for f in files:
        tmp = f + ".tmp"
        with open(f, encoding="utf-8") as fi, open(tmp, "w", encoding="utf-8") as fo:
            for line in fi:
                r = json.loads(line)
                code, name = cats.get(r["recipe_id"]) or (r.get("category_code"), r.get("category"))
                r["category"], r["category_code"] = name, code
                per[name] += 1
                n += 1
                fo.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, f)
    return {"lines": n, "with_category": n - per[None], "without": per[None], "per": per, "conflicts": conflicts, "files": len(files)}


def collection_status(data_dir: str, group: str) -> str:
    p = os.path.join(data_dir, "categories", "progress.json")
    if not os.path.exists(p):
        return "분류 수집 진행 기록이 없음"
    st = {k: v for k, v in json.load(open(p, encoding="utf-8")).items() if k.startswith(group + ":")}
    done = sum(1 for v in st.values() if v.get("done"))
    return f"분류 수집 {done}/{len(st)}개 분류 완료" + ("" if done == len(st) and len(st) >= 17 else " ← 아직 끝나지 않았다면 결과가 일부 비어 있음")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--out", default=None)
    ap.add_argument("--group", default="종류별")
    ap.add_argument("--in-place", action="store_true", help="data/out/*.jsonl 에 직접 추가 (수집기를 멈춘 상태에서)")
    a = ap.parse_args()
    if not os.path.exists(os.path.join(a.data_dir, "categories", "recipe_categories.csv")):
        print("분류 CSV가 없습니다. 먼저 python -m recipe_crawler categories 를 실행하세요.", file=sys.stderr)
        return 2
    if a.in_place:
        s = annotate_in_place(a.data_dir, a.group)
        print(collection_status(a.data_dir, a.group))
        open(os.path.join(a.data_dir, "categories", "annotated"), "w").write("data/out 에 분류 추가 완료\n")  # 수집기가 새 글에 분류를 붙이기 시작하는 신호
        print(f"파일 {s['files']}개, {s['lines']:,}줄 중 분류 있음 {s['with_category']:,} / 없음 {s['without']:,} | 분류 충돌 {s['conflicts']}")
        return 0
    out = a.out or os.path.join(a.data_dir, "merged", "recipes-with-category.jsonl")
    s = merge(a.data_dir, out, a.group)
    print(collection_status(a.data_dir, a.group))
    print(f"입력 {s['input_lines']:,}줄 → 레시피 {s['records']:,}건 (중복 {s['input_lines'] - s['records']:,}줄 제거)")
    print(f"분류 있음 {s['with_category']:,} / 없음 {s['without']:,} | 우리 데이터에 없는 번호 {s['unused_category_rows']:,} | 분류 충돌 {s['conflicts']}")
    for name, c in s["per"].most_common():
        print(f"  {name or '(분류 없음)':<14}{c:>8,}")
    print(f"저장: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
