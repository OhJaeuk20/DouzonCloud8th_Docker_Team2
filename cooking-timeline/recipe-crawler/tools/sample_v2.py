"""파서 v2 수집 결과에서 팀원 전달용 샘플을 뽑는다.

사용 (worker2, recipe-crawler 폴더에서):
    python3 tools/sample_v2.py                      # data/out/*.jsonl → data/sample/sample-v2.jsonl
    python3 tools/sample_v2.py --out /tmp/s.jsonl --seed 7

- parser_version == 2 인 줄만 본다. 같은 recipe_id가 여러 파일에 있으면 나중 파일(수정 시각 기준) 것을 쓴다.
- 경우별로 골고루 뽑는다: 정상, 단계 시간 숫자 여러 개, "2시간 이상", 단계 없음, 재료 없음, 조리 시간 없음.
- 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random

# (이름, 뽑을 개수, 조건)
CASES = [
    ("정상", 5, lambda r: r["ingredients"] and r["steps"] and r.get("cook_time_min") is not None),
    ("단계 시간 여러 개", 2, lambda r: any(len(s.get("minutes") or []) > 1 for s in r["steps"])),
    ("2시간 이상", 1, lambda r: "2시간 이상" in (r.get("cook_time_text") or "")),
    ("단계 없음", 1, lambda r: not r["steps"]),
    ("재료 없음", 1, lambda r: not r["ingredients"]),
    ("조리 시간 없음", 1, lambda r: r.get("cook_time_min") is None),
]
POOL = 500  # 경우마다 후보를 이만큼만 모아 두고 그중에서 무작위로 고른다


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--out", default=None)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()

    files = sorted(glob.glob(os.path.join(a.data_dir, "out", "*.jsonl")), key=os.path.getmtime)
    latest: dict[int, dict] = {}
    total = bad = old = 0
    for f in files:
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                total += 1
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    bad += 1
                    continue
                if r.get("parser_version") != 2:
                    old += 1
                    continue
                latest[r["recipe_id"]] = r

    pools: dict[str, list] = {name: [] for name, _, _ in CASES}
    for r in latest.values():
        for name, _, cond in CASES:
            if len(pools[name]) < POOL and cond(r):
                pools[name].append(r)

    rng = random.Random(a.seed)
    picked: dict[int, tuple[str, dict]] = {}
    for name, n, _ in CASES:
        cand = [r for r in pools[name] if r["recipe_id"] not in picked]
        for r in rng.sample(cand, min(n, len(cand))):
            picked[r["recipe_id"]] = (name, r)

    out = a.out or os.path.join(a.data_dir, "sample", "sample-v2.jsonl")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        for _, r in picked.values():
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"읽은 파일 {len(files)}개, 줄 {total:,} (v2 아님 {old:,}, 깨진 줄 {bad:,})")
    print(f"v2 레시피(중복 제거) {len(latest):,}건")
    for name, n, _ in CASES:
        got = [rid for rid, (k, _) in picked.items() if k == name]
        print(f"  {name:<12} {len(got)}/{n}  {got}")
    print(f"저장: {out} ({len(picked)}건)")


if __name__ == "__main__":
    main()
