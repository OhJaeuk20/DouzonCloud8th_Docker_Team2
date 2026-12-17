# -*- coding: utf-8 -*-
"""
테스트 대시보드(yorijori-test) JSON 을 만든다. 기존 yorijori-overview 는 읽기만 하고 건드리지 않는다.

사용법:
  python 08-make-test-dashboard.py <기존 yorijori-overview.json> <출력 yorijori-test.json>

구성:
  첫 화면(스크롤 없음, 20칸): 서버 수 / 컨테이너 수 / 현재 알림 / CPU·메모리·디스크 / MariaDB 상태 / 재시작 / CPU·메모리 추이
  접힌 구역: 서버 상세, 컨테이너 상세(상위 N개), MariaDB 상세, 로그
"""
import copy
import json
import sys

src_path, out_path = sys.argv[1], sys.argv[2]
UID = sys.argv[3] if len(sys.argv) > 3 else "yorijori-test"
TITLE = sys.argv[4] if len(sys.argv) > 4 else "요리조리 테스트 (한 화면 요약)"
BOLD_AT = int(sys.argv[5]) if len(sys.argv) > 5 else 70   # 추이 그래프에서 이 값(%)을 넘긴 선만 굵게
old = json.load(open(src_path, encoding="utf-8"))
OLD = {p["id"]: p for p in old["panels"]}

PROM = {"type": "prometheus", "uid": "prometheus"}
PC1 = "manager1|worker1|worker2|worker3|harbormanager"
PC2 = "manager2|worker4|worker5|worker6"

_id = [0]


def nid():
    _id[0] += 1
    return _id[0]


def pos(x, y, w, h):
    return {"x": x, "y": y, "w": w, "h": h}


def steps(*pairs):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for c, v in pairs]}


PCT = steps(("green", None), ("yellow", 80), ("red", 90))

ONLY_THIS = [{
    "title": "이 서버만 보기",
    "url": "/d/" + UID + "?var-host=${__field.labels.instance}&${__url_time_range}",
}]


X = 'container_start_time_seconds{name!="", instance=~"$host"}'
RESTARTS = ('(sum by (instance, name) (changes(%s[1h])) + (count by (instance, name) '
            '(count_values by (instance, name) ("start", last_over_time(%s[1h]))) - 1)) > 0' % (X, X))
ROLES = [("manager1", "프론트 HAProxy"), ("manager2", "프론트 HAProxy"), ("worker2", "백엔드·MaxScale"),
         ("worker3", "모니터링"), ("worker4", "MariaDB·MongoDB"), ("worker5", "MariaDB"),
         ("harbormanager", "Harbor")]


def stat(title, desc, expr, gp, thresholds, unit="none", legend="", instant=True, graph="none",
         text="auto", mappings=None, novalue=None):
    d = {"unit": unit, "color": {"mode": "thresholds"}, "thresholds": thresholds}
    if mappings:
        d["mappings"] = mappings
    if novalue:
        d["noValue"] = novalue
    return {
        "id": nid(), "type": "stat", "title": title, "description": desc, "gridPos": gp, "datasource": PROM,
        "fieldConfig": {"defaults": d, "overrides": []},
        "options": {"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "background",
                    "graphMode": graph, "textMode": text, "orientation": "horizontal"},
        "targets": [{"refId": "A", "expr": expr, "legendFormat": legend, "instant": instant}],
    }


def bars(title, desc, expr, gp, thresholds=PCT, unit="percent", mx=100, novalue=None, links=None):
    d = {"unit": unit, "min": 0, "decimals": 1, "thresholds": thresholds, "color": {"mode": "thresholds"}}
    if mx is not None:
        d["max"] = mx
    if novalue:
        d["noValue"] = novalue
    if links:
        d["links"] = links
    return {
        "id": nid(), "type": "bargauge", "title": title, "description": desc, "gridPos": gp, "datasource": PROM,
        "fieldConfig": {"defaults": d, "overrides": []},
        "options": {"orientation": "horizontal", "displayMode": "gradient", "valueMode": "color",
                    "reduceOptions": {"calcs": ["lastNotNull"]}},
        "targets": [{"refId": "A", "expr": expr, "legendFormat": "{{instance}}", "instant": True}],
    }


