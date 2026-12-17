-- 요리조리 기능별 예시 쿼리 (schema_mariadb_v7.sql + load_data_v7.sql 실행 뒤 사용)  -- v7(표 15개)용
-- 아래 예시는 시험용 회원 1명(tester)을 넣고 실행한다. 비밀번호 해시는 예시 문자열(보안상 생략).
USE yorijori;

-- [준비] 시험용 회원과 보유 재료 (별칭 "진마늘"로 입력해도 표준 재료로 찾는다)
INSERT INTO member (login_id, password_hash, nickname, burner_count) VALUES ('tester', '(보안상 생략)', '테스터', 2);
SET @m := LAST_INSERT_ID();
INSERT IGNORE INTO member_ingredient (member_id, ingredient_id)
SELECT @m, COALESCE(i.ingredient_id, a.ingredient_id)
FROM (SELECT '김치' w UNION ALL SELECT '돼지고기' UNION ALL SELECT '두부' UNION ALL SELECT '대파' UNION ALL SELECT '양파'
      UNION ALL SELECT '달걀' UNION ALL SELECT '진마늘' UNION ALL SELECT '오이') x
LEFT JOIN ingredient i ON i.name = x.w
LEFT JOIN ingredient_alias a ON a.alias = x.w
WHERE COALESCE(i.ingredient_id, a.ingredient_id) IS NOT NULL;

-- Q1. 부족 재료 안내: 이 레시피를 하려면 내가 더 사야 하는 재료 (양념은 뒤로)
SET @r := (SELECT rep_recipe_id FROM v_dish WHERE name = '김치찌개');
SELECT r.title, i.name AS 부족_재료, i.is_seasoning AS 양념여부, MIN(ri.amount_text) AS 분량
FROM recipe r
JOIN recipe_ingredient ri ON ri.recipe_id = r.recipe_id
JOIN ingredient i ON i.ingredient_id = ri.ingredient_id
LEFT JOIN member_ingredient mi ON mi.ingredient_id = ri.ingredient_id AND mi.member_id = @m
WHERE r.recipe_id = @r AND mi.member_id IS NULL
GROUP BY r.title, i.ingredient_id, i.name, i.is_seasoning
ORDER BY i.is_seasoning, i.name;

-- Q2. 내 재료로 만들기 쉬운 요리: 양념을 뺀 재료 중 부족한 개수가 적은 순 (서비스 제외 레시피는 is_active = 1 조건으로 뺀다)
SELECT r.recipe_id, r.title,
       COUNT(DISTINCT ri.ingredient_id) AS 필요_재료수,
       COUNT(DISTINCT CASE WHEN mi.member_id IS NULL THEN ri.ingredient_id END) AS 부족_재료수
FROM recipe r
JOIN recipe_ingredient ri ON ri.recipe_id = r.recipe_id
JOIN ingredient i ON i.ingredient_id = ri.ingredient_id AND i.is_seasoning = 0
LEFT JOIN member_ingredient mi ON mi.ingredient_id = ri.ingredient_id AND mi.member_id = @m
WHERE r.is_active = 1
GROUP BY r.recipe_id, r.title
HAVING 필요_재료수 >= 2
ORDER BY 부족_재료수, r.views DESC
LIMIT 10;

-- Q3. 병렬 타임라인 입력: 고른 요리들의 단계(손작업 초, 방치 초, 조리 기구). 스케줄러가 이 결과로 순서를 짠다.
SELECT s.recipe_id, s.step_no, a.name AS 동작, a.appliance AS 기구, s.active_sec, s.passive_sec, s.time_source,
       LEFT(s.description, 40) AS 설명
FROM recipe_step s JOIN cook_action a ON a.action_id = s.action_id
WHERE s.recipe_id IN (@r, (SELECT rep_recipe_id FROM v_dish WHERE name = '계란말이'),
                          (SELECT rep_recipe_id FROM v_dish WHERE name = '오이무침'))
ORDER BY s.recipe_id, s.step_no;

