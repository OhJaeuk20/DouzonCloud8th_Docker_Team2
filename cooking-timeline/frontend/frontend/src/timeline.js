// ============================================================
// 병렬 조리 타임라인 계산 (요리조리 메인 기능)
//   입력: 요리 여러 개의 조리 순서
//   출력: "한 사람이 동시에 만들 때" 각 단계를 언제 시작하면 되는지
// 규칙
//   1) 한 요리 안에서는 순서를 지킨다 (1단계가 끝나야 2단계)
//   2) 손을 쓰는 단계(active)는 한 번에 하나만 할 수 있다 (요리사는 한 명)
//   3) 기다리는 단계(wait: 끓이기 · 재우기)는 손이 비므로 그 사이에 다른 요리를 한다
// ============================================================

// 기다리는 단계로 보는 낱말 (불 위에 올려 두거나 그대로 두는 일)
const WAIT_WORDS = /끓이|끓여|끓인|끓으|삶|익히|익혀|굽|구워|구운|재우|재워|불리|불려|식히|식혀|숙성|찌고|쪄|찐다|졸이|졸여|졸인|조린|조려|우리|우려|오븐|전자레인지|밥솥|뜸|데우|데워|해동|발효/

// 조리 순서 문장에서 걸리는 시간을 어림함 (원문에 "10분" 처럼 적혀 있으면 그 값을 씀)
export function estimateStep(text = '') {
  let min = null
  const h = text.match(/(\d+)\s*시간/)
  const m = text.match(/(\d+)\s*(?:~\s*\d+\s*)?분/)
  if (h) min = Number(h[1]) * 60
  if (m) min = (min || 0) + Number(m[1])
  const waitWord = WAIT_WORDS.test(text)
  // 시간이 안 적혀 있으면: 기다리는 일은 8분, 손으로 하는 일은 3분으로 어림
  if (min == null) min = waitWord ? 8 : 3
  // 너무 길거나 0 인 값은 다듬음
  min = Math.max(1, Math.min(min, 180))
  // 기다리는 낱말이 있고 3분 이상이면 "기다리는 단계"
  const type = waitWord && min >= 3 ? 'wait' : 'active'
  return { min, type }
}

// API 에서 받은 조리 순서를 타임라인용 요리 모양으로 바꿈
// 단계에 min · type 이 이미 있으면(백엔드가 계산해 준 경우) 그대로 쓰고, 없으면 어림함
export function buildDish({ id, title, steps }) {
  return {
    id, title,
    steps: (steps || []).filter(s => s && s.text).map((s, i) => {
      const est = estimateStep(s.text)
      return { no: s.no ?? i + 1, text: s.text, min: Number(s.min) > 0 ? Number(s.min) : est.min, type: s.type === 'wait' || s.type === 'active' ? s.type : est.type }
    }),
  }
}

// 손이 비었을 때 "같은 시각에 시작할 수 있는 요리가 여러 개면 무엇을 먼저 할지" 정하는 규칙 3가지
//   long  : 남은 시간이 긴 요리 먼저 (오래 걸리는 요리를 먼저 올려 두려고)
//   fifo  : 먼저 준비된 요리 먼저 (오래 기다린 요리를 먼저 끝내려고)
//   short : 금방 끝나는 단계 먼저 (썰기 1분 같은 자투리 일을 미루지 않으려고)
const RULES = {
  long: (a, b) => b.remain - a.remain,
  fifo: (a, b) => a.readyAt - b.readyAt || b.remain - a.remain,
  short: (a, b) => a.nextMin - b.nextMin || b.remain - a.remain,
}

