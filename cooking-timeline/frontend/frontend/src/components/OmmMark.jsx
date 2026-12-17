// 요리조리 로고: 둥근 네모 안에 길이가 다른 막대 3줄 = 요리 3개를 동시에 굴리는 타임라인
// (파일 이름은 옛 OMM 코드가 불러 쓰는 곳이 많아 그대로 둠)
export default function OmmMark({ size = 56, className = '' }) {
  return (
    <svg className={`omm-mark ${className}`} width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      <rect x="2" y="2" width="44" height="44" rx="12" fill="#2B8A3E" />
      <rect x="10" y="12" width="22" height="6" rx="3" fill="#fff" />
      <rect x="16" y="21" width="22" height="6" rx="3" fill="#FFD8A8" />
      <rect x="10" y="30" width="16" height="6" rx="3" fill="#B2F2BB" />
    </svg>
  )
}
