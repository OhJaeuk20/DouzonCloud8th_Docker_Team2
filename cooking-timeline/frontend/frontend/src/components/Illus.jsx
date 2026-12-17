// 첫 화면 그림 모음 (직접 그린 SVG, 외부 그림 · 사진 없음 → 저작권 걱정 없음)
// 사이트가 문서처럼 보이지 않게 배너 · 기능 카드 · 예시 조합 카드에 음식 그림을 넣음

// ── 음식 그림 (다른 그림 안에 x, y, 크기를 정해서 넣어 씀) ──
// 된장찌개 뚝배기
export const Stew = p => (
  <svg viewBox="0 0 160 120" {...p}>
    <path d="M58 22c-5 7 5 11 0 18M80 16c-5 7 5 11 0 18M102 22c-5 7 5 11 0 18" stroke="#ADB5BD" strokeWidth="4" strokeLinecap="round" fill="none" />
    <ellipse cx="80" cy="54" rx="60" ry="14" fill="#E8590C" /><ellipse cx="80" cy="54" rx="52" ry="10" fill="#F08C00" />
    <rect x="58" y="48" width="12" height="9" rx="2" fill="#FFF9DB" /><rect x="88" y="50" width="11" height="8" rx="2" fill="#FFF9DB" />
    <circle cx="76" cy="52" r="4" fill="#2F9E44" /><circle cx="104" cy="54" r="3" fill="#2F9E44" />
    <path d="M20 54c0 30 26 50 60 50s60-20 60-50" fill="#5C3D2E" />
    <rect x="10" y="50" width="16" height="8" rx="4" fill="#5C3D2E" /><rect x="134" y="50" width="16" height="8" rx="4" fill="#5C3D2E" />
  </svg>
)
// 제육볶음 접시
export const Pork = p => (
  <svg viewBox="0 0 160 120" {...p}>
    <ellipse cx="80" cy="78" rx="70" ry="26" fill="#fff" stroke="#DEE2E6" strokeWidth="3" />
    <ellipse cx="80" cy="74" rx="52" ry="17" fill="#C92A2A" />
    <path d="M46 70q10-10 22-2M70 66q12-8 22 2M96 70q10-8 20 2M58 80q10-6 20 0M86 80q10-6 22 0" stroke="#A61E1E" strokeWidth="5" strokeLinecap="round" fill="none" />
    <path d="M60 64l8-6M98 62l7-6" stroke="#2F9E44" strokeWidth="4" strokeLinecap="round" /><circle cx="84" cy="62" r="3" fill="#FFF3BF" />
  </svg>
)
// 계란말이 3조각
const Roll = ({ x, dot }) => (
  <g>
    <rect x={x} y="44" width="30" height="36" rx="8" fill="#FCC419" />
    <path d={`M${x + 15} 52a8 8 0 1 1-1 18`} stroke="#F59F00" strokeWidth="3" fill="none" />
    <circle cx={x + 10} cy="60" r="2" fill={dot} />
  </g>
)
export const Egg = p => (
  <svg viewBox="0 0 160 120" {...p}>
    <rect x="14" y="74" width="132" height="22" rx="11" fill="#fff" stroke="#DEE2E6" strokeWidth="3" />
    <Roll x={26} dot="#2F9E44" /><Roll x={64} dot="#E8590C" /><Roll x={102} dot="#2F9E44" />
  </svg>
)

