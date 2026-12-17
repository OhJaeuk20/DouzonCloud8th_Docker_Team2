# 요리조리 대시보드에 MariaDB 구역과 컨테이너 재시작 패널을 넣는다 (2026-12-09)
# 사용: python scripts/07-add-mariadb-panels.py   (yorijori-monitoring 폴더에서)
# 여러 번 실행해도 같은 결과가 나오도록, id 100 이상 패널은 지우고 다시 만든다.
import json

PATH = "server/grafana/dashboards/yorijori-overview.json"
PROM = {"type": "prometheus", "uid": "prometheus"}
LOKI = {"type": "loki", "uid": "loki"}

d = json.load(open(PATH, encoding="utf-8"))
old = [p for p in d["panels"] if p["id"] < 100]
top = [p for p in old if p["id"] <= 13]      # 서버·컨테이너 수치 (y 0~34)
logs = [p for p in old if p["id"] >= 14]     # 로그 패널 (원래 y 35 부터)
ORIG_LOG_Y = {14: 35, 15: 45, 16: 45, 17: 54}


def stat(id, title, x, w, y, targets, mappings=None, steps=None, unit="none", desc=""):
    return {
        "id": id, "type": "stat", "title": title, "description": desc,
        "gridPos": {"x": x, "y": y, "w": w, "h": 4}, "datasource": PROM,
        "fieldConfig": {"defaults": {
            "unit": unit, "mappings": mappings or [],
            "color": {"mode": "thresholds"},
            "thresholds": {"mode": "absolute", "steps": steps or [{"color": "green", "value": None}]},
        }, "overrides": []},
        "options": {"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "background",
                    "graphMode": "none", "textMode": "value_and_name", "orientation": "horizontal"},
        "targets": targets,
    }


def ts(id, title, x, w, y, targets, unit="none", h=8, desc=""):
    return {
        "id": id, "type": "timeseries", "title": title, "description": desc,
        "gridPos": {"x": x, "y": y, "w": w, "h": h}, "datasource": PROM,
        "fieldConfig": {"defaults": {"unit": unit, "min": 0, "custom": {"lineWidth": 1, "fillOpacity": 0}}, "overrides": []},
        "options": {"legend": {"displayMode": "table", "placement": "bottom", "calcs": ["lastNotNull", "max"]},
                    "tooltip": {"mode": "multi", "sort": "desc"}},
        "targets": targets,
    }


def logp(id, title, x, w, y, expr, h=9):
    return {
        "id": id, "type": "logs", "title": title,
        "gridPos": {"x": x, "y": y, "w": w, "h": h}, "datasource": LOKI,
        "options": {"showTime": True, "showLabels": False, "wrapLogMessage": True,
                    "sortOrder": "Descending", "enableLogDetails": True, "dedupStrategy": "none"},
        "targets": [{"refId": "A", "expr": expr, "maxLines": 300}],
    }


