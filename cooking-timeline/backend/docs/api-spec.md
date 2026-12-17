# 병렬 조리 타임라인 생성기 — 백엔드 API 명세 (실제 코드 기준, 2026-12-17)

> 이 문서는 `backend/services/*/main.py` 라우터를 직접 읽어서 뽑았습니다. **지금 실제로 동작하는(`stub()`로 비워두지 않은) 엔드포인트만** 담았고,
> 명세에만 있고 코드에 없거나(`GET /menus` 등 안 만들기로 한 것) 만들었다가 뺀 기능(`GET /recipes/{id}/videos` — 12-15 제거)은 뺐습니다.
> 서비스 소유: **auth**(4장: 인증·사용자·냉장고) · **recipe**(5~6장: 검색·추천·재료, + 월드컵) · **timeline**(7장) · **meal**(8장: 조리기록·피드백) · **store**(9장: 근처 가게).

## 공통 규칙
- Base path: `https://api.yorijori.kro.kr:8080/api/v1` (경로별로 `haproxy-be`가 5개 서비스로 라우팅)
- 성공 응답: `{"data": ...}` (목록은 `{"data": [...], "page": {"page","size","total"}}`)
- 오류 응답: `{"error": {"code", "message", "details"?}}`. 요청 값 검증 실패는 전부 `422 VALIDATION_FAILED`.
- 인증: 로그인 성공 시 쿠키 `sid` 발급(`HttpOnly`, `Secure`, `SameSite=None`, 7일). 로그인 필요한 API는 쿠키 없거나 만료 시 `401 LOGIN_REQUIRED`.
  "로그인 선택" API는 쿠키가 있으면 그 회원 기준으로 개인화하고, 없어도(401 대신) 비회원으로 그냥 처리한다.
- 공통 운영 엔드포인트(각 서비스마다 동일): `GET /health`, `GET /health/ready`, `GET /metrics`(Prometheus, 내부망 전용, 스키마 비공개).

---

## 1. auth — 인증·사용자·냉장고

| Method | Path | 설명 | 인증 |
|---|---|---|---|
| POST | `/auth/signup` | 회원가입 | - |
| POST | `/auth/login` | 로그인, 쿠키 `sid` 발급 | - |
| POST | `/auth/logout` | 로그아웃(세션 삭제) | 필요 |
| GET | `/users/me` | 내 정보 + 취향 | 필요 |
| PUT | `/users/me/preferences` | 취향 저장(보낸 필드만 갱신) | 필요 |
| GET | `/users/me/pantry` | 내 냉장고 조회 | 필요 |
| PUT | `/users/me/pantry` | 내 냉장고 저장(통째로 교체) | 필요 |

**POST /auth/signup**
- 요청: `{email, password(8자 이상, UTF-8 72바이트 이하), nickname(공백 제외 2~20자)}`
- 응답 201: `{user_id, nickname}`
- 에러: `409 EMAIL_EXISTS`, `409 NICKNAME_EXISTS`

**POST /auth/login**
- 요청: `{email, password}`
- 응답 200: `{user_id, nickname}` + `Set-Cookie: sid=...`
- 에러: `401 INVALID_CREDENTIALS` (이메일 없음·비밀번호 틀림 구분 안 함)

**GET /users/me**
- 응답: `{user_id, email, nickname, preferences: {taste:{spicy(0~3), soup_vs_dry(soup/dry/both)}, excluded_ingredients:[{ingredient_id,name}], household_size, burners}}`

**PUT /users/me/preferences**
- 요청(전부 선택, 보낸 것만 갱신): `{taste?:{spicy?, soup_vs_dry?}, excluded_ingredient_ids?:[int], household_size?(1~10), burners?(1~4)}`
- 응답: `GET /users/me`의 `preferences`와 동일 모양
- 에러: `422 INGREDIENT_NOT_FOUND`

**GET/PUT /users/me/pantry**
- PUT 요청: `{ingredient_ids:[int]}` (최대 500, 빈 배열 = 비우기)
- 응답: `{items:[{ingredient_id, name}]}` (이름순)
- 에러(PUT): `422 INGREDIENT_NOT_FOUND`

