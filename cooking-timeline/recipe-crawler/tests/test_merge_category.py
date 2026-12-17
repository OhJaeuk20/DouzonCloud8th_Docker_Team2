import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
import merge_category as m  # noqa: E402


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def test_merge(tmp_path):
    d = tmp_path
    write(d / "out" / "recipes-1.jsonl", [
        {"recipe_id": 1, "title": "구버전", "crawled_at": "2026-12-07T00:00:00"},  # parser_version 없음
        {"recipe_id": 2, "title": "분류 없음", "parser_version": 2, "crawled_at": "2026-12-08T00:00:00"}])
    write(d / "out" / "reparsed.jsonl", [{"recipe_id": 1, "title": "재파싱", "parser_version": 2, "crawled_at": "2026-12-07T01:00:00"}])
    write(d / "out" / "recipes-2.jsonl", [{"recipe_id": 3, "title": "신규", "parser_version": 2, "crawled_at": "2026-12-09T00:00:00"}])
    (d / "categories").mkdir()
    with open(d / "categories" / "recipe_categories.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["recipe_id", "group", "code", "name"])
        w.writerows([[1, "종류별", "63", "밑반찬"], [1, "종류별", "63", "밑반찬"], [3, "종류별", "60", "디저트"],
                     [3, "상황별", "12", "일상"], [99, "종류별", "62", "기타"]])
    (d / "categories" / "progress.json").write_text(json.dumps({"종류별:63": {"done": True}}), encoding="utf-8")
    out = d / "merged" / "x.jsonl"
    s = m.merge(str(d), str(out), "종류별")
    rows = {r["recipe_id"]: r for r in map(json.loads, out.read_text(encoding="utf-8").splitlines())}
    assert s["records"] == 3 and s["with_category"] == 2 and s["without"] == 1 and s["unused_category_rows"] == 1
    assert rows[1]["title"] == "재파싱" and rows[1]["category"] == "밑반찬" and rows[1]["category_code"] == "63"
    assert rows[2]["category"] is None and rows[3]["category"] == "디저트"  # 상황별은 섞이지 않음
    assert "아직" in m.collection_status(str(d), "종류별")
    # 원본은 그대로
    assert "category" not in (d / "out" / "recipes-1.jsonl").read_text(encoding="utf-8")


def test_annotate_in_place_keeps_lines_and_adds_category(tmp_path):
    d = tmp_path
    f1, f2 = d / "out" / "a.jsonl", d / "out" / "b.jsonl"
    write(f1, [{"recipe_id": 1, "title": "구버전"}, {"recipe_id": 2, "title": "분류 없음"}])
    write(f2, [{"recipe_id": 1, "title": "재파싱", "parser_version": 2}, {"recipe_id": 3, "title": "이미 있음", "category": "빵", "category_code": "66"}])
    (d / "categories").mkdir()
    with open(d / "categories" / "recipe_categories.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["recipe_id", "group", "code", "name"])
        w.writerow([1, "종류별", "63", "밑반찬"])
    s = m.annotate_in_place(str(d), "종류별")
    rows = [json.loads(l) for p in (f1, f2) for l in p.read_text(encoding="utf-8").splitlines()]
    assert s["lines"] == 4 and len(rows) == 4                         # 줄 수·중복은 그대로
    assert [r["category"] for r in rows] == ["밑반찬", None, "밑반찬", "빵"]  # 3번은 원래 가진 분류를 지키고, 2번은 비움
    assert not list((d / "out").glob("*.tmp"))
