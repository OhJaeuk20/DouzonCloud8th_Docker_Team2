-- =====================================================================
-- 요리조리 정형 DB (MariaDB) 스키마  v9  (2026-12-17)   표 19개 + 뷰 3개   (컬럼 103개, FK 26개, CHECK 4개)
--   기준: 2026-12-17 10:45 KST 에 서버 Master(worker5, 컨테이너 db_mariadb2, MariaDB 12.3.4)의 information_schema 와
--         SHOW CREATE TABLE 을 읽은 그대로다. (읽기만 했고 서버는 바꾸지 않았다)
--   A. 레시피 데이터(만개의레시피 크롤링) 8개 : dish, recipe, recipe_category, ingredient, ingredient_alias,
--        recipe_ingredient, cook_action, recipe_step
--   B. 회원 3개                                : member, member_ingredient, member_excluded_ingredient
--   C. 서비스 기록 8개                         : timeline, timeline_recipe, worldcup_game, worldcup_match,
--                                                search_selection, step_feedback, meal, meal_recipe
--   뷰: v_recipe_time(레시피별 시간 합계), v_dish(요리별 레시피 수), v_worldcup_game(월드컵 한 판의 시간대·계절·우승)
--   저장 프로시저·함수·트리거는 없다.
-- v8(표 17개)에서 v9 로 바뀐 것 (전부 서버에 이미 적용돼 있던 것을 파일에 옮긴 것)
--   넣은 표 2개(2026-12-14): meal(조리 기록), meal_recipe(조리 기록에 담긴 레시피와 별점)
--   recipe 에 칸 1개 추가(2026-12-15): image_url (title 바로 뒤)
--   뺀 칸 2개(2026-12-15): ingredient.is_seasoning, recipe_ingredient.is_seasoning
--   recipe_category 는 이제 빈 표가 아니다(2026-12-17 기준 약 12.9만 행. information_schema 의 추정치라 정확한 수는 아니다)
-- v7(표 14개)에서 v8 로 바뀐 것 (2026-12-13 20:48 KST 에 팀장 SQL 을 서버 Master(worker5 mariadb2)에 적용한 내용 그대로)
--   넣은 표 3개: search_selection, member_excluded_ingredient, step_feedback
--   member 에 칸 3개 추가: taste_spicy, taste_soup_vs_dry, household_size
--   팀장 SQL 원문과 다른 점: 기존 표의 번호 칸과 FK 타입이 맞아야 해서 recipe_id·member_id·ingredient_id 는 INT UNSIGNED,
--                            step_no 는 SMALLINT UNSIGNED 로 넣었다. 나머지 타입(BIGINT, CHAR(36), TINYINT, INT, ENUM)은 원문 그대로.
--   새 표 3개는 서버에서 문자 정렬 규칙(collation)이 utf8mb4_uca1400_ai_ci 이고(MariaDB 12 기본값), 기존 표 14개는 utf8mb4_unicode_ci 다.
--   새 표·칸에는 서버에 COMMENT 가 없다. 아래 설명은 이 파일에만 있는 주석(--)이고, [추측] 표시는 이름과 CHECK 조건을 보고 짐작한 뜻이다.
-- v6(표 18개)에서 v7 로 바뀐 것
--   뺀 표: member_favorite(찜), keyword, keyword_stat(키워드 사전), review(후기 본문. 12/9 팀 결정)
--          후기 표를 빼면서 recipe 표의 review_count(후기 수), rating_avg(평균 별점)도 뺐다. 후기 관련 값은 DB에 없다.
--   뺀 표(12/9 추가): cuisine(국가 분류). dish 표의 cuisine_id 도 같이 뺐다.
--   member: email 삭제, is_admin(관리자 계정 여부) 추가
--   넣은 표: recipe_category(레시피 분류). 분류 사전 표(category) 없이 분류 이름을 직접 가진다.
--            v2 원문에는 분류(categories)가 없어서 지금은 빈 표다. 크롤러가 분류를 주면 normalize_v2.py 가 채운다.
-- 시간 규칙: DATETIME 은 모두 UTC 로 저장하고 화면에서만 KST(+9시간)로 바꿔 보여 준다.
--            단 recipe.registered_at 은 사이트 표기(KST) 그대로다.
-- 실행: mariadb -u <사용자> -p < schema_mariadb_v9.sql    (비밀번호는 보안상 생략)
-- =====================================================================
CREATE DATABASE IF NOT EXISTS yorijori DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE yorijori;

