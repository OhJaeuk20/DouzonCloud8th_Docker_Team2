// 요리조리 글자 로고: 글자를 선으로 직접 그림
// 요 = ㅇ 위에 요리사 모자 / 첫 번째 리 = ㅣ 획이 칼 / 마지막 리 = ㅣ 획이 포크
// 칼 · 포크도 글자와 같은 초록 (칼날만 연한 초록으로 칼인 게 보이게)
// 모자 테두리: 같은 모양을 갈색으로 두껍게 그린 뒤 흰색으로 덮어서 바깥선만 남김
const HAT = (
  <>
    <circle cx="27" cy="-17" r="10" /><circle cx="40" cy="-26" r="13" /><circle cx="54" cy="-17" r="10" />
    <path d="M26 -14 H55 L53 8 Q40 12 28 8z" />
  </>
)

export default function Wordmark({ height = 40, label = '요리조리' }) {
  return (
    <svg height={height} width={height * 340 / 150} viewBox="0 -48 340 150" role="img" aria-label={label}>
      {/* 글자 획 (초록) */}
      <g fill="none" stroke="#2B8A3E" strokeWidth="12" strokeLinejoin="miter">
        <circle cx="40" cy="28" r="17" />                                  {/* 요: ㅇ */}
        <path d="M28 52V72M52 52V72M6 78H74" />                             {/* 요: ㅛ */}
        <path d="M90 12H128V43H92V72H132" />                                 {/* 리: ㄹ */}
        <path d="M174 12H226M200 14L172 46M200 14L228 46M200 52V72M166 78H234" /> {/* 조 */}
        <path d="M250 12H288V43H252V72H292" />                               {/* 리: ㄹ */}
      </g>
      {/* ㅇ 위 요리사 모자 (살짝 기울임) */}
      <g transform="rotate(-10 40 8)">
        <g fill="#5C3D2E" stroke="#5C3D2E" strokeWidth="6" strokeLinejoin="round">{HAT}</g>
        <g fill="#fff">{HAT}</g>
        <path d="M33 -11 Q36 -18 41 -17 M47 -9 Q50 -15 54 -14" fill="none" stroke="#DEE2E6" strokeWidth="2.4" strokeLinecap="round" />
        <path d="M28 -3 Q40 1 54 -3" fill="none" stroke="#5C3D2E" strokeWidth="2.4" />
      </g>
      {/* 첫 번째 리의 ㅣ = 칼 (칼날 연한 초록, 손잡이 초록) */}
      <path d="M144 0q16 6 16 34v14h-16z" fill="#B2DFBC" stroke="#2B8A3E" strokeWidth="3" strokeLinejoin="round" />
      <rect x="143" y="48" width="13" height="48" rx="4" fill="#2B8A3E" />
      {/* 마지막 리의 ㅣ = 포크 (초록) */}
      <path d="M302 0v20q0 12 11 12t11-12V0M313 0v22" stroke="#2B8A3E" strokeWidth="5" fill="none" strokeLinecap="round" />
      <rect x="307" y="30" width="12" height="66" rx="4" fill="#2B8A3E" />
    </svg>
  )
}