def row(id, title, y):
    return {"id": id, "type": "row", "title": title, "collapsed": False,
            "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}, "panels": []}


def t(expr, legend, ref="A", instant=False):
    x = {"refId": ref, "expr": expr, "legendFormat": legend}
    if instant:
        x["instant"] = True
    return x


def vmap(pairs):
    return [{"type": "value", "options": {str(v): {"text": text, "color": color, "index": i}
                                          for i, (v, text, color) in enumerate(pairs)}}]


new = []
y = 35
# ── 컨테이너 재시작 ──
new.append({
    "id": 100, "type": "bargauge", "title": "컨테이너 재시작 횟수 (최근 1시간, 0번은 표시 안 함)",
    "description": "컨테이너 시작 시각이 바뀐 횟수. 3번 이상 반복되면 '컨테이너재시작반복' 알림이 간다.",
    "gridPos": {"x": 0, "y": y, "w": 24, "h": 5}, "datasource": PROM,
    "fieldConfig": {"defaults": {"unit": "none", "min": 0, "noValue": "재시작 없음", "color": {"mode": "thresholds"},
                                 "thresholds": {"mode": "absolute", "steps": [
                                     {"color": "green", "value": None}, {"color": "yellow", "value": 1}, {"color": "red", "value": 3}]}},
                    "overrides": []},
    "options": {"orientation": "horizontal", "displayMode": "basic", "reduceOptions": {"calcs": ["lastNotNull"]}},
    "targets": [t('sort_desc(changes(container_start_time_seconds{name!="", instance=~"$host"}[1h]) > 0)',
                  "{{instance}} / {{name}}", instant=True)],
})
y += 5

# ── MariaDB ──
new.append(row(110, "MariaDB (worker4 mariadb1, worker5 mariadb2, 앞단 worker2 MaxScale)", y))
y += 1
new.append(stat(111, "DB 상태", 0, 6, y, [t('mysql_up{job="mariadb"}', "{{instance}}", instant=True)],
                mappings=vmap([(1, "정상", "green"), (0, "다운", "red")]),
                desc="Alloy 가 DB 에 접속해 수치를 읽어 오면 정상(1), 접속이 안 되면 다운(0)."))
new.append(stat(112, "역할 (누가 Master 인가)", 6, 6, y,
                [t('mysql_global_variables_read_only{job="mariadb"}', "{{instance}}", instant=True)],
                mappings=vmap([(0, "Master (쓰기)", "blue"), (1, "Slave (읽기 전용)", "purple")]),
                desc="read_only 값으로 구분한다. 0 이면 쓰기 가능한 Master, 1 이면 읽기 전용 Slave."))
new.append(stat(113, "복제 스레드 (Slave 쪽)", 12, 6, y,
                [t('mysql_slave_status_slave_io_running{job="mariadb"}', "{{instance}} IO (받아 오기)", "A", True),
                 t('mysql_slave_status_slave_sql_running{job="mariadb"}', "{{instance}} SQL (적용하기)", "B", True)],
                mappings=vmap([(1, "동작", "green"), (0, "멈춤", "red")]),
                desc="Slave 가 Master 의 변경을 받아 오는 IO 스레드와, 받은 것을 적용하는 SQL 스레드. Master 서버에는 값이 없다."))
new.append(stat(114, "복제 지연", 18, 6, y,
                [t('mysql_slave_status_seconds_behind_master{job="mariadb"}', "{{instance}}", instant=True)],
                unit="s", steps=[{"color": "green", "value": None}, {"color": "yellow", "value": 10}, {"color": "red", "value": 30}],
                desc="Slave 가 Master 보다 몇 초 뒤처져 있는지. 30초를 2분 넘게 넘으면 알림."))
y += 4
new.append(ts(115, "DB 접속 수 (한도 max_connections 함께 표시)", 0, 8, y,
              [t('mysql_global_status_threads_connected{job="mariadb"}', "{{instance}} 접속 수", "A"),
               t('mysql_global_variables_max_connections{job="mariadb"}', "{{instance}} 한도", "B")]))
new.append(ts(116, "초당 쿼리 수", 8, 8, y,
              [t('rate(mysql_global_status_questions{job="mariadb"}[2m])', "{{instance}}")], unit="reqps"))
new.append(ts(117, "느린 쿼리 (1초 넘게 걸린 쿼리, 5분당 건수)", 16, 8, y,
              [t('increase(mysql_global_status_slow_queries{job="mariadb"}[5m])', "{{instance}}")]))
y += 8
new.append(ts(118, "복제 지연 추이", 0, 12, y,
              [t('mysql_slave_status_seconds_behind_master{job="mariadb"}', "{{instance}}")], unit="s", h=7))
new.append({
    "id": 119, "type": "state-timeline", "title": "역할 변화 (파랑 = Master, 보라 = Slave)",
    "gridPos": {"x": 12, "y": y, "w": 12, "h": 7}, "datasource": PROM,
    "fieldConfig": {"defaults": {"color": {"mode": "thresholds"},
                                 "mappings": vmap([(0, "Master", "blue"), (1, "Slave", "purple")]),
                                 "thresholds": {"mode": "absolute", "steps": [{"color": "blue", "value": None}, {"color": "purple", "value": 1}]},
                                 "custom": {"fillOpacity": 80, "lineWidth": 0}}, "overrides": []},
    "options": {"showValue": "never", "mergeValues": True, "rowHeight": 0.8,
                "legend": {"showLegend": False}, "tooltip": {"mode": "single"}},
    "targets": [t('mysql_global_variables_read_only{job="mariadb"}', "{{instance}}")],
})
y += 7
new.append(logp(120, "MaxScale 로그 (Master 변경, 승격, 서버 상태 변화)", 0, 12, y, '{job="maxscale-log"}'))
new.append(logp(121, "MariaDB 느린 쿼리 로그", 12, 12, y,
                '{job="mariadb-slow"} | line_format "[{{.host}}] {{__line__}}"'))
y += 9

# ── 로그 패널을 아래로 내린다 ──
new.append(row(130, "로그", y))
y += 1
shift = y - 35
for p in logs:
    p["gridPos"]["y"] = ORIG_LOG_Y[p["id"]] + shift

d["panels"] = top + new + logs
d["version"] = d.get("version", 1) + 1
with open(PATH, "w", encoding="utf-8", newline="\n") as f:
    json.dump(d, f, ensure_ascii=False, indent=1)
    f.write("\n")
print("panels:", len(d["panels"]), "version:", d["version"])
