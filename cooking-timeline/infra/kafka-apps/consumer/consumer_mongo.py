import os
import re
import json
import time
from datetime import datetime
from urllib.parse import quote_plus
from dotenv import load_dotenv
from kafka import KafkaConsumer
from pymongo import MongoClient, ASCENDING, UpdateOne
from pymongo.errors import PyMongoError

load_dotenv(".env")

BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "192.168.0.223:9092").split(",")
GROUP_ID = os.getenv("KAFKA_GROUP_MONGO", "yorijori-mongo-group")
TOPIC_RECIPE = os.getenv("KAFKA_TOPIC_RECIPE", "recipe")
TOPIC_TREND = os.getenv("KAFKA_TOPIC_TREND", "trend")

MONGO_DB = os.getenv("MONGO_DB", "yorijori")
MONGO_REPLICA_SET = os.getenv("MONGO_REPLICA_SET", "rs-yorijori")
MONGO_AUTH_SOURCE = os.getenv("MONGO_AUTH_SOURCE", "admin")

STOPWORDS = {
    "소금", "굵은소금", "맛소금", "천일염", "꽃소금", "설탕", "황설탕", "흑설탕",
    "올리고당", "물엿", "조청", "꿀", "알룰로스", "매실청", "매실액",
    "물", "생수", "얼음", "쌀뜨물", "육수", "멸치육수", "코인육수", "다시마", "치킨스톡", "다시다",
    "참기름", "들기름", "식용유", "기름", "오일", "올리브오일", "올리브유",
    "간장", "진간장", "국간장", "양조간장", "맛간장", "고추장", "된장", "굴소스", "쯔유",
    "마요네즈", "케첩", "케찹", "연겨자", "식초", "레몬즙",
    "참치액", "참치액젓", "멸치액젓", "액젓", "까나리액젓", "새우젓",
    "맛술", "미림", "청주", "소주", "생강술",
    "마늘", "다진마늘", "다진 마늘", "간마늘", "통마늘", "생강", "생강가루", "생강청", "다진생강",
    "대파", "다진파", "다진대파", "다진 대파", "쪽파", "파", "양파", "청양고추", "홍고추", "청고추", "고추",
    "후추", "후춧가루", "후추가루", "통후추", "고춧가루", "고추가루", "통깨", "깨", "깨소금",
    "참깨", "검은깨", "들깨가루", "파슬리", "파슬리가루", "월계수잎",
    "밀가루", "박력분", "부침가루", "튀김가루", "전분", "전분가루", "감자전분", "찹쌀가루", "빵가루", "베이킹파우더",
    "김치국물", "버터", "무염버터",
}