-- 다시 실행해도 되도록 기존 표를 먼저 지운다. 아래 목록에는 예전 판(v1~v6)에만 있던 표
-- (keyword_stat, keyword, member_favorite, review, worldcup_log, recipe_tag, tag, category, course)도 들어 있다. 예전 판이 깔린 DB를 깨끗이 바꾸려는 것이고, 없으면 그냥 넘어간다.
DROP VIEW IF EXISTS v_recipe_time, v_worldcup_game, v_dish;
SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS meal_recipe, meal, step_feedback, search_selection, member_excluded_ingredient,
                     keyword_stat, keyword, worldcup_match, worldcup_game, worldcup_log, timeline_recipe, timeline,
                     member_favorite, member_ingredient, member, review, recipe_tag, tag, recipe_step, cook_action,
                     recipe_ingredient, ingredient_alias, ingredient, recipe_category, category, recipe, dish, course, cuisine;
SET FOREIGN_KEY_CHECKS = 1;

-- =====================================================================
-- A. 레시피 데이터
-- =====================================================================

-- 요리: "김치찌개"처럼 같은 요리의 레시피 여러 개를 하나로 묶는 이름표.
--     만개의레시피에는 김치찌개 레시피가 여러 개라서, 추천·월드컵은 요리 단위로 하고 타임라인은 그중 레시피 하나를 고른다.
CREATE TABLE dish (
  dish_id SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '요리 번호(우리 DB 일련번호)',
  name    VARCHAR(100) NOT NULL COMMENT '요리 이름(예: 김치찌개). 레시피 제목에서 요리 이름 사전으로 찾아 붙임',
  rep_recipe_id INT UNSIGNED NULL COMMENT '대표 레시피 번호. 서비스(타임라인·부족 재료)는 기본으로 이 레시피를 쓴다. 선정 기준은 normalize_v2.py 참고',
  PRIMARY KEY (dish_id),
  UNIQUE KEY uk_dish_name (name),
  KEY ix_dish_rep (rep_recipe_id)
) ENGINE=InnoDB COMMENT='요리(같은 요리의 레시피 묶음)';

-- A1. 레시피: 1행 = 만개의레시피 레시피 1개. 레시피 번호 하나에 값이 하나뿐인 것만 둔다.
CREATE TABLE recipe (
  recipe_id     INT UNSIGNED NOT NULL COMMENT '만개의레시피 레시피 번호. 원문 주소 = https://www.10000recipe.com/recipe/{recipe_id}',
  dish_id       SMALLINT UNSIGNED NULL COMMENT '[추정] 어떤 요리의 레시피인지(제목으로 판별). 사전에 없는 요리면 NULL',
  title         VARCHAR(300) NOT NULL COMMENT '레시피 제목',
  image_url     VARCHAR(500) NULL COMMENT '대표 사진 URL (원본 사이트)',
  intro        TEXT NULL COMMENT '소개글',
  servings      TINYINT UNSIGNED NULL COMMENT '몇 인분(원문 servings 숫자). 수집 못 했으면 NULL',
  cook_time_min SMALLINT UNSIGNED NULL COMMENT '사이트 표기 조리 시간 상한(분, 원문 cook_time_min): 5,10,15,20,30,60,90. 120 = "2시간 이내" 또는 "2시간 이상"(원문 숫자로는 구분 안 됨)',
  difficulty    ENUM('아무나','초급','중급','고급','신의경지') NULL COMMENT '사이트 표기 난이도(원문 difficulty_text)',
  views         INT UNSIGNED NULL COMMENT '수집 시점 조회수(원문 views)',
  registered_at DATETIME NULL COMMENT '사이트 등록 일시(KST, 원문 registered_at)',
  crawled_at    DATETIME NOT NULL COMMENT '수집 일시(UTC)',
  parser_version TINYINT UNSIGNED NULL COMMENT '수집한 크롤러 판 번호(원문 parser_version). 지금은 2',
  is_active     TINYINT(1) NOT NULL DEFAULT 1 COMMENT '서비스 노출 여부. 0=제외(재료나 조리 단계가 수집되지 않은 글, 도시락처럼 여러 요리를 한 번에 담은 글). 지우지 않고 표시만 한다',
  PRIMARY KEY (recipe_id),
  KEY ix_recipe_dish (dish_id, views),
  KEY ix_recipe_view (views),
  KEY ix_recipe_time (cook_time_min),
  CONSTRAINT fk_recipe_dish FOREIGN KEY (dish_id) REFERENCES dish(dish_id) ON DELETE SET NULL
) ENGINE=InnoDB COMMENT='레시피';

