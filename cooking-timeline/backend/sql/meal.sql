-- 조리 기록(만들었어요 + 별점). DB 담당자가 yorijori DB에 한 번 실행한다. (schema_mariadb_v7.sql 에는 아직 없음)
-- 타임라인 번호: DB의 timeline 표는 BIGINT 일련번호지만 API의 타임라인은 Redis에 두는 UUID라서 따로 문자열로 남긴다.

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

CREATE TABLE meal_recipe (
  meal_id   BIGINT UNSIGNED NOT NULL COMMENT '조리 기록 번호',
  recipe_id INT UNSIGNED NOT NULL COMMENT '만든 레시피',
  stars     TINYINT UNSIGNED NULL COMMENT '별점 1~5. 남기지 않았으면 NULL',
  memo      VARCHAR(200) NULL COMMENT '한 줄 메모',
  PRIMARY KEY (meal_id, recipe_id),
  KEY ix_mr_recipe (recipe_id),
  CONSTRAINT fk_mr_meal   FOREIGN KEY (meal_id)   REFERENCES meal(meal_id) ON DELETE CASCADE,
  CONSTRAINT fk_mr_recipe FOREIGN KEY (recipe_id) REFERENCES recipe(recipe_id),
  CONSTRAINT ck_mr_stars  CHECK (stars IS NULL OR stars BETWEEN 1 AND 5)
) ENGINE=InnoDB COMMENT='조리 기록에 담긴 레시피와 별점';