def lines(title, desc, targets, gp, unit="percent", mn=0, mx=None, legend_table=False, thresholds=None,
          bold_at=None, roles=False):
    d = {"unit": unit, "custom": {"lineWidth": 1 if bold_at else 2, "fillOpacity": 5, "showPoints": "never"}}
    if mn is not None:
        d["min"] = mn
    if mx is not None:
        d["max"] = mx
    if thresholds:
        d["thresholds"] = thresholds
        d["custom"]["thresholdsStyle"] = {"mode": "dashed"}
    legend = {"displayMode": "list", "placement": "bottom"}
    if legend_table:
        legend = {"displayMode": "table", "placement": "right", "calcs": ["lastNotNull", "max"],
                  "sortBy": "Last *", "sortDesc": True}
    ov = []
    if bold_at:
        ov.append({"matcher": {"id": "byValue", "options": {"reducer": "max", "op": "gte", "value": bold_at}},
                   "properties": [{"id": "custom.lineWidth", "value": 4}]})
    p = {
        "id": nid(), "type": "timeseries", "title": title, "description": desc, "gridPos": gp, "datasource": PROM,
        "fieldConfig": {"defaults": d, "overrides": ov},
        "options": {"legend": legend, "tooltip": {"mode": "multi", "sort": "desc"}},
        "targets": [{"refId": chr(65 + i), "expr": e, "legendFormat": l} for i, (e, l) in enumerate(targets)],
    }
    if roles:
        p["transformations"] = [{"id": "renameByRegex", "options": {"regex": "^%s$" % h, "renamePattern": "%s (%s)" % (h, r)}}
                                for h, r in ROLES]
    return p


def reuse(old_id, gp, desc=None, title=None):
    p = copy.deepcopy(OLD[old_id])
    p["id"] = nid()
    p["gridPos"] = gp
    if desc:
        p["description"] = desc
    if title:
        p["title"] = title
    return p


def row(title, y, children):
    return {"id": nid(), "type": "row", "title": title, "collapsed": True, "gridPos": pos(0, y, 24, 1),
            "panels": children}


panels = []

# ───────── 1줄: 지금 정상인가 (y0, h3) ─────────
NOW = 'count(node_uname_info{instance=~"$host"})'
SEEN = 'count(count by (instance) (last_over_time(node_uname_info{instance=~"$host"}[1h])))'
panels.append({
    "id": nid(), "type": "stat", "title": "수집 중인 서버", "gridPos": pos(0, 0, 5, 3), "datasource": PROM,
    "description": "위쪽 PC, 서버 선택을 따라가요. 왼쪽은 지금 수치를 보내는 서버 수, 오른쪽 '끊김'은 최근 1시간 안에 보이다가 지금 안 보이는 서버 수예요. 끊김이 1 이상이면 빨강이에요. (알림 규칙 서버수집끊김)",
    "fieldConfig": {"defaults": {"unit": "none", "color": {"mode": "thresholds"}, "thresholds": steps(("green", None))},
                    "overrides": [{"matcher": {"id": "byName", "options": "끊김"},
                                   "properties": [{"id": "thresholds", "value": steps(("green", None), ("red", 1))}]}]},
    "options": {"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "background", "graphMode": "none",
                "textMode": "value_and_name", "orientation": "vertical"},
    "targets": [{"refId": "A", "expr": NOW + " or vector(0)", "legendFormat": "수집 중", "instant": True},
                {"refId": "B", "expr": "(%s - (%s or vector(0))) or vector(0)" % (SEEN, NOW), "legendFormat": "끊김", "instant": True}],
})
panels.append(stat(
    "컨테이너", "지금 떠 있는 컨테이너 수예요. 평소 숫자에서 갑자기 줄면 무언가 내려간 거예요.",
    'count(container_last_seen{name!="", instance=~"$host"} > time() - 60)', pos(5, 0, 3, 3),
    steps(("blue", None))))
panels.append(stat(
    "재시작 (1시간)", "최근 1시간에 다시 시작된 컨테이너 개수예요. 0이면 초록, 1개부터 노랑, 3개부터 빨강이에요. 어떤 컨테이너인지는 아래 '컨테이너 상세'에 있어요. (알림 규칙 컨테이너재시작반복)",
    "count(%s) or vector(0)" % RESTARTS, pos(8, 0, 3, 3), steps(("green", None), ("yellow", 1), ("red", 3))))
panels.append(stat(
    "울리는 알림", "Prometheus 알림 규칙 중 지금 울리고 있는 개수예요. 0이면 초록, 1개라도 있으면 빨강이에요. Slack 으로 가는 알림과 같은 것이에요.",
    'count(ALERTS{alertstate="firing"}) or vector(0)', pos(11, 0, 3, 3), steps(("green", None), ("red", 1))))