DISH_NAMES = {
    "샐러드", "덮밥", "볶음밥", "김밥", "국수", "샌드위치", "파스타", "불고기", "장조림", "겉절이",
    "떡볶이", "토스트", "비빔밥", "카레", "장아찌", "미역국", "스테이크", "김치찌개", "피자", "잡채",
    "치킨", "수육", "부침개", "제육볶음", "솥밥", "무국", "스프", "두부조림", "오이무침", "어묵볶음",
    "케이크", "라떼", "두부찌개", "떡국", "멸치볶음", "콩나물국", "비빔국수", "김치볶음밥", "된장찌개", "주먹밥",
    "쿠키", "무생채", "계란찜", "갈비찜", "초밥", "김치찜", "우동", "감자조림", "순두부찌개", "닭볶음탕",
    "된장국", "주스", "전골", "깍두기", "소불고기", "콩나물무침", "짜장", "칼국수", "냉면", "감자전",
    "해장국", "김치볶음", "계란국", "강정", "무조림", "고추장찌개", "소고기무국", "소고기미역국", "피클", "파김치",
    "오징어볶음", "김치전", "야채볶음", "유부초밥", "부추무침", "청국장", "가지볶음", "스파게티", "계란볶음밥", "어묵탕",
    "물김치", "시금치무침", "동그랑땡", "계란말이", "수제비", "부추전", "보쌈", "스무디", "찜닭", "애호박전",
    "된장무침", "잔치국수", "무나물", "돈까스", "진미채볶음", "짬뽕", "애호박볶음", "두부김치", "감자볶음", "시금치나물",
    "떡갈비", "당근라페", "프렌치토스트", "감자채전", "감자채볶음", "감자샐러드", "오이냉국", "육전", "닭갈비", "미역줄기볶음",
    "강된장", "콩나물밥", "베이글", "부대찌개", "숙주볶음", "그라탕", "콘치즈", "리조또", "가지덮밥", "마파두부",
    "육개장", "배추된장국", "열무김치", "도토리묵무침", "배추전", "돼지갈비찜", "삼계탕", "두부구이", "감자탕", "가지무침",
    "떡만두국", "콩국수", "오이지무침", "깻잎김치", "팽이버섯전", "월남쌈", "오믈렛", "오뎅볶음", "갈치조림", "굴전",
    "오이소박이", "닭도리탕", "머핀", "동치미", "푸딩", "오므라이스", "닭곰탕", "핫도그", "스콘", "찹스테이크",
    "맛탕", "팬케이크", "탕수육", "연근조림", "감바스", "우엉조림", "곰탕", "무말랭이", "갈비탕", "샤브샤브",
    "족발", "김장김치", "쌀국수", "라볶이", "와플", "식혜", "함박스테이크", "타르트", "햄버거", "에이드",
    "꽃게탕", "약밥", "라자냐", "뇨끼", "타코", "닭강정", "머랭", "브리또", "통밀빵", "마카롱",
    "짜글이", "그래놀라", "시래기국",
}


def read_secret(name: str, default: str = "") -> str:
    path = f"/run/secrets/{name}"
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as sf:
            return sf.read().strip()
    return os.getenv(name.upper(), default)

def build_mongo_uri() -> str:
    if os.getenv("MONGO_URI"):
        return os.getenv("MONGO_URI")
    user = os.getenv("MONGO_USER", "yorijori_writer")
    pw = quote_plus(read_secret("mongo_writer_password"))
    hosts = os.getenv("MONGO_HOSTS", "mongo1:27017,mongo2:27017,mongo3:27017")
    return f"mongodb://{user}:{pw}@{hosts}/{MONGO_DB}?authSource={MONGO_AUTH_SOURCE}&replicaSet={MONGO_REPLICA_SET}"

def create_mongo_client() -> MongoClient:
    return MongoClient(
        build_mongo_uri(),
        serverSelectionTimeoutMS=5000,
        connectTimeoutMS=5000,
        socketTimeoutMS=20000,
        retryWrites=True,
        retryReads=True,
    )


def get_collections(client: MongoClient):
    db = client[MONGO_DB]
    return db["recipes"], db["youtube_trending"]


def ensure_indexes(recipes_col, trending_col):
    while True:
        try:
            recipes_col.create_index([("recipe_id", ASCENDING)], unique=True)
            trending_col.create_index([("fetched_at", ASCENDING), ("video_id", ASCENDING)], unique=True)
            return
        except PyMongoError as e:
            print(f"[MongoDB 인덱스 대기 - Primary 선출 중] {e}")
            time.sleep(2)


def run_with_failover_retry(fn, *args, **kwargs):
    global mongo_client, recipes_col, trending_col
    delay = 1.0
    while True:
        try:
            return fn(*args, **kwargs)
        except PyMongoError as e:
            print(f"[MongoDB 쓰기 재시도 - Primary 변경/연결 복구 중] {e}")
            time.sleep(delay)
            delay = min(delay * 1.5, 5.0)
            try:
                mongo_client.close()
            except Exception:
                pass
            mongo_client = create_mongo_client()
            recipes_col, trending_col = get_collections(mongo_client)


