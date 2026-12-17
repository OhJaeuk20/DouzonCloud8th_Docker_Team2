-- 대표 사진(image_url) 칸 추가. DB 담당자가 yorijori DB에 한 번 실행한다. (schema_mariadb_v7.sql 에는 아직 없음)
-- 재욱 피드백(12-15): 목록·검색·문장 추천·상세 4곳 모두 image_url이 null. recipe_step.image_url(varchar(500))과
-- 같은 길이로 맞춤. 값은 백엔드가 크롤러의 reparsed-with-images.jsonl에서 recipe_id 기준으로 한 번만 채운다
-- (Mongo/ES 동기화를 기다리지 않음, 사진 파일을 서버에 저장하지는 않고 원본 사이트의 URL만 저장).

ALTER TABLE recipe ADD COLUMN image_url VARCHAR(500) NULL COMMENT '대표 사진 URL (원본 사이트)' AFTER title;