// 규칙 하나로 타임라인을 한 번 짬
// buffer = 한 요리의 앞 단계가 끝나고 다음 단계를 시작하기까지 비워 둘 시간(분). 백엔드 buffer_min 과 같은 뜻
function scheduleWith(dishes, rule, buffer) {
  // 요리마다: 다음에 할 단계 번호(idx), 그 단계를 시작할 수 있는 시각(readyAt), 남은 시간(remain)
  const st = dishes.map(d => ({ idx: 0, readyAt: 0, remain: d.steps.reduce((a, s) => a + s.min, 0) }))
  const blocks = []        // 결과: 단계 하나 = 블록 하나
  let handsFree = 0        // 손이 비는 시각
  const put = (di, start) => {
    const d = dishes[di], s = d.steps[st[di].idx]
    blocks.push({ dish: di, dishTitle: d.title, no: s.no, text: s.text, type: s.type, min: s.min, start, end: start + s.min })
    st[di].idx += 1; st[di].readyAt = start + s.min + buffer; st[di].remain -= s.min
  }
  for (let guard = 0; guard < 1000; guard++) {
    // 기다리는 단계는 손이 필요 없으니, 앞 단계가 끝나는 시각에 바로 시작하도록 먼저 깔아 둠
    dishes.forEach((d, di) => {
      while (d.steps[st[di].idx] && d.steps[st[di].idx].type === 'wait') put(di, st[di].readyAt)
    })
    // 손으로 하는 단계가 남은 요리들 (후보)
    const cand = dishes.map((d, di) => (d.steps[st[di].idx]
      ? { di, start: Math.max(handsFree, st[di].readyAt), readyAt: st[di].readyAt, remain: st[di].remain, nextMin: d.steps[st[di].idx].min }
      : null)).filter(Boolean)
    if (!cand.length) break
    // 가장 빨리 시작할 수 있는 요리 먼저, 같은 시각이면 규칙으로 정함
    cand.sort((a, b) => a.start - b.start || rule(a, b) || a.di - b.di)
    const pick = cand[0]
    put(pick.di, pick.start)
    handsFree = pick.start + pick.nextMin
  }
  const total = blocks.reduce((a, b) => Math.max(a, b.end), 0)   // 같이 만들 때 걸리는 시간
  // 공백 = 한 요리 안에서 앞 단계가 끝난 뒤 다음 단계를 시작할 때까지 그냥 놓여 있는 시간의 합
  let idle = 0
  dishes.forEach((d, di) => {
    const mine = blocks.filter(b => b.dish === di).sort((a, b) => a.start - b.start)
    mine.forEach((b, i) => { if (i) idle += b.start - mine[i - 1].end })
  })
  return { blocks, total, idle }
}

// 타임라인 계산: 규칙 3가지로 각각 짜 보고 가장 좋은 것을 고름
//   1순위: 전체 시간이 가장 짧은 것
//   2순위: 전체 시간이 같으면 공백(요리가 중간에 방치되는 시간)이 가장 적은 것
export function schedule(dishes, buffer = 0) {
  const tries = Object.values(RULES).map(rule => scheduleWith(dishes, rule, buffer))
  const best = tries.sort((a, b) => a.total - b.total || a.idle - b.idle)[0]
  const sequential = dishes.reduce((a, d) => a + d.steps.reduce((x, s) => x + s.min, 0), 0)  // 하나씩 따로 만들 때
  return { blocks: best.blocks.sort((a, b) => a.start - b.start || a.dish - b.dish), total: best.total, idle: best.idle, sequential, saved: sequential - best.total }
}
export const fmtMin = m => (m >= 60 ? `${Math.floor(m / 60)}시간 ${m % 60 ? `${m % 60}분` : ''}`.trim() : `${m}분`)