panels.append({
    "id": nid(), "type": "table", "title": "울리는 알림 목록",
    "description": "어떤 알림이 어느 서버에서 울리는지 바로 보여요. 비어 있으면 정상이에요. 문제가 생겼을 때 원인을 찾는 출발점이에요.",
    "gridPos": pos(14, 0, 10, 3), "datasource": PROM,
    "fieldConfig": {"defaults": {"noValue": "울리는 알림 없음", "custom": {"align": "left"}}, "overrides": []},
    "options": {"showHeader": True, "cellHeight": "sm"},
    "targets": [{"refId": "A", "expr": 'ALERTS{alertstate="firing"}', "format": "table", "instant": True}],
    "transformations": [{"id": "organize", "options": {
        "excludeByName": {"Time": True, "Value": True, "__name__": True, "alertstate": True, "job": True},
        "renameByName": {"alertname": "알림", "instance": "서버", "severity": "등급", "name": "컨테이너"},
        "indexByName": {"alertname": 0, "instance": 1, "name": 2, "severity": 3}}}],
})

# ───────── 2줄: 서버 자원 (y3, h7) ─────────
tip = " 80% 넘으면 노랑, 90% 넘으면 빨강이에요. 막대를 누르면 '이 서버만 보기'가 나와요."
panels.append(bars(
    "CPU 사용률", "서버별 CPU 사용률이에요. 높은 서버가 위로 와요." + tip + " (알림 규칙 CPU높음은 85%)",
    'sort_desc(100 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle", instance=~"$host"}[2m])) * 100)',
    pos(0, 3, 6, 7), links=ONLY_THIS))
panels.append(bars(
    "메모리 사용률", "서버별 메모리 사용률이에요." + tip + " (알림 규칙 메모리높음은 90%)",
    'sort_desc((1 - node_memory_MemAvailable_bytes{instance=~"$host"} / node_memory_MemTotal_bytes{instance=~"$host"}) * 100)',
    pos(6, 3, 6, 7), links=ONLY_THIS))
panels.append(bars(
    "디스크 ( / )", "운영체제가 있는 디스크예요. 가득 차면 서버 자체가 멈춰요." + tip + " (알림 규칙 디스크높음은 85%)",
    'sort_desc((1 - node_filesystem_avail_bytes{mountpoint="/", instance=~"$host"} / node_filesystem_size_bytes{mountpoint="/", instance=~"$host"}) * 100)',
    pos(12, 3, 6, 7), links=ONLY_THIS))
panels.append(bars(
    "디스크 (도커 데이터)", "/var/lib/docker 예요. 이미지, 컨테이너, DB 데이터가 쌓이는 별도 100GB 디스크예요. 가득 차면 컨테이너가 못 떠요." + tip,
    'sort_desc((1 - node_filesystem_avail_bytes{mountpoint="/var/lib/docker", instance=~"$host"} / node_filesystem_size_bytes{mountpoint="/var/lib/docker", instance=~"$host"}) * 100)',
    pos(18, 3, 6, 7), links=ONLY_THIS))

# ───────── 3줄: MariaDB (y10, h4) ─────────
panels.append(reuse(111, pos(0, 10, 5, 4), "DB 두 대가 살아 있는지 봐요. 접속이 안 되면 빨강 '다운'이에요. (알림 규칙 DB다운)"))
p = reuse(112, pos(5, 10, 5, 4), "지금 누가 Master(쓰기 담당)인지 보여요. 장애 전환이 일어나면 여기 색이 서로 바뀌어요.", title="DB 역할")
p["options"]["text"] = {"titleSize": 22, "valueSize": 24}
panels.append(p)
panels.append(reuse(113, pos(10, 10, 5, 4), "Slave 가 Master 를 따라가는 스레드 2개(IO, SQL)가 돌고 있는지 봐요. 하나라도 멈추면 복제가 끊긴 거예요. (알림 규칙 DB복제중단)", title="복제 스레드"))
p = reuse(114, pos(15, 10, 4, 4), "Slave 가 Master 보다 몇 초 늦는지예요. 아래 작은 선이 최근 추이라 추이 그래프를 따로 두지 않았어요. (알림 규칙 DB복제지연은 30초)")
p["options"]["graphMode"] = "area"
for t in p["targets"]:
    t["instant"] = False
