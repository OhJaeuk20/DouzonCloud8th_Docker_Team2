// 요리 이름에 맞는 사진용 레시피 고르기 (음식 월드컵)
//   예전에는 "이름이 들어간 것 중 조회수 1등"이라 쌈장 → 참치두부쌈장, 제육볶음 → 볶음밥 사진이 나왔음
//   지금은 제목에서 꾸미는 말(만들기 · 레시피 등)을 지우고, 남은 글자가 요리 이름과 가장 똑같은 레시피를 고름. 같으면 조회수가 많은 것
const FILLER = /황금\s?레시피|레시피|만드는\s?(방?법)|만들기|만들어\s?먹기|끓이는\s?법|끓이기|담그는\s?법|담그기|담기|하는\s?법|초간단|간단하게|간단한?|손쉬운|쉬운|쉽게|맛있게|맛있는|진짜|정말|홈메이드|수제|집에서|엄마표|백종원표?|기본/g
const flat = s => String(s || '').toLowerCase().replace(/[^0-9a-z가-힣]/g, '')
const bare = s => flat(String(s || '').replace(FILLER, ' '))

// 백엔드 검색은 한 글자로는 못 찾아서, 한 글자 이름은 대표 요리로 바꿔 검색함
const ONE = { 밥: '볶음밥', 떡: '가래떡', 죽: '야채죽', 청: '레몬청', 잼: '딸기잼', 칩: '감자칩', 국: '된장국', 탕: '갈비탕', 찜: '갈비찜', 전: '김치전', 빵: '식빵', 면: '비빔면', 쌈: '양배추쌈', 회: '육회' }
export const queryOf = name => ONE[name] || name

// 제목만으로는 사진이 어색한 요리는 눈으로 보고 고른 레시피 번호를 지정 (검색 결과에 없으면 아래 규칙대로 고름)
const PIN = { 쌈장: 6967866, 짜장면: 7035804, 밥: 7056568, 떡: 7055945, 청: 6995816 }

// 이름에서 얼마나 벗어났나: 0 = 똑같음, 클수록 다른 요리, null = 쓰지 않음
export function distance(title, name) {
  const n = flat(name), all = bare(title)
  if (!n || !all.includes(n)) return null
  if (all === n) return 0
  // 우리말은 뒤에 오는 말이 요리 종류 (우렁쌈장 = 쌈장, 쌈장볶음 = 볶음) → 이름으로 끝나는 제목을 먼저, 짧을수록 먼저
  if (all.endsWith(n)) return all.length - n.length
  // 제목에 요리가 여러 개 적혀 있으면 그중 하나가 이름과 맞는지 봄 (다른 요리 사진일 수 있어서 뒤로)
  const parts = String(title).split(/[,/#()[\]{}&+|~!?.:*'"‘’“”]+/).map(bare)
  if (parts[0] === n || parts.find(Boolean) === n) return 12 + all.length / 10
  if (parts.some(p => p.endsWith(n))) return 25 + all.length / 10
  // 이름이 중간에만 들어 있으면 다른 요리일 때가 많아서 (순두부장 → 순두부장비빔밥) 긴 이름만 인정
  return n.length >= 5 ? 60 + all.length / 10 : null
}

export function pickRecipe(items, name) {
  const pinned = (items || []).find(x => x.imageUrl && PIN[name] && Number(x.id) === PIN[name])
  if (pinned) return pinned
  return (items || [])
    .filter(x => x.imageUrl)
    .map(x => ({ x, d: distance(x.title, name) }))
    .filter(o => o.d != null)
    .sort((a, b) => a.d - b.d || (b.x.views || 0) - (a.x.views || 0))[0]?.x || null
}
