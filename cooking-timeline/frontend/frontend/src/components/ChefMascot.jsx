// 요리조리 캐릭터 "시계 요리사" (전신): 시계 얼굴 + 요리사 모자 + 왼손 포크 · 오른손 나이프
// "요리 시간을 줄여 준다" 는 서비스 뜻을 담음. 직접 그린 SVG 라 외부 그림 · 저작권 걱정 없음
export default function ChefMascot({ size = 200, className = '' }) {
  return (
    <svg className={className} width={size} height={size * 280 / 240} viewBox="0 0 240 280" role="img" aria-label="포크와 나이프를 든 시계 요리사">
      {/* 몸 (요리사 옷) */}
      <path d="M78 176c0-18 18-30 42-30s42 12 42 30v52c0 10-8 16-18 16H96c-10 0-18-6-18-16z" fill="#fff" stroke="#DEE2E6" strokeWidth="3" />
      <circle cx="108" cy="190" r="4" fill="#2B8A3E" /><circle cx="132" cy="190" r="4" fill="#2B8A3E" />
      <circle cx="108" cy="210" r="4" fill="#2B8A3E" /><circle cx="132" cy="210" r="4" fill="#2B8A3E" />
      <path d="M104 150l16 14 16-14" fill="#2B8A3E" />
      {/* 다리 · 신발 */}
      <rect x="96" y="238" width="18" height="24" rx="6" fill="#495057" /><rect x="126" y="238" width="18" height="24" rx="6" fill="#495057" />
      <ellipse cx="102" cy="264" rx="16" ry="7" fill="#212529" /><ellipse cx="138" cy="264" rx="16" ry="7" fill="#212529" />
      {/* 왼팔 + 포크 */}
      <path d="M82 178q-24 -6 -30 -34" stroke="#fff" strokeWidth="16" strokeLinecap="round" fill="none" />
      <rect x="48" y="62" width="6" height="74" rx="3" fill="#868E96" />
      <path d="M40 60v16q0 10 11 10t11-10V60" stroke="#868E96" strokeWidth="5" fill="none" strokeLinecap="round" />
      <line x1="51" y1="60" x2="51" y2="78" stroke="#868E96" strokeWidth="5" strokeLinecap="round" />
      <circle cx="51" cy="140" r="11" fill="#FFD8A8" />
      {/* 오른팔 + 나이프 */}
      <path d="M158 178q24 -6 30 -34" stroke="#fff" strokeWidth="16" strokeLinecap="round" fill="none" />
      <rect x="186" y="96" width="7" height="40" rx="3" fill="#495057" />
      <path d="M186 98V56q14 6 14 26v16z" fill="#ADB5BD" />
      <circle cx="189" cy="140" r="11" fill="#FFD8A8" />
      {/* 시계 얼굴 */}
      <circle cx="120" cy="104" r="52" fill="#fff" stroke="#2B8A3E" strokeWidth="7" />
      <g stroke="#ADB5BD" strokeWidth="3" strokeLinecap="round">
        <line x1="120" y1="58" x2="120" y2="66" /><line x1="120" y1="142" x2="120" y2="150" />
        <line x1="74" y1="104" x2="82" y2="104" /><line x1="158" y1="104" x2="166" y2="104" />
      </g>
      <line x1="120" y1="86" x2="120" y2="68" stroke="#212529" strokeWidth="4" strokeLinecap="round" />
      <line x1="120" y1="86" x2="134" y2="78" stroke="#E03131" strokeWidth="3" strokeLinecap="round" />
      <circle cx="120" cy="86" r="4" fill="#212529" />
      <circle cx="102" cy="108" r="5.5" fill="#212529" /><circle cx="138" cy="108" r="5.5" fill="#212529" />
      <circle cx="104" cy="106" r="1.8" fill="#fff" /><circle cx="140" cy="106" r="1.8" fill="#fff" />
      <path d="M106 124q14 12 28 0" stroke="#212529" strokeWidth="4" strokeLinecap="round" fill="#FFA8A8" />
      <circle cx="92" cy="122" r="6" fill="#FFA8A8" opacity=".8" /><circle cx="148" cy="122" r="6" fill="#FFA8A8" opacity=".8" />
      {/* 요리사 모자 */}
      <path d="M84 56a16 16 0 0 1 8-28 20 20 0 0 1 28-12 20 20 0 0 1 28 12 16 16 0 0 1 8 28z" fill="#fff" stroke="#DEE2E6" strokeWidth="3" />
      <rect x="86" y="50" width="68" height="14" rx="4" fill="#fff" stroke="#DEE2E6" strokeWidth="3" />
    </svg>
  )
}
