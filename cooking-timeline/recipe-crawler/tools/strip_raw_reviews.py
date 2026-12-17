"""data/raw/*.html.gz 에서 후기('요리 후기'·'포토 리뷰') 영역을 잘라내 같은 파일에 다시 쓴다.

사용 (수집기를 멈춘 상태에서):
    python3 tools/strip_raw_reviews.py [--data-dir data] [--procs 3] [--dry-run]
- 파일마다 임시 파일에 쓴 뒤 바꿔치기한다 (중간에 끊겨도 파일이 깨지지 않고, 다시 실행하면 이어서 한다).
- 잘라낸 결과가 비정상이면(제목이 없어졌거나, 조리 단계 개수가 달라지면) 그 파일은 원본 그대로 두고 목록에 남긴다.
"""
import argparse
import glob
import gzip
import os
import re
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from recipe_crawler.parser import strip_reviews  # noqa: E402


def one(args):
    path, dry = args
    try:
        with gzip.open(path, "rt", encoding="utf-8", errors="surrogateescape") as f:
            html = f.read()
        out = strip_reviews(html)
        if out == html:
            return "same", path
        if out.count("stepdescr") != html.count("stepdescr") or ("</html>" in html) != ("</html>" in out) \
                or len(out) < len(html) * 0.2:
            return "suspect", path
        if not dry:
            tmp = path + ".tmp"
            with gzip.open(tmp, "wt", encoding="utf-8", errors="surrogateescape") as f:
                f.write(out)
            os.replace(tmp, path)
        return "stripped", path
    except Exception as e:  # noqa: BLE001
        return "error", f"{path} {e!r}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--procs", type=int, default=3)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    files = sorted(glob.glob(os.path.join(a.data_dir, "raw", "*.html.gz")))
    counts, bad = {}, []
    with Pool(a.procs) as pool:
        for i, (kind, info) in enumerate(pool.imap_unordered(one, [(f, a.dry_run) for f in files], chunksize=50), 1):
            counts[kind] = counts.get(kind, 0) + 1
            if kind in ("suspect", "error"):
                bad.append(f"{kind}\t{info}")
            if i % 10000 == 0:
                print(f"  {i}/{len(files)} {counts}", flush=True)
    print(f"완료: {counts} (파일 {len(files)}개{', 시험 실행' if a.dry_run else ''})")
    if bad:
        print("확인 필요:\n" + "\n".join(bad[:20]))


if __name__ == "__main__":
    main()