-- 레시피 분류: 레시피 하나에 분류가 여러 개일 수 있어서 따로 둔다 (1:N). 분류 이름을 직접 가진다.
--     v8 때는 빈 표였지만 2026-12-17 기준 서버에는 약 12.9만 행이 들어 있다(추정치).
CREATE TABLE recipe_category (
  recipe_id     INT UNSIGNED NOT NULL COMMENT '레시피 번호',
  category_name VARCHAR(50) NOT NULL COMMENT '분류 이름(예: 찌개)',
  PRIMARY KEY (recipe_id, category_name),
  KEY ix_rc_name (category_name, recipe_id),
  CONSTRAINT fk_rc_recipe FOREIGN KEY (recipe_id) REFERENCES recipe(recipe_id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='레시피 분류';

-- 대표 레시피 FK 는 recipe 표가 생긴 뒤에 건다(dish 와 recipe 가 서로를 가리키기 때문).
ALTER TABLE dish ADD CONSTRAINT fk_dish_rep FOREIGN KEY (rep_recipe_id) REFERENCES recipe(recipe_id) ON DELETE SET NULL;

-- A2. 재료 사전: 재료 이름을 한 번만 저장. "부족 재료 안내"는 이 번호끼리 비교한다.
CREATE TABLE ingredient (
  ingredient_id INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '재료 번호(우리 DB 일련번호)',
  name          VARCHAR(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL COMMENT '[추정] 표준 재료명. 사이트 재료 번호(material_id)가 같은 줄을 한 재료로 묶고 그중 가장 자주 적힌 이름을 쓴다. 대소문자 구분',
  PRIMARY KEY (ingredient_id),
  UNIQUE KEY uk_ingredient_name (name)
) ENGINE=InnoDB COMMENT='재료 사전';

-- A3. 재료 별칭: 사용자가 "간마늘"이라고 쳐도 "다진마늘"로 찾아 주기 위한 표
CREATE TABLE ingredient_alias (
  alias         VARCHAR(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL COMMENT '다르게 부르는 이름(예: 간마늘)',
  ingredient_id INT UNSIGNED NOT NULL COMMENT '가리키는 표준 재료 번호',
  PRIMARY KEY (alias),
  KEY ix_alias_ingredient (ingredient_id),
  CONSTRAINT fk_alias_ingredient FOREIGN KEY (ingredient_id) REFERENCES ingredient(ingredient_id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='재료 별칭';

-- A4. 레시피별 재료: 어떤 레시피에 어떤 재료가 얼마나 들어가는지 (N:M + 분량)
CREATE TABLE recipe_ingredient (
  recipe_id     INT UNSIGNED NOT NULL COMMENT '레시피 번호',
  seq           SMALLINT UNSIGNED NOT NULL COMMENT '레시피 안에서 재료가 적힌 순번(1부터)',
  ingredient_id INT UNSIGNED NOT NULL COMMENT '재료 사전 번호',
  material_id   INT UNSIGNED NULL COMMENT '만개의레시피 재료 번호(원문 material_id). 사이트가 번호를 안 붙인 재료는 NULL',
  group_name    VARCHAR(100) NULL COMMENT '사이트의 재료 묶음 이름(재료, 양념, 소스 등)',
  raw_name      VARCHAR(200) NOT NULL COMMENT '사이트에 적힌 재료명 원문(예: 다진 마늘)',
  amount_text   VARCHAR(100) NULL COMMENT '분량 원문(예: 1/2T, 약간)',
  amount_value  DECIMAL(10,3) NULL COMMENT '분량 원문에서 뽑은 숫자(1/2T -> 0.5). 숫자가 없으면 NULL',
  unit          VARCHAR(30) NULL COMMENT '분량 원문에서 뽑은 단위(T, 개, ml 등)',
  note          VARCHAR(200) NULL COMMENT '부가 설명(예: 종이컵 5컵)',
  PRIMARY KEY (recipe_id, seq),
  KEY ix_ri_ingredient (ingredient_id, recipe_id),
  KEY ix_ri_material (material_id),
  CONSTRAINT fk_ri_recipe     FOREIGN KEY (recipe_id)     REFERENCES recipe(recipe_id) ON DELETE CASCADE,
  CONSTRAINT fk_ri_ingredient FOREIGN KEY (ingredient_id) REFERENCES ingredient(ingredient_id)
) ENGINE=InnoDB COMMENT='레시피별 재료';

-- A5. 조리 동작 코드: "끓이기는 화구를 쓰고 방치할 수 있다"처럼 동작에 딸린 성질을 한 곳에만 둔다.
--     (단계마다 화구 여부를 적으면 같은 동작인데 값이 달라지는 모순이 생길 수 있어서 분리)
CREATE TABLE cook_action (
  action_id           TINYINT UNSIGNED NOT NULL COMMENT '동작 번호',
  name                VARCHAR(20) NOT NULL COMMENT '동작 이름(끓이기, 볶기, 썰기 ...)',
  appliance           ENUM('NONE','BURNER','OVEN','MICROWAVE','RICE_COOKER') NOT NULL DEFAULT 'NONE' COMMENT '차지하는 조리 기구. BURNER=화구(가스·인덕션), NONE=불 사용 안 함',
  is_passive          TINYINT(1) NOT NULL DEFAULT 0 COMMENT '1=시작해 두면 손이 비는 동작(끓이기·재우기 등), 0=계속 손이 가는 동작',
  default_active_sec  SMALLINT UNSIGNED NOT NULL COMMENT '[임의 기본값] 손작업 시간(초). 문장에 시간이 없을 때 사용',
  default_passive_sec SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '[임의 기본값] 방치 시간(초). 문장에 시간이 없을 때 사용',
  PRIMARY KEY (action_id),
  UNIQUE KEY uk_action_name (name)
) ENGINE=InnoDB COMMENT='조리 동작 코드';

-- A6. 조리 순서: 병렬 조리 타임라인의 기본 데이터.
--     한 단계 = 손작업 active_sec 초 -> 이어서 방치 passive_sec 초. 방치 중에는 다른 요리를 할 수 있다.
--     동작의 조리 기구(cook_action.appliance)는 active+passive 시간 동안 계속 차지한다.
--     action_id, active_sec, passive_sec 는 사이트 원문에 없어 문장 규칙으로 [추정]한 값이다.
CREATE TABLE recipe_step (
  recipe_id   INT UNSIGNED NOT NULL COMMENT '레시피 번호',
  step_no     SMALLINT UNSIGNED NOT NULL COMMENT '단계 번호(1부터). 같은 레시피 안에서는 이 순서대로 진행',
  description TEXT NOT NULL COMMENT '조리 설명 원문',
  image_url   VARCHAR(500) NULL COMMENT '단계 사진 주소',
  action_id   TINYINT UNSIGNED NOT NULL COMMENT '[추정] 이 단계의 대표 동작',
  active_sec  INT UNSIGNED NOT NULL COMMENT '[추정] 손작업 시간(초). 이 동안은 다른 일을 못 함',
  passive_sec INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '[추정] 방치 시간(초). 이 동안 다른 요리 가능. 0이면 방치 없음',
  time_source ENUM('TEXT','RULE','MANUAL') NOT NULL COMMENT '시간 출처: TEXT=문장에 적힌 시간(원문 minutes, 여러 개면 가장 큰 값. 예: 10분간), RULE=동작 기본값을 사이트 조리 시간에 맞춰 비율 조정한 값, MANUAL=사람이 직접 보정',
  PRIMARY KEY (recipe_id, step_no),
  KEY ix_step_action (action_id),
  CONSTRAINT fk_step_recipe FOREIGN KEY (recipe_id) REFERENCES recipe(recipe_id) ON DELETE CASCADE,
  CONSTRAINT fk_step_action FOREIGN KEY (action_id) REFERENCES cook_action(action_id)
) ENGINE=InnoDB COMMENT='조리 순서';

-- =====================================================================
-- B. 회원 (우리 서비스 가입자)
-- =====================================================================
CREATE TABLE member (
  member_id     INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '회원 번호',
  login_id      VARCHAR(50) NOT NULL COMMENT '로그인 아이디',
  password_hash VARCHAR(255) NOT NULL COMMENT '비밀번호 해시(bcrypt 등). 평문 저장 금지',
  nickname      VARCHAR(50) NOT NULL COMMENT '닉네임',
  is_admin      TINYINT(1) NOT NULL DEFAULT 0 COMMENT '관리자 계정 여부. 1=관리자, 0=일반 회원',
  burner_count  TINYINT UNSIGNED NOT NULL DEFAULT 2 COMMENT '집 화구 수. 타임라인을 짤 때 기본값으로 사용',
  status        ENUM('ACTIVE','WITHDRAWN') NOT NULL DEFAULT 'ACTIVE' COMMENT '계정 상태: ACTIVE=사용 중, WITHDRAWN=탈퇴',
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '가입 일시(UTC)',
  last_login_at DATETIME NULL COMMENT '마지막 로그인 일시(UTC)',
  -- 아래 3칸은 v8 추가(팀장 SQL). 서버에는 COMMENT 없음
  -- taste_spicy: [추측] 매운맛 선호 단계 0~3
  taste_spicy       TINYINT NULL CHECK (taste_spicy BETWEEN 0 AND 3),
  -- taste_soup_vs_dry: [추측] 국물 요리(soup)·국물 없는 요리(dry)·둘 다(both) 선호
  taste_soup_vs_dry ENUM('soup','dry','both') NULL,
  -- household_size: [추측] 가구원 수 1~10
  household_size    TINYINT NULL CHECK (household_size BETWEEN 1 AND 10),
  PRIMARY KEY (member_id),
  UNIQUE KEY uk_member_login (login_id),
  UNIQUE KEY uk_member_nickname (nickname)
) ENGINE=InnoDB COMMENT='회원';

-- 보유 재료: 회원이 가진 재료 (N:M). "부족 재료 안내"의 입력
CREATE TABLE member_ingredient (
  member_id     INT UNSIGNED NOT NULL COMMENT '회원 번호',
  ingredient_id INT UNSIGNED NOT NULL COMMENT '가진 재료 번호',
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록 일시(UTC)',
  PRIMARY KEY (member_id, ingredient_id),
  KEY ix_mi_ingredient (ingredient_id),
  CONSTRAINT fk_mi_member     FOREIGN KEY (member_id)     REFERENCES member(member_id) ON DELETE CASCADE,
  CONSTRAINT fk_mi_ingredient FOREIGN KEY (ingredient_id) REFERENCES ingredient(ingredient_id)
) ENGINE=InnoDB COMMENT='회원 보유 재료 (N:M)';

-- 제외 재료(v8 추가, 팀장 SQL): [추측] 회원이 빼고 싶은 재료(못 먹거나 싫어하는 재료). 회원과 재료를 잇는 중간 표 (N:M)
CREATE TABLE member_excluded_ingredient (
  member_id     INT UNSIGNED NOT NULL,
  ingredient_id INT UNSIGNED NOT NULL,
  PRIMARY KEY (member_id, ingredient_id),
  KEY fk_mei_ingredient (ingredient_id),
  CONSTRAINT fk_mei_ingredient FOREIGN KEY (ingredient_id) REFERENCES ingredient(ingredient_id),
  CONSTRAINT fk_mei_member     FOREIGN KEY (member_id)     REFERENCES member(member_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- =====================================================================
-- C. 서비스 기록
-- =====================================================================
-- 만든 타임라인: 한 번 타임라인을 만들 때마다 1행. 걸린 시간은 만든 시점의 결과를 그대로 남기는 기록.
CREATE TABLE timeline (
  timeline_id    BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '타임라인 번호',
  member_id      INT UNSIGNED NULL COMMENT '만든 회원(비회원이면 NULL)',
  burner_count   TINYINT UNSIGNED NOT NULL COMMENT '이때 사용한 화구 수',
  sequential_sec INT UNSIGNED NOT NULL COMMENT '요리를 하나씩 차례로 했을 때 걸리는 시간(초)',
  parallel_sec   INT UNSIGNED NOT NULL COMMENT '병렬로 짰을 때 걸리는 시간(초). 단축 시간 = sequential_sec - parallel_sec',
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '생성 일시(UTC)',
  PRIMARY KEY (timeline_id),
  KEY ix_tl_member (member_id, created_at),
  CONSTRAINT fk_tl_member FOREIGN KEY (member_id) REFERENCES member(member_id) ON DELETE SET NULL
) ENGINE=InnoDB COMMENT='병렬 조리 타임라인 생성 기록';

-- 타임라인에 담은 요리 (N:M)
CREATE TABLE timeline_recipe (
  timeline_id BIGINT UNSIGNED NOT NULL COMMENT '타임라인 번호',
  recipe_id   INT UNSIGNED NOT NULL COMMENT '함께 만든 레시피 번호',
  sort_order  TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT '담은 순서(1부터)',
  PRIMARY KEY (timeline_id, recipe_id),
  KEY ix_tr_recipe (recipe_id),
  CONSTRAINT fk_tr_timeline FOREIGN KEY (timeline_id) REFERENCES timeline(timeline_id) ON DELETE CASCADE,
  CONSTRAINT fk_tr_recipe   FOREIGN KEY (recipe_id)   REFERENCES recipe(recipe_id)
) ENGINE=InnoDB COMMENT='타임라인에 담은 요리 (N:M)';

-- 요리 월드컵 한 판: 누가, 언제, 몇 강으로 했는지. 시간대·계절은 started_at 에서 계산(뷰 v_worldcup_game).
CREATE TABLE worldcup_game (
  game_id     BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '월드컵 판 번호',
  member_id   INT UNSIGNED NULL COMMENT '참여 회원(비회원이면 NULL)',
  round_size  TINYINT UNSIGNED NOT NULL COMMENT '시작 강수(16강이면 16)',
  started_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '시작 일시(UTC)',
  finished_at DATETIME NULL COMMENT '결승까지 끝낸 일시(UTC). 중간에 나가면 NULL',
  PRIMARY KEY (game_id),
  KEY ix_wg_member (member_id),
  KEY ix_wg_started (started_at),
  CONSTRAINT fk_wg_member FOREIGN KEY (member_id) REFERENCES member(member_id) ON DELETE SET NULL
) ENGINE=InnoDB COMMENT='요리 월드컵 한 판';

-- 요리 월드컵 대결: 한 판 안의 대결 하나하나. 선택한 요리와 떨어진 요리(레시피가 아니라 요리 단위).
CREATE TABLE worldcup_match (
  game_id          BIGINT UNSIGNED NOT NULL COMMENT '월드컵 판 번호',
  round_no         TINYINT UNSIGNED NOT NULL COMMENT '몇 강 대결인지(16, 8, 4, 2). 2 = 결승',
  match_no         TINYINT UNSIGNED NOT NULL COMMENT '그 강 안에서 몇 번째 대결인지(1부터)',
  winner_dish_id   SMALLINT UNSIGNED NOT NULL COMMENT '선택한 요리',
  loser_dish_id    SMALLINT UNSIGNED NOT NULL COMMENT '떨어진 요리',
  PRIMARY KEY (game_id, round_no, match_no),
  KEY ix_wm_winner (winner_dish_id),
  KEY ix_wm_loser (loser_dish_id),
  CONSTRAINT fk_wm_game   FOREIGN KEY (game_id)          REFERENCES worldcup_game(game_id) ON DELETE CASCADE,
  CONSTRAINT fk_wm_winner FOREIGN KEY (winner_dish_id)   REFERENCES dish(dish_id),
  CONSTRAINT fk_wm_loser  FOREIGN KEY (loser_dish_id)    REFERENCES dish(dish_id)
) ENGINE=InnoDB COMMENT='요리 월드컵 대결(선택 로그)';

-- 검색 선택 기록(v8 추가, 팀장 SQL): [추측] 검색 한 번(search_id, UUID 36자)의 결과에서 어떤 레시피를 골랐는지 남기는 기록
CREATE TABLE search_selection (
  selection_id BIGINT NOT NULL AUTO_INCREMENT,
  search_id    CHAR(36) NOT NULL,
  recipe_id    INT UNSIGNED NOT NULL,
  member_id    INT UNSIGNED NULL,
  created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (selection_id),
  KEY fk_search_selection_recipe (recipe_id),
  KEY fk_search_selection_member (member_id),
  KEY idx_search_selection_search (search_id),
  CONSTRAINT fk_search_selection_member FOREIGN KEY (member_id) REFERENCES member(member_id) ON DELETE SET NULL,
  CONSTRAINT fk_search_selection_recipe FOREIGN KEY (recipe_id) REFERENCES recipe(recipe_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- 조리 단계 실제 시간(v8 추가, 팀장 SQL): [추측] 사용자가 어떤 레시피의 몇 번째 단계를 실제로 몇 초 걸려 했는지 받는 기록
--     FK 는 recipe(recipe_id) 로만 걸려 있다. (recipe_id, step_no) 를 recipe_step 에 묶는 FK 는 없다(서버 그대로).
CREATE TABLE step_feedback (
  feedback_id BIGINT NOT NULL AUTO_INCREMENT,
  recipe_id   INT UNSIGNED NOT NULL,
  step_no     SMALLINT UNSIGNED NOT NULL,
  actual_sec  INT NOT NULL CHECK (actual_sec > 0 AND actual_sec <= 36000),
  member_id   INT UNSIGNED NULL,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (feedback_id),
  KEY fk_step_feedback_member (member_id),
  KEY idx_step_feedback_step (recipe_id, step_no),
  CONSTRAINT fk_step_feedback_member FOREIGN KEY (member_id) REFERENCES member(member_id) ON DELETE SET NULL,
  CONSTRAINT fk_step_feedback_recipe FOREIGN KEY (recipe_id) REFERENCES recipe(recipe_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- 조리 기록(v9 추가, 2026-12-14 팀원 SQL 원문 그대로): 회원이 요리한 기록 한 번이 1행. 설명은 서버 COMMENT 그대로다.
--     timeline_uuid 는 Redis 에 있는 타임라인의 UUID 이고, 위의 timeline 표와 FK 로 이어져 있지 않다(서버 그대로).
CREATE TABLE meal (
  meal_id       BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '조리 기록 번호',
  member_id     INT UNSIGNED NOT NULL COMMENT '기록한 회원',
  timeline_uuid CHAR(36) NULL COMMENT '병렬 타임라인으로 만들었다면 그 타임라인 UUID(Redis에서 24시간 뒤 사라짐)',
  actual_sec    INT UNSIGNED NULL COMMENT '타임라인 시작부터 마지막 단계 완료까지 실제 걸린 시간(초). 타임라인이 없거나 끝까지 진행하지 않았으면 NULL',
  cooked_at     DATETIME NOT NULL COMMENT '요리한 일시(UTC)',
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '기록 일시(UTC)',
  PRIMARY KEY (meal_id),
  KEY ix_meal_member (member_id, cooked_at),
  CONSTRAINT fk_meal_member FOREIGN KEY (member_id) REFERENCES member(member_id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='조리 기록';

-- 조리 기록에 담긴 레시피(v9 추가, 2026-12-14 팀원 SQL 원문 그대로): 조리 기록과 레시피를 잇는 중간 표 (N:M) + 별점·메모
CREATE TABLE meal_recipe (
  meal_id   BIGINT UNSIGNED NOT NULL COMMENT '조리 기록 번호',
  recipe_id INT UNSIGNED NOT NULL COMMENT '만든 레시피',
  stars     TINYINT UNSIGNED NULL COMMENT '별점 1~5. 남기지 않았으면 NULL',
  memo      VARCHAR(200) NULL COMMENT '한 줄 메모',
  PRIMARY KEY (meal_id, recipe_id),
  KEY ix_mr_recipe (recipe_id),
  CONSTRAINT fk_mr_meal   FOREIGN KEY (meal_id)   REFERENCES meal(meal_id) ON DELETE CASCADE,
  CONSTRAINT fk_mr_recipe FOREIGN KEY (recipe_id) REFERENCES recipe(recipe_id),
  CONSTRAINT ck_mr_stars CHECK (stars IS NULL OR stars BETWEEN 1 AND 5)
) ENGINE=InnoDB COMMENT='조리 기록에 담긴 레시피와 별점';

-- =====================================================================
-- 뷰: 계산해서 나오는 값은 표에 저장하지 않고 뷰로 본다(값이 서로 어긋나는 일을 막기 위해).
-- =====================================================================
-- 레시피별 시간 합계와 화구 사용 여부 (recipe_step 에서 계산)
CREATE VIEW v_recipe_time AS
SELECT s.recipe_id,
       COUNT(*)                                   AS step_count,
       SUM(s.active_sec)                          AS active_sec,
       SUM(s.passive_sec)                         AS passive_sec,
       SUM(s.active_sec + s.passive_sec)          AS total_sec,
       MAX(a.appliance = 'BURNER')                AS uses_burner
FROM recipe_step s JOIN cook_action a ON a.action_id = s.action_id
GROUP BY s.recipe_id;

-- 요리별 레시피 수 (recipe 에서 계산)
CREATE VIEW v_dish AS
SELECT d.dish_id, d.name, d.rep_recipe_id, COUNT(r.recipe_id) AS recipe_count
FROM dish d LEFT JOIN recipe r ON r.dish_id = d.dish_id
GROUP BY d.dish_id, d.name, d.rep_recipe_id;

-- 월드컵 한 판의 시간대·계절(KST 기준)·우승 요리 (started_at 과 결승 대결에서 계산)
CREATE VIEW v_worldcup_game AS
SELECT g.game_id, g.member_id, g.round_size, g.started_at, g.finished_at,
       CASE WHEN HOUR(g.started_at + INTERVAL 9 HOUR) BETWEEN 5 AND 10  THEN 'MORNING'
            WHEN HOUR(g.started_at + INTERVAL 9 HOUR) BETWEEN 11 AND 15 THEN 'LUNCH'
            WHEN HOUR(g.started_at + INTERVAL 9 HOUR) BETWEEN 16 AND 21 THEN 'DINNER'
            ELSE 'NIGHT' END AS time_slot,
       CASE WHEN MONTH(g.started_at + INTERVAL 9 HOUR) IN (3,4,5)   THEN 'SPRING'
            WHEN MONTH(g.started_at + INTERVAL 9 HOUR) IN (6,7,8)   THEN 'SUMMER'
            WHEN MONTH(g.started_at + INTERVAL 9 HOUR) IN (9,10,11) THEN 'FALL'
            ELSE 'WINTER' END AS season,
       f.winner_dish_id AS champion_dish_id
FROM worldcup_game g
LEFT JOIN worldcup_match f ON f.game_id = g.game_id AND f.round_no = 2;
