import os
import glob
import json
import time
from dotenv import load_dotenv
from kafka import KafkaProducer

load_dotenv()

BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "192.168.0.223:9092").split(",")
TOPIC_RECIPE = os.getenv("KAFKA_TOPIC_RECIPE", "recipe")
TOPIC_TREND = os.getenv("KAFKA_TOPIC_TREND", "trend")

WATCH_RECIPE_DIR = os.getenv(
    "WATCH_RECIPE_DIR",
    "/home/kevin/Project/cooking-timeline/recipe-crawler/data/out"
)
WATCH_TREND_FILE = os.getenv(
    "WATCH_TREND_FILE",
    "/home/kevin/Project/cooking-timeline/youtube-collector/data/trending-history.jsonl"
)
STATE_FILE = os.getenv("STATE_FILE", "/home/kevin/Project_producer/producer_state.json")

producer = KafkaProducer(
    bootstrap_servers=BOOTSTRAP_SERVERS,
    key_serializer=lambda k: str(k).encode("utf-8") if k is not None else None,
    value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"),
    acks="all",
    retries=5,
    linger_ms=10,
    batch_size=65536
)

def load_state() -> dict:
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                data.setdefault("files", {})
                data.setdefault("trend_offset", 0)
                return data
        except (json.JSONDecodeError, OSError):
            pass
    return {"files": {}, "trend_offset": 0}

def save_state(state: dict):
    tmp_path = STATE_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, STATE_FILE)

def process_recipe_files(state: dict) -> bool:
    changed = False
    pattern = os.path.join(WATCH_RECIPE_DIR, "recipes-*.jsonl")
    jsonl_files = sorted(glob.glob(pattern))

    for filepath in jsonl_files:
        try:
            file_size = os.path.getsize(filepath)
        except OSError:
            continue

        offset = state["files"].get(filepath, 0)
        if file_size < offset:
            offset = 0
        if file_size == offset:
            continue

        with open(filepath, "r", encoding="utf-8") as f:
            f.seek(offset)
            sent_count = 0

            while True:
                line = f.readline()
                if not line or not line.endswith("\n"):
                    break

                raw_str = line.strip()
                if raw_str:
                    try:
                        data = json.loads(raw_str)
                        rid = data.get("recipe_id")
                        if rid is not None:
                            producer.send(TOPIC_RECIPE, key=rid, value=data)
                            sent_count += 1
                    except json.JSONDecodeError as e:
                        print(f"[경고] recipe JSON 파싱 건너뜀 ({os.path.basename(filepath)}): {e}")

                offset = f.tell()

            if sent_count > 0:
                producer.flush()
                state["files"][filepath] = offset
                changed = True
                print(
                    f"[RECIPE 발행] {os.path.basename(filepath)} -> "
                    f"{sent_count:,}건 전송 완료 (누적 offset={offset:,} bytes)"
                )
    return changed

def process_trend_file(state: dict) -> bool:
    if not WATCH_TREND_FILE or not os.path.exists(WATCH_TREND_FILE):
        return False

    try:
        file_size = os.path.getsize(WATCH_TREND_FILE)
    except OSError:
        return False

    offset = state.get("trend_offset", 0)
    if file_size < offset:
        offset = 0  # 파일이 새로 초기화된 경우 처음부터 다시 읽음
    if file_size == offset:
        return False

    with open(WATCH_TREND_FILE, "r", encoding="utf-8") as f:
        f.seek(offset)
        sent_count = 0

        while True:
            line = f.readline()
            if not line or not line.endswith("\n"):
                break

            raw_str = line.strip()
            if raw_str:
                try:
                    data = json.loads(raw_str)
                    fetched_at = data.get("fetched_at")
                    producer.send(TOPIC_TREND, key=fetched_at, value=data)
                    sent_count += 1
                except json.JSONDecodeError as e:
                    print(f"[경고] trend JSONL 파싱 건너뜀: {e}")

            offset = f.tell()

        if sent_count > 0:
            producer.flush()
            state["trend_offset"] = offset
            print(
                f"[TREND 발행] trending-history.jsonl -> "
                f"{sent_count:,}건 전송 완료 (누적 offset={offset:,} bytes)"
            )
            return True
    return False

if __name__ == "__main__":
    print("=== 실시간 데이터 감시 Producer 시작 ===")
    print(f" - 레시피 감시 폴더 : {WATCH_RECIPE_DIR}")
    print(f" - 트렌드 감시 파일 : {WATCH_TREND_FILE}")
    print(f" - 상태 체크포인트  : {STATE_FILE}")

    state = load_state()
    try:
        while True:
            recipe_updated = process_recipe_files(state)
            trend_updated = process_trend_file(state)
            if recipe_updated or trend_updated:
                save_state(state)
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n감시 Producer 종료 중...")
    finally:
        save_state(state)
        producer.flush()
        producer.close()
