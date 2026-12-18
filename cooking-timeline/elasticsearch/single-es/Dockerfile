# ============================================================
# 요리조리 Elasticsearch 이미지 (공식 9.5.8 + 한국어 분석기 nori)
# 왜 따로 굽나? 공식 이미지에는 nori 가 없음. 컨테이너를 새로 만들 때마다
#   플러그인을 다시 설치하지 않도록 이미지 안에 미리 넣어 둠
# VM 때: apt 로 ES 설치 → elasticsearch-plugin install 을 서버에서 한 번 실행
# 컨테이너: 같은 명령을 이미지 굽는 단계(RUN)에서 실행 → 어느 서버에서 띄워도 nori 가 들어 있음
# ============================================================

# 팀 Harbor 의 원본 ES 로 빌드. base/elasticsearch:1.1 = 공식 9.5.8 그대로 (12/16 에 9.5.7 에서 올림. Kibana 와 같은 버전)
FROM 192.168.0.224/base/elasticsearch:1.1

# nori 설치. --batch = "설치할까요?" 질문에 자동으로 예 (빌드 중에는 대답할 사람이 없음)
# 플러그인 버전은 ES 버전과 같아야 해서, ES 가 자기 버전(9.5.8)에 맞는 것을 내려받음
RUN bin/elasticsearch-plugin install --batch analysis-nori

# 실행 계정은 공식 이미지가 이미 elasticsearch(uid 1000, root 아님)로 정해 둠 → 따로 안 바꿈
