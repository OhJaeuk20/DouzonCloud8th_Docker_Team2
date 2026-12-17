// ============================================================
// 요리조리 프론트 설정 모음 (이름 · API 주소를 여기 한 곳에서 바꿈)
// ============================================================

// 서비스 이름 (헤더 · 푸터 · 챗봇에서 같이 씀)
export const BRAND = {
  name: '요리조리',
  en: 'YORIJORI',
  tagline: '여러 가지 요리를 한 번에 · 병렬 조리 타임라인',
}

// 타임라인에서 요리별로 쓰는 색 (1번 초록 · 2번 주황 · 3번 파랑). 대표색과 겹치지 않게 서로 뚜렷이 다른 색
export const DISH_COLORS = ['#2B8A3E', '#E8590C', '#1971C2']

// 화면 기능 켜고 끄기 (true = 보임, false = 숨김). 고친 뒤 다시 빌드해야 적용됨
export const FEATURES = {
  // 메인의 "조건 골라 메뉴 추천받기" 표 (먹고 싶은 음식 · 제외할 음식 · 지금 상황 · 추천 기준)
  // 팀에서 빼기로 하면 false 로. 코드는 지우지 않고 화면에서만 사라짐
  conditionPanel: true,
  // 옛 OMM 전용 화면(메뉴 추천 · 재료 시세 · 트렌드)과 챗봇을 메뉴에 보일지
  // 새 백엔드(/api/v1)에는 이 화면들이 부를 API 가 없어서 false 로 둠. 주소를 직접 치면 화면은 열림(코드는 그대로)
  legacyPages: false,
}

// API 기준 주소. 빌드할 때 굳는 값 (Dockerfile 의 VITE_API_BASE)
//   "/"   → 같은 주소의 /api 를 부름. nginx 가 백엔드(API_UPSTREAM)로 넘겨 줌  ← 지금 방식
//   ""    → 백엔드 없이 public/mock-data.json 예시 데이터로 동작
//   "http://주소" → 브라우저가 그 주소를 직접 부름 (백엔드 CORS 허용 필요)
export const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/+$/, '')

// 새 기능의 API 경로. 백엔드 경로가 정해지면 여기만 고치면 됨
// (기존 OMM API 경로는 src/api.js 의 api = { ... } 안에 모여 있음)
export const ENDPOINTS = {
  // 아래 경로는 새 백엔드(192.168.0.222, 포트 8001~8005)의 /api/v1/... 기준 (2026-12-12 공개 문서로 확인)
  // 어느 포트로 갈지는 프론트가 아니라 nginx 가 경로를 보고 나눔 (vm/yorijori.conf)
  // 문장 검색: GET ?q=문장 → 레시피 (8002 cooking-recipe)
  // 문장으로 메뉴 추천 (8002, 12/14 재욱 추가). 검색 결과 화면 위 칸
  sentenceSearch: '/api/v1/recommendations/by-sentence',
  // 부족 재료: POST → 부족한 재료와 장보기 목록 (8002 cooking-recipe)
  missingIngredients: '/api/v1/recipes/missing-ingredients',
  // 조리 순서: 새 백엔드는 레시피 상세(재료 · 단계) 안에 들어 있음 (8002 cooking-recipe)
  recipeSteps: id => `/api/v1/recipes/${id}`,
  // 병렬 타임라인: 새 백엔드 경로는 POST /api/v1/timelines (8003 cooking-timeline)
  // 아직 "구현 전" 응답이라 비워 둠 → 조리 순서를 받아 브라우저에서 계산. 구현되면 '/api/v1/timelines' 로 채움
  timeline: '',
}

// 카카오 지도 JavaScript 키. 브라우저에 그대로 보이는 키라 비밀번호가 아님
// 카카오 개발자 사이트에 등록한 도메인(https://yorijori.kro.kr)에서만 동작함. REST 키는 여기에 절대 넣지 말 것
export const KAKAO_JS_KEY = '7f7914067d342767f0e69681cb25eab3'