-- Q4. 레시피별 시간 합계(뷰): 방치 시간이 길수록 다른 요리를 끼우기 좋다
SELECT r.title, t.step_count, t.active_sec, t.passive_sec, t.total_sec, t.uses_burner, r.cook_time_min
FROM v_recipe_time t JOIN recipe r USING (recipe_id)
ORDER BY t.passive_sec DESC LIMIT 5;

-- Q5. 타임라인 기록 저장과 단축 시간 조회
INSERT INTO timeline (member_id, burner_count, sequential_sec, parallel_sec) VALUES (@m, 2, 1860, 1140);
SET @t := LAST_INSERT_ID();
INSERT INTO timeline_recipe (timeline_id, recipe_id, sort_order) VALUES (@t, @r, 1);
SELECT tl.timeline_id, tl.sequential_sec - tl.parallel_sec AS 단축_초, GROUP_CONCAT(r.title ORDER BY tr.sort_order SEPARATOR ' + ') AS 요리
FROM timeline tl JOIN timeline_recipe tr USING (timeline_id) JOIN recipe r USING (recipe_id)
WHERE tl.member_id = @m GROUP BY tl.timeline_id;

-- Q6. 요리 월드컵(요리 단위): 한 판 기록 후 시간대·계절별 우승 요리 집계
INSERT INTO worldcup_game (member_id, round_size, started_at, finished_at) VALUES (@m, 4, '2026-12-09 10:30:00', '2026-12-09 10:32:00');
SET @g := LAST_INSERT_ID();
INSERT INTO worldcup_match (game_id, round_no, match_no, winner_dish_id, loser_dish_id)
SELECT @g, 4, 1, (SELECT dish_id FROM dish WHERE name='김치찌개'), (SELECT dish_id FROM dish WHERE name='된장찌개');
INSERT INTO worldcup_match (game_id, round_no, match_no, winner_dish_id, loser_dish_id)
SELECT @g, 4, 2, (SELECT dish_id FROM dish WHERE name='카레'), (SELECT dish_id FROM dish WHERE name='파스타');
INSERT INTO worldcup_match (game_id, round_no, match_no, winner_dish_id, loser_dish_id)
SELECT @g, 2, 1, (SELECT dish_id FROM dish WHERE name='김치찌개'), (SELECT dish_id FROM dish WHERE name='카레');
SELECT g.season, g.time_slot, d.name AS 우승_요리, COUNT(*) AS 우승_횟수
FROM v_worldcup_game g JOIN dish d ON d.dish_id = g.champion_dish_id
GROUP BY g.season, g.time_slot, d.name ORDER BY 우승_횟수 DESC;

-- Q6-2. 같은 요리의 레시피가 여러 개일 때: 요리별 레시피 수와 대표 레시피, 그 요리의 레시피 목록
SELECT v.name, v.recipe_count, r.title AS 대표_레시피 FROM v_dish v JOIN recipe r ON r.recipe_id = v.rep_recipe_id
ORDER BY v.recipe_count DESC LIMIT 5;
SELECT r.recipe_id, r.title, r.views FROM recipe r JOIN dish d USING (dish_id)
WHERE d.name = '김치찌개' ORDER BY r.views DESC;

-- Q7. 분류별 레시피 수 (v2 원문에 분류가 없는 동안은 결과가 비어 있다)
SELECT category_name, COUNT(*) AS 레시피수 FROM recipe_category GROUP BY category_name ORDER BY 레시피수 DESC;

-- Q8. 사이트 재료 번호(material_id)로 묶인 재료: 같은 재료인데 레시피마다 다르게 적힌 이름들
SELECT i.name AS 재료, GROUP_CONCAT(DISTINCT ri.material_id) AS 사이트_재료번호, GROUP_CONCAT(DISTINCT ri.raw_name SEPARATOR ', ') AS 원문_이름들
FROM recipe_ingredient ri JOIN ingredient i USING (ingredient_id)
GROUP BY i.ingredient_id, i.name HAVING COUNT(DISTINCT ri.raw_name) > 1 ORDER BY COUNT(DISTINCT ri.raw_name) DESC LIMIT 10;