---

## 2. recipe — 검색·추천·재료·요리 월드컵

| Method | Path | 설명 | 인증 |
|---|---|---|---|
| GET | `/situations` | 상황 키워드 10종 목록 | - |
| GET | `/search/recipes` | 문장으로 레시피 검색 | - |
| POST | `/search/selections` | 검색 결과에서 고른 레시피 기록 | 선택 |
| GET | `/recipes` | 조건으로 레시피 목록 | - |
| GET | `/recipes/{recipe_id}` | 레시피 상세(재료·단계) | - |
| GET | `/ingredients` | 재료 자동완성 | - |
| POST | `/recipes/missing-ingredients` | 선택한 레시피들의 부족 재료 | - |
| POST | `/recommendations/by-ingredients` | 가진 재료로 만들 수 있는 레시피 | - |
| GET | `/recommendations/by-sentence` | 문장으로 메뉴 추천 | 선택 |
| GET | `/videos/trending` | 요즘 인기 레시피 유튜브 영상(최근 7일) | - |
| POST | `/worldcup/games` | 요리 월드컵 시작 | 선택 |
| GET | `/worldcup/games/{game_id}` | 요리 월드컵 진행 상태 | - |
| POST | `/worldcup/games/{game_id}/pick` | 요리 월드컵 한 대결 선택 | - |
| GET | `/worldcup/stats/dishes` | 요리별 우승 횟수·승률 | - |

**GET /situations**
- 응답: `[{code, label, description}]` — `night_snack`(야식)·`hangover`(해장)·`guest`(손님상)·`lunchbox`(도시락)·`quick`(간단)·`snack`(간식)·`diet`(다이어트)·`anju`(술안주)·`nutrition`(영양식)·`holiday`(명절), 10종

**GET /search/recipes**
- 쿼리: `q(2~100자)`, `time_max?`, `page(기본1)`, `size(기본20, 최대50)`
- 문장에서 시간·상황·재료(+"빼고"류 부정 표현)·맛 표현을 규칙으로 뽑아 ES로 검색. 완전 일치(and)가 0건이면 느슨한(or) 재검색.
- 응답: `{data:[{recipe_id,title,image_url,category,cook_time_min,difficulty,views,score}], page, search_id, parsed:{ingredients, avoid_ingredients, time_max, exact_match, ...}}`

**POST /search/selections**
- 요청: `{search_id, recipe_id}` → 204
- 에러: `404 RECIPE_NOT_FOUND`

**GET /recipes**
- 쿼리: `category?, time_max?, difficulty?(아무나/초급/중급/고급/신의경지), include_ingredient_ids[]?, exclude_ingredient_ids[]?, sort(popular|new), page, size`
- 응답 항목: `{recipe_id,title,image_url,servings,cook_time_min,difficulty,views,registered_at,dish,categories[]}`

**GET /recipes/{recipe_id}**
- 응답: 위 목록 필드 + `intro, is_active, source_url, ingredients[{seq,ingredient_id,name,raw_name,group,amount_text,amount_value,unit,note}], steps[{no,text,image_url,action,kind(hands/wait),hands_min,duration_min,appliance,duration_source(text/manual/estimate)}]`
- 에러: `404 RECIPE_NOT_FOUND`

**GET /ingredients**
- 쿼리: `q(1~50자), size(기본10)`
- 응답: `[{ingredient_id, name, matched_alias}]` (이름 일치 > 이름 앞부분 > 별칭 앞부분 > 포함 순, 동률이면 많이 쓰이는 재료 먼저)

**POST /recipes/missing-ingredients**
- 요청: `{recipe_ids:[int](최대3), have:[int](가진 ingredient_id, 최대500)}`
- 응답: `{recipes:[{recipe_id,title,is_active,required_count,missing_count}], missing:[{ingredient_id,name,recipes:[recipe_id],amounts:[{recipe_id,raw_name,amount_text}]}], summary:{required_count,have_count,missing_count}}`
- 에러: `422 TOO_MANY_RECIPES`, `404 RECIPE_NOT_FOUND`

