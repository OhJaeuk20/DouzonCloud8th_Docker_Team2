"""이미 수집된 JSONL을 정리해 새 파일로 저장한다.
  - 보이지 않는 문자(제로폭 공백 등) 제거
  - 작성자 이름(author) 항목 삭제 (예전 파서가 저장하던 개인 식별 정보)

사용: python tools/clean_jsonl.py 입력.jsonl 출력.jsonl
"""
import json
import re
import sys

INVISIBLE = re.compile("[​‌‍⁠﻿]")

src, dst = sys.argv[1], sys.argv[2]
n_lines = n_chars = n_author = 0
with open(src, encoding="utf-8") as fi, open(dst, "w", encoding="utf-8") as fo:
    for line in fi:
        cleaned, k = INVISIBLE.subn("", line)
        n_lines += bool(k)
        n_chars += k
        try:
            rec = json.loads(cleaned)
        except ValueError:          # 끊겨 깨진 줄은 그대로 둔다
            fo.write(cleaned)
            continue
        if isinstance(rec, dict) and "author" in rec:
            rec.pop("author")
            n_author += 1
            cleaned = json.dumps(rec, ensure_ascii=False) + "\n"
        fo.write(cleaned)
print(f"정리 완료: 보이지 않는 문자 {n_lines}줄({n_chars}개) · 작성자 항목 {n_author}줄 삭제 → {dst}")