def load_trend_keywords() -> list[str]:
    pipeline = [
        {"$unwind": "$ingredients"},
        {"$match": {"ingredients.name": {"$type": "string"}}},  # is_seasoning 안 씀: 양념은 아래 STOPWORDS 로 뺌
        {"$group": {"_id": "$ingredients.name", "cnt": {"$sum": 1}}},
        {"$match": {"$expr": {"$gte": [{"$strLenCP": "$_id"}, 2]}}},
        {"$sort": {"cnt": -1}},
        {"$limit": 300}
    ]
    raw_ings = [doc["_id"] for doc in recipes_col.aggregate(pipeline)]
    filtered_ings = [x for x in raw_ings if x not in STOPWORDS]
    kw_list = sorted(set(filtered_ings) | DISH_NAMES)
    print(f"[트렌드 키워드 사전 로드 완료] 총 {len(kw_list)}개")
    return kw_list


def match_keyword(title: str, kw_list: list[str]):
    if not title:
        return None
    matches = []
    for kw in kw_list:
        pos = title.find(kw)
        if pos != -1:
            matches.append((len(kw), -pos, kw))
    if not matches:
        return None
    matches.sort(reverse=True)
    return matches[0][2]


DROP_FIELDS = {"reviews", "parser_version", "crawled_at", "parse_flags"}


def empty_to_none(val):
    return None if val == "" else val


def parse_iso_date(val):
    if not val:
        return None
    if isinstance(val, datetime):
        return val
    try:
        return datetime.fromisoformat(str(val))
    except ValueError:
        return None


def transform_recipe_v1_5(raw: dict) -> dict:
    cleaned = {k: v for k, v in raw.items() if k not in DROP_FIELDS}
    return {
        "recipe_id": int(cleaned["recipe_id"]),
        "url": cleaned.get("url", ""),
        "image_url": empty_to_none(cleaned.get("image_url")),  # 완성 사진 주소 (파일은 저장 안 함)
        "title": cleaned.get("title", ""),
        "intro": cleaned.get("intro", ""),
        "servings_text": empty_to_none(cleaned.get("servings_text")),
        "servings": cleaned.get("servings"),
        "cook_time_text": empty_to_none(cleaned.get("cook_time_text")),
        "cook_time_min": cleaned.get("cook_time_min"),
        "difficulty_text": empty_to_none(cleaned.get("difficulty_text")),
        "ingredients": [{k: v for k, v in g.items() if k != "is_seasoning"} if isinstance(g, dict) else g for g in (cleaned.get("ingredients") or [])],  # is_seasoning 은 저장 안 함
        "ingredients_ld": cleaned.get("ingredients_ld") or [],
        "steps": cleaned.get("steps") or [],
        "tags": cleaned.get("tags") or [],
        "registered_at": parse_iso_date(cleaned.get("registered_at")),
        "rating": cleaned.get("rating"),
        "review_count": cleaned.get("review_count"),
        "views": int(cleaned.get("views") or 0),
        "category": empty_to_none(cleaned.get("category") or cleaned.get("recipe_category")),
        "trending_history": cleaned.get("trending_history") if isinstance(cleaned.get("trending_history"), list) else [],
    }


def _bulk_write_recipes(ops: list[UpdateOne]):
    return recipes_col.bulk_write(ops, ordered=False)


def flush_recipes_batch(batch: list[dict]):
    if not batch:
        return
    ops = []
    for raw in batch:
        if "recipe_id" not in raw:
            continue
        doc = transform_recipe_v1_5(raw)
        update_fields = {k: v for k, v in doc.items() if k != "trending_history" and not (k == "image_url" and v is None)}  # 사진 주소가 안 오면 기존 값을 그대로 둠
        ops.append(
            UpdateOne(
                {"recipe_id": doc["recipe_id"]},
                {
                    "$set": update_fields,
                    "$setOnInsert": {"trending_history": doc["trending_history"]},
                },
                upsert=True,
            )
        )
    if ops:
        res = run_with_failover_retry(_bulk_write_recipes, ops)
        print(f"[MongoDB recipes] 처리={len(ops)}건 | 신규={res.upserted_count}건, 갱신={res.modified_count}건")