**POST /recommendations/by-ingredients**
- 요청: `{have:[int](1~200), max_missing(기본3), min_missing(기본0), time_max?, size(기본20)}`
- 응답 항목: 목록 필드 + `required_count, matched_count, missing_count, match_ratio, missing_ingredients:[{ingredient_id,name}]`
- 에러: `422 VALIDATION_FAILED`(min_missing > max_missing)

**GET /recommendations/by-sentence**
- 쿼리: `q(2~100자), limit(기본6), exclude_recipe_ids[]?`
- 응답: `{title, personalized, analysis:{tags, want_menus[](미구현,항상빈배열), want_ingredients, avoid_ingredients, avoid_tags[], recent_menus[](미구현,항상빈배열)}, items:[{menu_id,name,image_url,dish_type,cook_min,cost_per_serving(항상null),reasons}]}`

**GET /videos/trending**
- 쿼리: `limit(기본20, 최대100)`
- 데이터 출처: Redis(`yorijori:trending:*`, 유튜브 수집기가 채움). 30일 지나면 빈 목록.
- 응답: `{fetched_at, videos:[{video_id,url,title,channel,thumbnail_url,published_at,view_count,views_per_day,duration_sec,rank,rank_change,views_per_day_change,trend(up/down/same/new)}]}`

**POST /worldcup/games**
- 요청: `{round_size(4/8/16/32, 기본16)}`
- 응답 201: `{game_id, round_size, progress:{done,total}, done:false, match:{round_no,match_no,left:{dish_id,name,image_url},right:{...}}}`
- 에러: `422 INVALID_ROUND_SIZE`, `422 NOT_ENOUGH_DISHES`(레시피 3개 미만인 dish는 후보 제외)

**GET /worldcup/games/{game_id}**
- 응답: 시작 응답과 같은 모양(진행 중이면 `match`, 끝났으면 `done:true, champion`)
- 에러: `404 GAME_NOT_FOUND`

**POST /worldcup/games/{game_id}/pick**
- 요청: `{round_no(≥2, 2=결승), match_no(≥1), winner_dish_id}`
- 에러: `409 GAME_ALREADY_FINISHED`, `409 MATCH_NOT_CURRENT`, `422 INVALID_WINNER`

**GET /worldcup/stats/dishes**
- 응답: `[{dish_id,name,champion_count,matches,wins,win_rate}]` (대결 5판 미만, 레시피 3개 미만 dish는 제외)

---

## 3. timeline — 병렬 조리 타임라인

| Method | Path | 설명 | 인증 |
|---|---|---|---|
| POST | `/timelines` | 병렬 조리 타임라인 생성 | 선택 |
| GET | `/timelines/{timeline_id}` | 타임라인 조회 | - |
| POST | `/timelines/{timeline_id}/start` | 조리 시작, 타이머 설정 | - |
| GET | `/timelines/{timeline_id}/status` | 지금 할 일과 남은 시간 | - |
| POST | `/timelines/{timeline_id}/items/{item_key}/complete` | 단계 완료 보고(필요시 재계산) | - |
| POST | `/timelines/{timeline_id}/replan` | 남은 단계 다시 계산 | - |
| GET | `/timelines/{timeline_id}/events` | 실시간 알림(SSE) | - |

**POST /timelines**
- 요청: `{recipe_ids:[int](1~3), servings?, burners?(1~4, 생략시 로그인이면 preferences.burners, 아니면 2), serve_at?(미반영), buffer_min(0~60, 기본0)}`
- 응답 201: `{timeline_id, state:"planned", burners, buffer_min, items:[{key,recipe_id,step_no,text,kind,hands_min,start_min,end_min,burner,appliance,duration_source,status:"pending"}], total_min, warnings:[]}`
- 에러: `422 TOO_MANY_RECIPES`, `404 RECIPE_NOT_FOUND`, `422 RECIPE_UNAVAILABLE`, `422 NO_STEPS`