// ── 첫 화면 배너 그림: 가스레인지 위 세 요리 + "72분 → 32분" 말풍선 ──
export function HeroStove({ before, after }) {
  return (
    <svg viewBox="0 0 560 400" className="yj-hero-svg" role="img" aria-label={`요리 3개를 따로 하면 ${before}, 같이 하면 ${after}`}>
      <circle cx="290" cy="210" r="180" fill="#D3F9D8" />
      {/* 가스레인지 */}
      <rect x="70" y="286" width="430" height="30" rx="10" fill="#495057" />
      <rect x="70" y="316" width="430" height="64" rx="8" fill="#868E96" />
      <circle cx="150" cy="350" r="9" fill="#ADB5BD" /><circle cx="285" cy="350" r="9" fill="#ADB5BD" /><circle cx="420" cy="350" r="9" fill="#ADB5BD" />
      {/* 세 요리 */}
      <Stew x="66" y="168" width="170" height="128" />
      <Pork x="214" y="190" width="160" height="120" />
      <Egg x="350" y="190" width="160" height="120" />
      {/* 말풍선: 특정 예시 숫자 대신 기능 한 줄 (어떤 요리든 된다는 느낌) */}
      <g transform="translate(300 52)">
        {/* 네모와 꼬리를 선 하나로 그려서 테두리가 끊기지 않음 */}
        <path d="M20 0H180A20 20 0 0 1 200 20V76A20 20 0 0 1 180 96H74L46 118L54 96H20A20 20 0 0 1 0 76V20A20 20 0 0 1 20 0Z" fill="#fff" stroke="#2B8A3E" strokeWidth="3" strokeLinejoin="round" />
        <text x="100" y="38" textAnchor="middle" fontSize="18" fontWeight="700" fill="#495057">요리 여러 개,</text>
        <text x="100" y="74" textAnchor="middle" fontSize="30" fontWeight="800" fill="#2B8A3E">한 번에!</text>
      </g>
    </svg>
  )
}

// ── 기능 카드 그림 ──
export const FeatTimeline = () => (
  <svg viewBox="0 0 200 130" aria-hidden="true">
    <rect x="20" y="22" width="160" height="88" rx="12" fill="#fff" />
    <rect x="34" y="38" width="40" height="12" rx="6" fill="#2B8A3E" /><rect x="80" y="40" width="70" height="8" rx="4" fill="#B2F2BB" />
    <rect x="60" y="60" width="30" height="12" rx="6" fill="#E8590C" /><rect x="96" y="62" width="50" height="8" rx="4" fill="#FFD8A8" />
    <rect x="90" y="82" width="44" height="12" rx="6" fill="#1971C2" /><rect x="140" y="84" width="20" height="8" rx="4" fill="#A5D8FF" />
    <line x1="118" y1="30" x2="118" y2="102" stroke="#E03131" strokeWidth="3" />
  </svg>
)
export const FeatSearch = () => (
  <svg viewBox="0 0 200 130" aria-hidden="true">
    <rect x="14" y="40" width="172" height="44" rx="22" fill="#fff" stroke="#1971C2" strokeWidth="3" />
    <text x="30" y="67" fontSize="13" fill="#495057">15분 안에 끝나는 반찬</text>
    <circle cx="164" cy="60" r="8" fill="none" stroke="#1971C2" strokeWidth="3" />
    <line x1="170" y1="66" x2="175" y2="71" stroke="#1971C2" strokeWidth="3" strokeLinecap="round" />
    <Egg x="70" y="80" width="60" height="45" />
  </svg>
)
export const FeatFridge = () => (
  <svg viewBox="0 0 200 130" aria-hidden="true">
    <rect x="62" y="14" width="76" height="104" rx="12" fill="#fff" stroke="#7048E8" strokeWidth="3" />
    <line x1="62" y1="52" x2="138" y2="52" stroke="#7048E8" strokeWidth="3" />
    <rect x="126" y="28" width="5" height="14" rx="2" fill="#7048E8" /><rect x="126" y="62" width="5" height="16" rx="2" fill="#7048E8" />
    <circle cx="84" cy="80" r="10" fill="#FCC419" /><rect x="98" y="72" width="22" height="16" rx="4" fill="#E8590C" />
    <path d="M80 100h40" stroke="#2F9E44" strokeWidth="6" strokeLinecap="round" />
    <circle cx="164" cy="34" r="16" fill="#FFF0F6" stroke="#E64980" strokeWidth="3" />
    <path d="M164 26v16M156 34h16" stroke="#E64980" strokeWidth="3" strokeLinecap="round" />
  </svg>
)

