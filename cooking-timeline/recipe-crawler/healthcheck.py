"""컨테이너 헬스체크: 최근 5분 안에 수집기가 움직인 흔적(heartbeat)이 있으면 정상."""
import os
import sqlite3
import sys
import time

path = os.path.join(os.environ.get("DATA_DIR", "/data"), "state.db")
try:
    row = sqlite3.connect(path, timeout=5).execute("SELECT v FROM kv WHERE k='heartbeat'").fetchone()
    sys.exit(0 if row and time.time() - int(row[0]) < 300 else 1)
except Exception:
    sys.exit(1)