// 백엔드 없이도 화면을 볼 수 있는 예시 조합 (직접 쓴 예시 조리 순서)
export const SAMPLE_COMBOS = [
  {
    name: '집밥 한 상',
    desc: '찌개 + 볶음 + 반찬',
    dishes: [
      { id: 's1', title: '된장찌개', steps: [
        { no: 1, text: '냄비에 물과 멸치 · 다시마를 넣고 육수를 끓인다', min: 10, type: 'wait' },
        { no: 2, text: '애호박 · 양파 · 두부를 한입 크기로 썬다', min: 5, type: 'active' },
        { no: 3, text: '육수에 된장을 풀고 채소를 넣어 끓인다', min: 10, type: 'wait' },
        { no: 4, text: '두부 · 대파 · 고추를 넣고 한소끔 더 끓인다', min: 3, type: 'wait' },
      ] },
      { id: 's2', title: '제육볶음', steps: [
        { no: 1, text: '돼지고기에 고추장 양념을 넣고 버무린다', min: 4, type: 'active' },
        { no: 2, text: '양념한 고기를 재워 둔다', min: 15, type: 'wait' },
        { no: 3, text: '양파 · 대파를 썬다', min: 3, type: 'active' },
        { no: 4, text: '팬에 고기와 채소를 넣고 센 불에 볶는다', min: 8, type: 'active' },
      ] },
      { id: 's3', title: '계란말이', steps: [
        { no: 1, text: '달걀을 풀고 다진 채소 · 소금을 섞는다', min: 3, type: 'active' },
        { no: 2, text: '팬에 달걀물을 나눠 부으며 돌돌 만다', min: 7, type: 'active' },
        { no: 3, text: '한 김 식힌다', min: 3, type: 'wait' },
        { no: 4, text: '먹기 좋게 썬다', min: 1, type: 'active' },
      ] },
    ],
  },
  {
    name: '주말 브런치',
    desc: '파스타 + 수프 + 샐러드',
    dishes: [
      { id: 's4', title: '토마토 파스타', steps: [
        { no: 1, text: '큰 냄비에 물을 올려 끓인다', min: 8, type: 'wait' },
        { no: 2, text: '마늘 · 양파를 다진다', min: 3, type: 'active' },
        { no: 3, text: '끓는 물에 면을 넣고 삶는다', min: 9, type: 'wait' },
        { no: 4, text: '팬에 마늘 · 양파를 볶다가 토마토소스를 넣는다', min: 5, type: 'active' },
        { no: 5, text: '삶은 면을 소스에 넣고 버무린다', min: 2, type: 'active' },
      ] },
      { id: 's5', title: '양송이 수프', steps: [
        { no: 1, text: '양송이 · 양파를 얇게 썬다', min: 4, type: 'active' },
        { no: 2, text: '버터에 양파와 양송이를 볶는다', min: 5, type: 'active' },
        { no: 3, text: '우유와 생크림을 붓고 약한 불에 끓인다', min: 12, type: 'wait' },
        { no: 4, text: '소금 · 후추로 간을 맞춘다', min: 1, type: 'active' },
      ] },
      { id: 's6', title: '그린 샐러드', steps: [
        { no: 1, text: '채소를 씻어 물기를 뺀다', min: 4, type: 'active' },
        { no: 2, text: '올리브유 · 식초 · 꿀로 드레싱을 만든다', min: 2, type: 'active' },
        { no: 3, text: '채소에 드레싱을 뿌려 버무린다', min: 1, type: 'active' },
      ] },
    ],
  },
  {
    name: '손님 초대상',
    desc: '찜 + 잡채 + 국',
    dishes: [
      { id: 's7', title: '소갈비찜', steps: [
        { no: 1, text: '갈비를 끓는 물에 데쳐 핏물을 뺀다', min: 8, type: 'wait' },
        { no: 2, text: '간장 · 배 · 마늘로 양념장을 만든다', min: 4, type: 'active' },
        { no: 3, text: '갈비에 양념장을 붓고 약한 불에 푹 끓인다', min: 30, type: 'wait' },
        { no: 4, text: '무 · 당근을 넣고 윤기 나게 졸인다', min: 10, type: 'wait' },
      ] },
      { id: 's8', title: '잡채', steps: [
        { no: 1, text: '당면을 물에 불린다', min: 20, type: 'wait' },
        { no: 2, text: '시금치 · 당근 · 양파 · 버섯을 채 썬다', min: 6, type: 'active' },
        { no: 3, text: '채소를 종류별로 볶는다', min: 7, type: 'active' },
        { no: 4, text: '당면을 삶아 간장 양념에 채소와 버무린다', min: 6, type: 'active' },
      ] },
      { id: 's9', title: '소고기 미역국', steps: [
        { no: 1, text: '미역을 물에 불린다', min: 10, type: 'wait' },
        { no: 2, text: '참기름에 소고기와 미역을 볶는다', min: 4, type: 'active' },
        { no: 3, text: '물을 붓고 끓이다가 국간장으로 간한다', min: 15, type: 'wait' },
      ] },
    ],
  },
  // ── 아래 6개는 첫 화면 "예시 조합" 을 새로고침마다 무작위 3개로 보여 주려고 늘린 것 (colors = 카드 그림의 그릇 색) ──
  {
    name: '혼밥 저녁', desc: '덮밥 + 국 + 무침', colors: ['#E8590C', '#F08C00', '#2F9E44'],
    dishes: [
      { id: 's10', title: '참치마요 덮밥', steps: [
        { no: 1, text: '밥을 데운다', min: 3, type: 'wait' },
        { no: 2, text: '참치 기름을 빼고 마요네즈 · 간장과 섞는다', min: 3, type: 'active' },
        { no: 3, text: '달걀을 스크램블한다', min: 3, type: 'active' },
        { no: 4, text: '밥 위에 달걀 · 참치 · 김가루를 올린다', min: 2, type: 'active' },
      ] },
      { id: 's11', title: '콩나물국', steps: [
        { no: 1, text: '물에 멸치를 넣고 육수를 끓인다', min: 8, type: 'wait' },
        { no: 2, text: '콩나물을 씻는다', min: 2, type: 'active' },
        { no: 3, text: '콩나물을 넣고 뚜껑을 덮어 끓인다', min: 7, type: 'wait' },
        { no: 4, text: '대파 · 소금으로 마무리한다', min: 1, type: 'active' },
      ] },
      { id: 's12', title: '오이무침', steps: [
        { no: 1, text: '오이를 썰어 소금에 절인다', min: 2, type: 'active' },
        { no: 2, text: '절여 둔다', min: 10, type: 'wait' },
        { no: 3, text: '물기를 짜고 고춧가루 · 식초 양념에 무친다', min: 3, type: 'active' },
      ] },
    ],
  },
  {
    name: '분식 파티', desc: '떡볶이 + 김밥 + 어묵탕', colors: ['#E03131', '#2B8A3E', '#F59F00'],
    dishes: [
      { id: 's13', title: '떡볶이', steps: [
        { no: 1, text: '떡을 물에 불린다', min: 10, type: 'wait' },
        { no: 2, text: '고추장 · 설탕 · 간장으로 양념을 만든다', min: 3, type: 'active' },
        { no: 3, text: '물에 양념을 풀고 떡 · 어묵을 넣어 끓인다', min: 10, type: 'wait' },
        { no: 4, text: '대파를 넣고 졸인다', min: 3, type: 'active' },
      ] },
      { id: 's14', title: '김밥', steps: [
        { no: 1, text: '밥에 참기름 · 소금으로 밑간한다', min: 3, type: 'active' },
        { no: 2, text: '단무지 · 햄 · 시금치 · 달걀을 준비한다', min: 10, type: 'active' },
        { no: 3, text: '김에 밥과 속재료를 올려 만다', min: 8, type: 'active' },
        { no: 4, text: '썬다', min: 2, type: 'active' },
      ] },
      { id: 's15', title: '어묵탕', steps: [
        { no: 1, text: '무 · 다시마로 육수를 끓인다', min: 12, type: 'wait' },
        { no: 2, text: '어묵을 꼬치에 끼운다', min: 4, type: 'active' },
        { no: 3, text: '어묵을 넣고 끓인다', min: 6, type: 'wait' },
      ] },
    ],
  },
  {
    name: '든든한 아침', desc: '죽 + 계란 + 과일', colors: ['#FFF3BF', '#FCC419', '#FA5252'],
    dishes: [
      { id: 's16', title: '야채죽', steps: [
        { no: 1, text: '채소를 잘게 다진다', min: 4, type: 'active' },
        { no: 2, text: '참기름에 밥과 채소를 볶는다', min: 3, type: 'active' },
        { no: 3, text: '물을 붓고 저어 가며 끓인다', min: 12, type: 'wait' },
        { no: 4, text: '소금으로 간한다', min: 1, type: 'active' },
      ] },
      { id: 's17', title: '반숙 계란', steps: [
        { no: 1, text: '끓는 물에 달걀을 넣고 삶는다', min: 7, type: 'wait' },
        { no: 2, text: '찬물에 식힌다', min: 3, type: 'wait' },
        { no: 3, text: '껍데기를 깐다', min: 2, type: 'active' },
      ] },
      { id: 's18', title: '과일 요거트', steps: [
        { no: 1, text: '과일을 씻어 한입 크기로 썬다', min: 4, type: 'active' },
        { no: 2, text: '요거트에 과일 · 견과를 올린다', min: 1, type: 'active' },
      ] },
    ],
  },
  {
    name: '고기 굽는 날', desc: '구이 + 찌개 + 겉절이', colors: ['#A61E1E', '#E8590C', '#2F9E44'],
    dishes: [
      { id: 's19', title: '삼겹살 구이', steps: [
        { no: 1, text: '마늘 · 버섯을 손질한다', min: 3, type: 'active' },
        { no: 2, text: '팬을 달군다', min: 3, type: 'wait' },
        { no: 3, text: '삼겹살과 마늘 · 버섯을 굽는다', min: 12, type: 'active' },
      ] },
      { id: 's20', title: '김치찌개', steps: [
        { no: 1, text: '김치 · 돼지고기를 볶는다', min: 5, type: 'active' },
        { no: 2, text: '물을 붓고 끓인다', min: 15, type: 'wait' },
        { no: 3, text: '두부 · 대파를 넣고 더 끓인다', min: 4, type: 'wait' },
      ] },
      { id: 's21', title: '상추 겉절이', steps: [
        { no: 1, text: '상추를 씻어 물기를 뺀다', min: 3, type: 'active' },
        { no: 2, text: '간장 · 고춧가루 · 식초 양념을 만든다', min: 2, type: 'active' },
        { no: 3, text: '먹기 직전에 버무린다', min: 1, type: 'active' },
      ] },
    ],
  },
  {
    name: '중식 한 상', desc: '볶음밥 + 탕 + 무침', colors: ['#FCC419', '#C92A2A', '#868E96'],
    dishes: [
      { id: 's22', title: '새우 볶음밥', steps: [
        { no: 1, text: '새우 · 채소를 다진다', min: 5, type: 'active' },
        { no: 2, text: '달걀을 먼저 볶아 둔다', min: 2, type: 'active' },
        { no: 3, text: '새우 · 채소 · 밥을 센 불에 볶는다', min: 6, type: 'active' },
      ] },
      { id: 's23', title: '계란탕', steps: [
        { no: 1, text: '물에 치킨스톡을 넣고 끓인다', min: 6, type: 'wait' },
        { no: 2, text: '전분물로 농도를 맞춘다', min: 2, type: 'active' },
        { no: 3, text: '달걀물을 둘러 넣고 한소끔 끓인다', min: 2, type: 'wait' },
      ] },
      { id: 's24', title: '오이 냉채', steps: [
        { no: 1, text: '오이를 두드려 썬다', min: 3, type: 'active' },
        { no: 2, text: '마늘 · 식초 · 고추기름에 무쳐 차게 둔다', min: 10, type: 'wait' },
      ] },
    ],
  },
  {
    name: '비 오는 날 상', desc: '전 + 칼국수 + 김치', colors: ['#F59F00', '#F1F3F5', '#E03131'],
    dishes: [
      { id: 's25', title: '김치전', steps: [
        { no: 1, text: '김치를 잘게 썬다', min: 3, type: 'active' },
        { no: 2, text: '부침가루 · 물과 섞어 반죽한다', min: 3, type: 'active' },
        { no: 3, text: '팬에 앞뒤로 노릇하게 부친다', min: 10, type: 'active' },
      ] },
      { id: 's26', title: '바지락 칼국수', steps: [
        { no: 1, text: '바지락을 소금물에 해감한다', min: 20, type: 'wait' },
        { no: 2, text: '애호박 · 감자를 채 썬다', min: 4, type: 'active' },
        { no: 3, text: '육수에 바지락을 넣고 끓인다', min: 8, type: 'wait' },
        { no: 4, text: '면과 채소를 넣고 끓인다', min: 6, type: 'wait' },
      ] },
      { id: 's27', title: '김치 담기', steps: [
        { no: 1, text: '김치를 먹기 좋게 썰어 담는다', min: 2, type: 'active' },
      ] },
    ],
  },
]