// ── 예시 조합 카드 그림 (SAMPLE_COMBOS 순서: 집밥 한 상 / 주말 브런치 / 손님 초대상) ──
const ComboHome = () => (
  <svg viewBox="0 0 300 130" aria-hidden="true">
    <Stew x="0" y="18" width="110" height="84" /><Pork x="96" y="26" width="110" height="84" /><Egg x="190" y="26" width="110" height="84" />
  </svg>
)
const ComboBrunch = () => (
  <svg viewBox="0 0 300 130" aria-hidden="true">
    <ellipse cx="80" cy="84" rx="62" ry="22" fill="#fff" stroke="#DEE2E6" strokeWidth="3" />
    <path d="M40 78q20-26 40 0q20-26 40 0" stroke="#FAB005" strokeWidth="7" fill="none" strokeLinecap="round" />
    <path d="M46 88q18-20 36 0q18-20 36 0" stroke="#F59F00" strokeWidth="6" fill="none" strokeLinecap="round" />
    <circle cx="74" cy="74" r="5" fill="#C92A2A" /><circle cx="100" cy="82" r="4" fill="#2F9E44" />
    <path d="M160 60h70v30c0 14-14 24-35 24s-35-10-35-24z" fill="#fff" stroke="#DEE2E6" strokeWidth="3" />
    <ellipse cx="195" cy="62" rx="33" ry="8" fill="#FFA94D" />
    <circle cx="252" cy="86" r="26" fill="#D3F9D8" /><circle cx="244" cy="80" r="7" fill="#51CF66" /><circle cx="260" cy="92" r="6" fill="#FA5252" /><circle cx="258" cy="76" r="5" fill="#FCC419" />
  </svg>
)
const ComboGuest = () => (
  <svg viewBox="0 0 300 130" aria-hidden="true">
    <path d="M20 70c0 30 24 46 56 46s56-16 56-46" fill="#343A40" />
    <ellipse cx="76" cy="70" rx="56" ry="13" fill="#862E9C" />
    <rect x="50" y="58" width="22" height="14" rx="5" fill="#5F3DC4" /><rect x="80" y="60" width="24" height="12" rx="5" fill="#5F3DC4" />
    <ellipse cx="190" cy="88" rx="44" ry="18" fill="#fff" stroke="#DEE2E6" strokeWidth="3" />
    <path d="M160 84q15-14 30 0t30 0M164 92q14-12 28 0t28 0" stroke="#868E96" strokeWidth="4" fill="none" strokeLinecap="round" />
    <circle cx="178" cy="80" r="4" fill="#FA5252" /><circle cx="200" cy="82" r="4" fill="#40C057" />
    <path d="M244 80h44v22c0 10-10 16-22 16s-22-6-22-16z" fill="#fff" stroke="#DEE2E6" strokeWidth="3" />
    <ellipse cx="266" cy="82" rx="20" ry="5" fill="#2B8A3E" />
  </svg>
)
export const COMBO_PICS = [ComboHome, ComboBrunch, ComboGuest]

// 그림이 따로 없는 조합용: 그릇 3개 (그릇 안 음식 색 = 조합의 colors)
export const ComboBowls = ({ colors = ['#E8590C', '#2F9E44', '#FCC419'] }) => (
  <svg viewBox="0 0 300 130" aria-hidden="true">
    {colors.slice(0, 3).map((c, k) => (
      <g key={k} transform={`translate(${20 + k * 92} 34)`}>
        <path d="M6 30c0 26 18 42 40 42s40-16 40-42" fill="#fff" stroke="#DEE2E6" strokeWidth="3" />
        <ellipse cx="46" cy="30" rx="40" ry="10" fill={c} stroke="#DEE2E6" strokeWidth="2" />
        <path d="M30 12c-4 5 4 8 0 13M46 8c-4 5 4 8 0 13M62 12c-4 5 4 8 0 13" stroke="#CED4DA" strokeWidth="3" strokeLinecap="round" fill="none" />
      </g>
    ))}
  </svg>
)