def _upsert_trend_and_link(fetched_at, video_id, raw: dict, kw_list: list[str]):
    # 1) youtube_trending 원본 저장
    trending_col.update_one(
        {"fetched_at": fetched_at, "video_id": video_id},
        {"$set": raw},
        upsert=True,
    )

    # 2) recipes.trending_history 실시간 매핑 (최신 30개 유지)
    title = raw.get("title", "")
    kw = match_keyword(title, kw_list)
    if not kw:
        return None, 0

    entry = {
        "date": raw.get("date"),
        "keyword": kw,
        "rank": raw.get("rank"),
        "video_id": video_id,
        "title": title,
        "view_count": raw.get("view_count"),
        "views_per_day": raw.get("views_per_day"),
    }

    top_recipes = list(
        recipes_col.find(
            {"title": {"$regex": re.escape(kw)}},
            {"_id": 1}
        ).sort("views", -1).limit(5)
    )
    if not top_recipes:
        return kw, 0

    rids = [r["_id"] for r in top_recipes]
    # 1) 같은 video_id 기존 이력 제거
    recipes_col.update_many(
        {"_id": {"$in": rids}},
        {"$pull": {"trending_history": {"video_id": video_id}}}
    )
    # 2) 최신 1건만 추가 (배열 최대 30개 유지)
    recipes_col.update_many(
        {"_id": {"$in": rids}},
        {"$push": {"trending_history": {"$each": [entry], "$slice": -30}}}
    )
    return kw, len(rids)


def handle_trend(raw: dict, kw_list: list[str]):
    fetched_at = raw.get("fetched_at")
    video_id = raw.get("video_id")
    if not fetched_at or not video_id:
        return
    if "url" not in raw:
        raw["url"] = f"https://www.youtube.com/watch?v={video_id}"
    kw, linked = run_with_failover_retry(_upsert_trend_and_link, fetched_at, video_id, raw, kw_list)
    print(f"[MongoDB trend] video_id={video_id} | rank={raw.get('rank')} | keyword={kw} | 연결={linked}건")


mongo_client = create_mongo_client()
recipes_col, trending_col = get_collections(mongo_client)

if __name__ == "__main__":
    ensure_indexes(recipes_col, trending_col)
    trend_keywords = run_with_failover_retry(load_trend_keywords)

    consumer = KafkaConsumer(
    TOPIC_RECIPE,
    TOPIC_TREND,
    bootstrap_servers=BOOTSTRAP_SERVERS,
    group_id=GROUP_ID,
    auto_offset_reset="earliest",
    enable_auto_commit=False,
    max_poll_records=50,
    max_poll_interval_ms=600000,
    session_timeout_ms=45000,
    heartbeat_interval_ms=10000,
    value_deserializer=lambda m: json.loads(m.decode("utf-8")),
    )
    print(f"=== MongoDB Consumer 시작 (group={GROUP_ID}, replicaSet={MONGO_REPLICA_SET}) ===")
    try:
        while True:
            records = consumer.poll(timeout_ms=1000)
            if not records:
                continue
            recipe_batch = []
            for tp, msgs in records.items():
                for msg in msgs:
                    if msg.topic == TOPIC_RECIPE:
                        recipe_batch.append(msg.value)
                    elif msg.topic == TOPIC_TREND:
                        handle_trend(msg.value, trend_keywords)
            flush_recipes_batch(recipe_batch)
            consumer.commit()
    except KeyboardInterrupt:
        print("MongoDB Consumer 종료")
    finally:
        consumer.close()
        mongo_client.close()
