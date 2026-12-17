-- normalize_v2.py 가 만든 CSV(data/normalized_v2/*.csv)를 MariaDB에 넣는다. schema_mariadb_v7.sql 을 먼저 실행할 것.
-- 실행(CSV가 있는 폴더에서):  mariadb --local-infile=1 -u <사용자> -p yorijori < ../../sql/load_data_v7.sql
-- (비밀번호는 보안상 생략)
SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;
LOAD DATA LOCAL INFILE 'dish.csv' REPLACE INTO TABLE dish CHARACTER SET utf8mb4
  FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '' LINES TERMINATED BY '\n' IGNORE 1 LINES
  (dish_id,name,rep_recipe_id);
LOAD DATA LOCAL INFILE 'recipe.csv' REPLACE INTO TABLE recipe CHARACTER SET utf8mb4
  FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '' LINES TERMINATED BY '\n' IGNORE 1 LINES
  (recipe_id,dish_id,title,intro,servings,cook_time_min,difficulty,views,registered_at,crawled_at,parser_version,is_active);
LOAD DATA LOCAL INFILE 'recipe_category.csv' REPLACE INTO TABLE recipe_category CHARACTER SET utf8mb4
  FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '' LINES TERMINATED BY '\n' IGNORE 1 LINES
  (recipe_id,category_name);
LOAD DATA LOCAL INFILE 'ingredient.csv' REPLACE INTO TABLE ingredient CHARACTER SET utf8mb4
  FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '' LINES TERMINATED BY '\n' IGNORE 1 LINES
  (ingredient_id,name,is_seasoning);
LOAD DATA LOCAL INFILE 'ingredient_alias.csv' REPLACE INTO TABLE ingredient_alias CHARACTER SET utf8mb4
  FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '' LINES TERMINATED BY '\n' IGNORE 1 LINES
  (alias,ingredient_id);
LOAD DATA LOCAL INFILE 'recipe_ingredient.csv' REPLACE INTO TABLE recipe_ingredient CHARACTER SET utf8mb4
  FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '' LINES TERMINATED BY '\n' IGNORE 1 LINES
  (recipe_id,seq,ingredient_id,material_id,group_name,raw_name,amount_text,amount_value,unit,note,is_seasoning);
LOAD DATA LOCAL INFILE 'cook_action.csv' REPLACE INTO TABLE cook_action CHARACTER SET utf8mb4
  FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '' LINES TERMINATED BY '\n' IGNORE 1 LINES
  (action_id,name,appliance,is_passive,default_active_sec,default_passive_sec);
LOAD DATA LOCAL INFILE 'recipe_step.csv' REPLACE INTO TABLE recipe_step CHARACTER SET utf8mb4
  FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '' LINES TERMINATED BY '\n' IGNORE 1 LINES
  (recipe_id,step_no,description,image_url,action_id,active_sec,passive_sec,time_source);
SET FOREIGN_KEY_CHECKS = 1;
SELECT 'dish' t, COUNT(*) n FROM dish UNION ALL SELECT 'recipe', COUNT(*) FROM recipe UNION ALL SELECT 'recipe_category', COUNT(*) FROM recipe_category UNION ALL SELECT 'ingredient', COUNT(*) FROM ingredient
UNION ALL SELECT 'ingredient_alias', COUNT(*) FROM ingredient_alias UNION ALL SELECT 'recipe_ingredient', COUNT(*) FROM recipe_ingredient
UNION ALL SELECT 'cook_action', COUNT(*) FROM cook_action UNION ALL SELECT 'recipe_step', COUNT(*) FROM recipe_step;