panels.append(p)
panels.append(stat(
    "DB 접속률", "최대 접속 수(max_connections) 중 몇 %를 쓰는지예요. 80% 넘으면 노랑, 90% 넘으면 빨강이에요. 실제 접속 개수 추이는 아래 'MariaDB 상세'에 있어요. (알림 규칙 DB접속수높음은 80%)",
    'mysql_global_status_threads_connected{job="mariadb"} / mysql_global_variables_max_connections{job="mariadb"} * 100',
    pos(19, 10, 5, 4), PCT, unit="percent", legend="{{instance}}", instant=False, graph="area", text="value_and_name"))

# ───────── 4줄: 추이 (y14, h7) ─────────
bold = " 최근 구간에서 %d%%를 넘긴 서버만 굵은 선이에요. 오른쪽 표는 현재 값과 최대 값이고, 이름 옆 괄호는 그 서버가 맡은 일이에요. 세로 점선은 알림이 울린 시각, Master 가 바뀐 시각이에요." % BOLD_AT
panels.append(lines(
    "CPU 추이", "서버별 선만 그려요. 위쪽 PC 나 서버를 고르면 그 서버 선만 남아요." + bold,
    [('100 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle", instance=~"$host"}[2m])) * 100', "{{instance}}")],
    pos(0, 14, 12, 7), mx=100, thresholds=PCT, legend_table=True, bold_at=BOLD_AT, roles=True))
panels.append(lines(
    "메모리 추이", "서버마다 메모리 크기가 달라서(1.6GB ~ 5.3GB) 사용량이 아니라 사용률(%)로 그려요." + bold,
    [('(1 - node_memory_MemAvailable_bytes{instance=~"$host"} / node_memory_MemTotal_bytes{instance=~"$host"}) * 100', "{{instance}}")],
    pos(12, 14, 12, 7), mx=100, thresholds=PCT, legend_table=True, bold_at=BOLD_AT, roles=True))

# ───────── 접힌 구역 ─────────
y = 21
net = lines(
    "네트워크 (위 = 받은 양, 아래 = 보낸 양)", "받은 양과 보낸 양 그래프 2개를 하나로 합쳤어요. 0 위쪽이 받은 양, 아래쪽이 보낸 양이에요.",
    [('rate(node_network_receive_bytes_total{device="enp0s3", instance=~"$host"}[2m]) * 8', "{{instance}} 받음"),
     ('rate(node_network_transmit_bytes_total{device="enp0s3", instance=~"$host"}[2m]) * 8', "{{instance}} 보냄")],
    pos(12, y + 9, 12, 8), unit="bps", mn=None)
net["fieldConfig"]["overrides"] = [{"matcher": {"id": "byRegexp", "options": ".*보냄"},
                                    "properties": [{"id": "custom.transform", "value": "negative-Y"}]}]
panels.append(row("서버 상세 (눌러서 펼치기)", y, [
    reuse(9, pos(0, y + 1, 12, 8), "서버별 실제 메모리 사용량(GB)이에요. 첫 화면의 사용률(%)만으로 부족할 때 봐요."),
    reuse(3, pos(12, y + 1, 12, 8), "서버마다 컨테이너가 몇 개 떠 있는지예요. 문제를 알려 주는 패널은 아니라서 상세로 옮겼어요."),
    net,
]))
y += 1
cpu_c = lines(
    "컨테이너별 CPU 사용률 (상위 $topn개)", "컨테이너 34개를 다 그리면 읽을 수 없어서 많이 쓰는 상위 N개만 그려요. 위쪽 '상위 N개'로 개수를, '컨테이너'로 특정 컨테이너만 고를 수 있어요. 100% = 코어 1개.",
    [('topk($topn, sum by (instance, name) (rate(container_cpu_usage_seconds_total{name!="", name=~"$container", instance=~"$host"}[2m])) * 100)', "{{instance}} / {{name}}")],
    pos(0, y + 1, 12, 9), mx=None, legend_table=True)
mem_c = lines(
    "컨테이너별 메모리 사용량 (상위 $topn개)", "메모리를 많이 쓰는 상위 N개 컨테이너만 그려요. 어떤 컨테이너가 서버 메모리를 먹는지 찾을 때 봐요.",
    [('topk($topn, sum by (instance, name) (container_memory_working_set_bytes{name!="", name=~"$container", instance=~"$host"}))', "{{instance}} / {{name}}")],
    pos(12, y + 1, 12, 9), unit="bytes", legend_table=True)