// 예시 요리 사진: 우리 레시피 중 같은 요리의 사진 주소 (만개의레시피). 파일은 저장하지 않고 주소만 씀
// → 레시피에서 담은 요리와 똑같이 시간표에 사진 + 이름으로 보임
const SAMPLE_PHOTO = {
  s1: 'https://recipe1.ezmember.co.kr/cache/recipe/2021/11/20/aedaac3377c68be36411fad308f5ce511_f.jpg', // 된장찌개 (레시피 6969364)
  s2: 'https://recipe1.ezmember.co.kr/cache/recipe/2025/01/04/db5a10c244d3443d5dbd7206810cb68a1_f.jpg', // 제육볶음 (레시피 7041848)
  s3: 'https://recipe1.ezmember.co.kr/cache/recipe/2024/11/15/ea53749aaa06c3376aa8c673e60d7d981_f.jpg', // 계란말이 (레시피 7038628)
  s4: 'https://recipe1.ezmember.co.kr/cache/recipe/2026/11/16/2a12d9248d41ff914f659de7e8ff8fa01_f.jpg', // 토마토 파스타 (레시피 7086536)
  s5: 'https://recipe1.ezmember.co.kr/cache/recipe/2025/12/05/590bf14ba45a15a0f3b589e2f6fa056a1_f.png', // 양송이 수프 (레시피 7067687)
  s6: 'https://recipe1.ezmember.co.kr/cache/recipe/2024/09/23/76685d1a2c9df70cf41d7dabf53c63221_f.jpg', // 그린 샐러드 (레시피 7036093)
  s7: 'https://recipe1.ezmember.co.kr/cache/recipe/2024/09/14/5d44a72a2e88a99f1894ef5cff4d0e3c1_f.jpg', // 소갈비찜 (레시피 7034522)
  s8: 'https://recipe1.ezmember.co.kr/cache/recipe/2021/02/17/d9510262b90bf7b3a1fde8ebe200eb0e1_f.jpg', // 잡채 (레시피 6953648)
  s9: 'https://recipe1.ezmember.co.kr/cache/recipe/2024/08/19/d80887cb897d9696707113855faeeb581_f.jpg', // 소고기 미역국 (레시피 7032851)
  s10: 'https://recipe1.ezmember.co.kr/cache/recipe/2021/11/04/fe607c73399757745224f22b4ca3f3661_f.jpg', // 참치마요 덮밥 (레시피 6968158)
  s11: 'https://recipe1.ezmember.co.kr/cache/recipe/2026/02/14/974ba3f9d2ffcdd221d0ecf42d811d351_f.jpg', // 콩나물국 (레시피 7071605)
  s12: 'https://recipe1.ezmember.co.kr/cache/recipe/2021/06/28/8b93bcc802c1c7f8a1e3648c0f6060b91_f.jpg', // 오이무침 (레시피 6960849)
  s13: 'https://recipe1.ezmember.co.kr/cache/recipe/2021/02/13/733a7682e84d6feaeb2ebdfb1f781dc41_f.jpg', // 떡볶이 (레시피 6953383)
  s14: 'https://recipe1.ezmember.co.kr/cache/recipe/2022/12/24/c7fd64a698924cc723a708396a1f886a1_f.jpg', // 김밥 (레시피 6994245)
  s15: 'https://recipe1.ezmember.co.kr/cache/recipe/2025/03/12/5914d82d63a0befa8b9183633c6d6e3d1_f.jpg', // 어묵탕 (레시피 7047267)
  s16: 'https://recipe1.ezmember.co.kr/cache/recipe/2023/06/16/47d809b31de51cebcb73e067612b3e5a1_f.jpg', // 야채죽 (레시피 7004232)
  s17: 'https://recipe1.ezmember.co.kr/cache/recipe/2025/10/13/7f0c5ee6214e04687ee0921db41fdb7d1_f.jpg', // 반숙 계란 (레시피 7064384)
  s18: 'https://recipe1.ezmember.co.kr/cache/recipe/2022/06/26/ca78db61cac83c9df2c3ac0b5a7982ed1_f.jpg', // 과일 요거트 (레시피 6982237)
  s19: 'https://recipe1.ezmember.co.kr/cache/recipe/2021/04/04/84179279855d2f1e4a0df45adb28c9ba1_f.jpg', // 삼겹살 구이 (레시피 6956256)
  s20: 'https://recipe1.ezmember.co.kr/cache/recipe/2022/01/14/67223f0762efe01bb3ff8dc708f0420e1_f.jpg', // 김치찌개 (레시피 6972759)
  s21: 'https://recipe1.ezmember.co.kr/cache/recipe/2025/06/30/095f57004251fcb5f8da186eec9b8c671_f.jpg', // 상추 겉절이 (레시피 7056600)
  s22: 'https://recipe1.ezmember.co.kr/cache/recipe/2026/09/01/58d68a4831ca4d91bd70bb851ba69b5d1_f.jpg', // 새우 볶음밥 (레시피 7082548)
  s23: 'https://recipe1.ezmember.co.kr/cache/recipe/2021/10/03/f091a0cead4bb8433253335e8084c6771_f.jpg', // 계란탕 (레시피 6966217)
  s24: 'https://recipe1.ezmember.co.kr/cache/recipe/2021/09/22/852d9fdbf7e4d63147cbe25201aae86e1_f.jpg', // 오이 냉채 (레시피 6965605)
  s25: 'https://recipe1.ezmember.co.kr/cache/recipe/2023/12/17/3c97cbb9bde06d13fc3d0d7ee9c250791_f.jpg', // 김치전 (레시피 7015957)
  s26: 'https://recipe1.ezmember.co.kr/cache/recipe/2022/08/25/8b21dda43e982661f663bb97f4e0c6851_f.jpg', // 바지락 칼국수 (레시피 6986322)
  s27: 'https://recipe1.ezmember.co.kr/cache/recipe/2024/11/16/084bcd63fa7b88fc2e32fa31deac20641_f.jpg', // 김치 담기 (레시피 7038713)
}
SAMPLE_COMBOS.forEach(c => c.dishes.forEach(d => { d.imageUrl = SAMPLE_PHOTO[d.id]; d.kind = '' }))