**GET /timelines/{id}** / **GET .../status**
- 저장소: Redis(없으면 503 `STORE_UNAVAILABLE`), 만료/없음은 `404 TIMELINE_NOT_FOUND`
- `/status` 응답: `{timeline_id, state, started_at, now, running:[{...,remaining_sec,overdue}], next, elapsed_min, remaining_min, late_min, done_count, total_count}`

**POST /timelines/{id}/start**
- 요청: `{started_at?}` → 에러 `409 ALREADY_STARTED`

**POST /timelines/{id}/items/{item_key}/complete**
- 요청: `{completed_at?}`
- 계획과 3분 넘게 어긋나면 남은 항목 자동 재계산(`replanned:true`)
- 에러: `404 ITEM_NOT_FOUND`, `409 ITEM_NOT_ACTIVE`, `422 INVALID_COMPLETED_AT`

**POST /timelines/{id}/replan**
- 요청: `{burners?}` (진행 중일 때만) → 에러 `409 ITEM_NOT_ACTIVE`

**GET /timelines/{id}/events** (SSE, 최대 1시간 연결)
- 이벤트: `snapshot`(연결 시), `step_due`, `timer_done`, `replanned`, `finished`, `expired`, 15초 keep-alive

---

## 4. meal — 조리 기록·피드백

| Method | Path | 설명 | 인증 |
|---|---|---|---|
| POST | `/meals` | 만들었어요 기록 + 별점 | 필요 |
| GET | `/meals` | 내 조리 기록(최근순) | 필요 |
| POST | `/timelines/{timeline_id}/feedback` | 단계별 실제 소요 시간 제출 | 필요 |

**POST /meals**
- 요청: `{timeline_id?(UUID, 있으면 실제 소요시간도 저장), recipe_ids:[int](최대5), ratings:[{recipe_id,stars(1~5),memo?(200자)}], cooked_at?}`
- 응답 201: `{meal_id}`
- 에러: `422 TOO_MANY_RECIPES`, `422 INVALID_RATING`, `422 INVALID_COOKED_AT`

**GET /meals**
- 쿼리: `page, size, from?(날짜), to?(날짜)`
- 응답 항목: `{meal_id, cooked_at, actual_min, recipes:[{recipe_id,title,stars,memo}]}`

**POST /timelines/{id}/feedback**
- 요청: `{items:[{item_key, actual_min}]}` (일부 단계만 보내도 됨) → 204
- 에러: `404 TIMELINE_NOT_FOUND`, `422 UNKNOWN_STEP_KEY`, `422 INVALID_ACTUAL_MIN`

---

## 5. store — 근처 가게

| Method | Path | 설명 | 인증 |
|---|---|---|---|
| GET | `/stores/nearby` | 재료를 살 만한 근처 가게 | - |

- 쿼리: `lat, lng, radius(기본1000,최대5000), ingredient_ids[]?(아직 업종 추론에 안 씀), type?(mart/convenience/market, 기본 mart), page, size(최대15)`
- 카카오 로컬 API를 그대로 중계(응답 저장 안 함)
- 응답 항목: `{name,category,address,lat,lng,distance_m,phone,place_url}`
- 에러: `422 INVALID_COORDINATE`, `502 KAKAO_UNAVAILABLE`, `503 STORE_UNAVAILABLE`

---

## 공통 에러 코드
`401 LOGIN_REQUIRED` · `401 INVALID_CREDENTIALS` · `404 NOT_FOUND`(라우트 자체 없음) · `422 VALIDATION_FAILED` ·
`503 DB_UNAVAILABLE` / `STORE_UNAVAILABLE`(Redis) / `SEARCH_UNAVAILABLE`(ES) · `409 CONFLICT` · `500 INTERNAL_ERROR`

## 이번 추출에서 "사용 중 아님"으로 뺀 것
- `GET /recipes/{id}/videos` — 12-15 완전 제거(요청한 적 없는 기능, 라우트 자체가 코드에 없음)
- `GET /menus` — 만들지 않기로 결정(`menu_id = recipe_id` 관례만 사용)
- `common/app.py`의 `stub()` 헬퍼 — 현재 이걸로 등록된 501 자리는 하나도 없음(전부 구현 완료)