rs = bars(
    "재시작한 컨테이너 (최근 1시간)", "최근 1시간에 다시 시작된 컨테이너와 횟수예요. 비어 있으면 정상이에요. 첫 화면 '재시작' 숫자가 0이 아닐 때 여기서 어느 컨테이너인지 찾아요.",
    "sort_desc(%s)" % RESTARTS, pos(0, y + 10, 24, 6), thresholds=steps(("yellow", None), ("red", 3)), unit="none", mx=None, novalue="재시작 없음")
rs["targets"][0]["legendFormat"] = "{{instance}} / {{name}}"
rs["fieldConfig"]["defaults"]["decimals"] = 0
panels.append(row("컨테이너 상세 (상위 N개만, 눌러서 펼치기)", y, [cpu_c, mem_c, rs]))
y += 1
panels.append(row("MariaDB 상세 (눌러서 펼치기)", y, [
    reuse(115, pos(0, y + 1, 8, 8)),
    reuse(116, pos(8, y + 1, 8, 8)),
    reuse(117, pos(16, y + 1, 8, 8)),
    reuse(119, pos(0, y + 9, 24, 6)),
    reuse(120, pos(0, y + 15, 12, 9)),
    reuse(121, pos(12, y + 15, 12, 9)),
]))
y += 1
panels.append(row("로그 (눌러서 펼치기)", y, [
    reuse(14, pos(0, y + 1, 24, 10)),
    reuse(15, pos(0, y + 11, 12, 9)),
    reuse(16, pos(12, y + 11, 12, 9)),
    reuse(17, pos(0, y + 20, 24, 10)),
]))

ALL = {"selected": True, "text": ["All"], "value": ["$__all"]}
dash = {
    "uid": UID,
    "title": TITLE,
    "description": "첫 화면은 스크롤 없이 정상/비정상만, 상세는 아래 접힌 구역.",
    "tags": ["yorijori"] + (["test"] if UID.endswith("test") else []),
    "timezone": "Asia/Seoul",
    "schemaVersion": 39,
    "version": 1,
    "refresh": "10s",
    "time": {"from": "now-1h", "to": "now"},
    "graphTooltip": 1,
    "links": [],
    "annotations": {"list": [
        {"name": "알림 울림", "datasource": PROM, "enable": True, "hide": True, "iconColor": "red",
         "expr": 'ALERTS{alertstate="firing"}', "step": "30s",
         "titleFormat": "알림: {{alertname}}", "textFormat": "{{instance}} {{name}}"},
        {"name": "Master 변경", "datasource": PROM, "enable": True, "hide": True, "iconColor": "blue",
         "expr": 'mysql_global_variables_read_only{job="mariadb"} == 0 unless on (instance) (mysql_global_variables_read_only{job="mariadb"} offset 1m == 0)',
         "step": "30s", "titleFormat": "Master 변경", "textFormat": "새 Master: {{instance}}"},
    ]},
    "templating": {"list": [
        {"name": "pc", "label": "PC", "type": "custom", "multi": False, "includeAll": True, "allValue": ".+",
         "query": "PC1 : %s,PC2 : %s" % (PC1, PC2),
         "options": [{"text": "All", "value": "$__all", "selected": True},
                     {"text": "PC1", "value": PC1, "selected": False},
                     {"text": "PC2", "value": PC2, "selected": False}],
         "current": {"selected": True, "text": "All", "value": "$__all"}},
        {"name": "host", "label": "서버", "type": "query", "datasource": PROM,
         "query": {"query": 'label_values(node_uname_info{instance=~"${pc:raw}"}, instance)', "refId": "host"},
         "refresh": 2, "sort": 1, "multi": True, "includeAll": True, "current": ALL},
        {"name": "container", "label": "컨테이너", "type": "query", "datasource": PROM,
         "query": {"query": 'label_values(container_last_seen{name!="", instance=~"$host"}, name)', "refId": "container"},
         "refresh": 2, "sort": 1, "multi": True, "includeAll": True, "allValue": ".+", "current": ALL},
        {"name": "topn", "label": "상위 N개", "type": "custom", "multi": False, "includeAll": False,
         "query": "5,10,20",
         "options": [{"text": "5", "value": "5", "selected": False},
                     {"text": "10", "value": "10", "selected": True},
                     {"text": "20", "value": "20", "selected": False}],
         "current": {"selected": True, "text": "10", "value": "10"}},
    ]},
    "panels": panels,
}

json.dump(dash, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
n_top = sum(1 for p in panels if p["type"] != "row")
n_in = sum(len(p.get("panels", [])) for p in panels)
print("첫 화면 패널", n_top, "개, 접힌 구역 패널", n_in, "개 ->", out_path)
