# 보안 시연용 최소 웹 서버 (파이썬 표준 라이브러리만 사용, 취약판·고친판 공통)
import os
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        # 비밀번호 값은 절대 내보내지 않고 "있다/없다"만 알려 준다
        pw = "설정됨" if os.environ.get("DB_PASSWORD") else "없음"
        # os.getuid(): 이 프로세스를 실행한 계정 번호 (0 = root)
        body = f"ok uid={os.getuid()} DB_PASSWORD={pw}\n".encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)


# 컨테이너 밖에서 접속할 수 있게 0.0.0.0 의 8000 포트로 받는다
HTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
