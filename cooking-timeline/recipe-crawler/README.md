# 만개의레시피 수집기 (학습용)

`https://www.10000recipe.com/recipe/list.html` 의 모든 레시피를 수집한 뒤, 3초마다 새 레시피를 확인해 가져옵니다.
Python 3.12 / 컨테이너 실행을 전제로 만들었습니다.

## 먼저 할 일: diagnose (30초)

이 코드를 만든 환경에서는 사이트의 실제 HTML을 직접 받아 볼 수 없었습니다. 그래서 파서는
JSON-LD(schema.org Recipe)를 우선 읽고, 없으면 옛 만개의레시피 CSS 구조를 시도하는 방식으로 만들었고,
**실제 사이트에 맞는지는 아래 명령으로 먼저 확인해야 합니다.**

```bash
pip install -r requirements.txt
export DATA_DIR=./data USER_AGENT="recipe-study-crawler/1.0 (personal study project; contact: 내메일@example.com)"
python -m recipe_crawler diagnose
```

확인되는 것: robots.txt 허용 여부, 목록이 **최신순인지**(ID 내림차순), 상세 1건에서 제목·재료·**조리 단계**가 읽히는지.
"파서 수정 필요"가 나오면 `recipe_crawler/parser.py`의 선택자만 고치면 됩니다. 원본 HTML을 같이 모아 두려면 `SAVE_RAW=1`로
돌리고, 파서를 고친 뒤 `python -m recipe_crawler reparse`로 다시 파싱할 수 있습니다(재크롤링 불필요).

## 실행

| 명령 | 동작 |
|---|---|
| `diagnose [--id N]` | 사이트 구조·파서 점검 |
| `backfill [--rescan]` | 목록을 끝까지 넘기며 전체 수집. 중단 후 재실행하면 이어서 진행 |
| `watch` | 3초마다 목록 앞쪽을 확인해 신규 레시피 수집 |
| `all` | backfill이 끝나면 자동으로 watch로 전환 (컨테이너 기본값) |
| `status` / `retry-failed` / `reparse` | 진행 상황 / 실패 재시도 / 원본 재파싱 |

## 컨테이너

```bash
cp .env.example .env        # USER_AGENT에 본인 연락처를 넣으세요
docker compose up -d --build
docker compose logs -f
docker compose exec crawler python -m recipe_crawler status
```

- 상태(`state.db`)와 결과(`out/*.jsonl`)는 `/data` 볼륨에 저장됩니다. 컨테이너를 지우고 다시 띄워도 이어서 진행합니다.
- **replicas는 1개만** 두세요. 두 개를 띄우면 같은 글을 중복 수집합니다.
- 몽고/카프카로 보내려면 `EXTRAS=1`로 빌드하고 `.env`의 `SINKS=jsonl,mongo,kafka` 와 접속 정보를 채웁니다(해당 sink는 이 환경에서 서버가 없어 실제 연결 테스트는 못 했습니다).
- Harbor에 올릴 때는 `docker build -t <harbor주소>/<프로젝트>/recipe-crawler:1.0 .` 후 push 합니다.

## 동작 방식

- **전체 수집**: 최신순 목록을 1페이지부터 넘기며 레시피 ID를 모읍니다. 최신순이면 수집 중 새 글이 올라와도 뒤로 밀릴 뿐 빠지지 않습니다.
  재시작 시 3페이지 앞에서 다시 시작해 중간 삭제로 밀린 경우도 보완합니다.
- **신규 감시**: 목록 1페이지를 3초(+무작위 0~0.5초)마다 읽어 DB에 없는 ID가 보이면 즉시 상세를 가져옵니다.
  오류가 나면 간격을 2배씩 늘려(최대 300초) 쉬었다가 재개합니다.
- **안전장치**: robots.txt 준수(Disallow면 중단, Crawl-delay 반영), 전역 요청 간격 제한, 429/5xx 재시도(Retry-After 존중),
  파싱 실패는 빈 데이터를 저장하지 않고 `failed`로 기록, 삭제된 글(404)은 `gone`으로 기록.
- **저장 형식** (한 레시피 = JSON 한 줄, `parser_version` 2): `recipe_id, url, title, intro, servings(_text), cook_time_min(_text),
  difficulty_text, ingredients[{group,name,amount,note,material_id,is_seasoning}], ingredients_ld[](JSON-LD 재료 문자열),
  steps[{no,text,image,minutes[]}], tags, registered_at, rating, review_count, views,
  parser_version, crawled_at, parse_flags`. 조리 단계 텍스트와 단계별 "N분" 표기(`minutes`)를 함께 저장하므로
  병렬 조리 타임라인의 입력으로 바로 쓸 수 있습니다.
  - `material_id`는 만개의레시피 재료번호로, 없는 재료(예: "토핑")는 `null`입니다. `note`는 재료 옆 작은 글씨("500원 동전크기")입니다.
  - 작성자 이름은 저장하지 않습니다. 예전 결과 파일에서 지우려면 `python tools/clean_jsonl.py 입력.jsonl 출력.jsonl`.
  - 후기(리뷰) 본문은 수집하지 않습니다(2026-12-09 결정). `rating`·`review_count`(페이지의 평균 별점·후기 수)만 남깁니다.

## 예전 데이터를 새 파서로 다시 읽기 (`reparse`)

`data/raw/*.html.gz`(SAVE_RAW=1일 때 저장된 원본)를 새 파서로 읽어 `data/out/reparsed-시각.jsonl`로 저장합니다.
사이트에 요청하지 않고, 진행 중인 수집 결과 파일에도 섞지 않습니다. 읽지 못한 번호는 `reparsed-unusable-시각.txt`에 이유와 함께 남습니다.
같은 `recipe_id`가 옛 파일과 새 파일에 모두 있으면 `parser_version`이 큰 쪽(새 파일)을 쓰세요.

## 규모와 시간

사이트 표시 기준 총 레시피는 약 27만 9천 건입니다(작업 시점). 요청 간격 1초면 상세만 약 3.2일,
2초면 약 6.5일이 걸립니다. 간격은 `BACKFILL_INTERVAL`로 조절하세요. 줄이기보다 늘리는 쪽을 권합니다.

## 알려진 한계

- 목록 페이지에 **페이지 상한**이 있으면 전체가 다 나오지 않을 수 있습니다. 로그에서 "목록 N페이지가 비어 있어"가
  예상보다 일찍 나오면 `LIST_EXTRA_PARAMS`에 카테고리 조건(예: `cat4=63`)을 바꿔 가며 여러 번 돌리세요(ID로 중복 제거됨).
- 최신순 파라미터 값(`LIST_ORDER=date`)은 확인하지 못했습니다. diagnose가 알려 줍니다.
- 수집한 레시피의 저작권은 각 작성자와 사이트에 있습니다. 개인 학습·분석용으로만 쓰고 재배포하지 마세요.
  사이트 이용약관도 한 번 확인하세요(자동 수집 조항 여부).

## 기존 JSONL 정리

```bash
python tools/clean_jsonl.py 입력.jsonl 출력.jsonl   # 보이지 않는 문자 제거
```

## 테스트

```bash
pip install pytest && python -m pytest -q tests     # 17개, 네트워크 불필요
```
