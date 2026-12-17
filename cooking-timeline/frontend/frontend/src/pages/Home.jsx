// 요리조리 첫 화면 (서비스 소개형): 큰 배너 + 시간표 미리보기 → 핵심 기능 3개 → 원리 3단계 → 예시 조합 → 문장 검색
// 백엔드가 없어도 보이도록, 숫자와 시간표는 예시 조합(src/timeline.js 의 SAMPLE_COMBOS)을 브라우저에서 계산한 값
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { SAMPLE_COMBOS, schedule, fmtMin } from '../timeline'
import { DISH_COLORS, FEATURES } from '../config'
import SearchBox, { SENTENCES, searchTo } from '../components/SearchBox'
import { HeroStove, FeatTimeline, FeatSearch, FeatFridge, COMBO_PICS, ComboBowls } from '../components/Illus'

// 작은 시간표: 요리마다 한 줄, 진한 칸 = 손으로 하는 일, 연한 칸 = 기다리는 일
function MiniGantt({ dishes, plan }) {
  const pos = m => `${(m / plan.total) * 100}%`
  return (
    <div className="yj-mini" role="img" aria-label="예시 조합의 조리 시간표">
      {dishes.map((d, di) => (
        <div className="yj-mini-row" key={d.id} style={{ '--c': DISH_COLORS[di] }}>
          <span className="yj-mini-name">{d.title}</span>
          <div className="yj-mini-track">
            {plan.blocks.filter(b => b.dish === di).map(b => (
              <i key={b.no} className={b.type} style={{ left: pos(b.start), width: pos(b.min) }} title={`${b.start}~${b.end}분 · ${b.text}`} />
            ))}
          </div>
        </div>
      ))}
      <div className="yj-mini-axis"><span>0분</span><span>{fmtMin(plan.total)}</span></div>
    </div>
  )
}

export default function Home() {
  // 예시 조합마다 시간표를 미리 계산 (첫 번째 조합은 배너의 미리보기에 사용)
  const combos = SAMPLE_COMBOS.map((c, i) => ({ ...c, i, plan: schedule(c.dishes) }))   // i = 원래 번호 (타임라인 ?combo= 와 그림에 씀)
  const first = combos[0]                                    // 배너 문장은 항상 '집밥 한 상' 기준
  // 예시 조합: 새로고침마다 무작위 3개 (백엔드 레시피 API 가 붙으면 실제 레시피 무작위로 바꿀 예정)
  const [picks] = useState(() => [...combos].sort(() => Math.random() - .5).slice(0, 3))

  // '문장으로 찾기' 카드: 누르면 예시 문장의 결과를 바로 보여 줌. 첫 화면을 열 때마다 예시 4개 중 하나를 고름
  const [sample] = useState(() => SENTENCES[Math.floor(Math.random() * SENTENCES.length)])

  return (
    <div className="yj-home">
      {/* 1. 큰 배너: 무엇을 하는 사이트인지 한 문장 + 시간표 미리보기 */}
      <section className="yj-bleed yj-hero">
        <div className="yj-in">
          <div className="yj-hero-txt">
            <span className="yj-eyebrow">병렬 조리 타임라인</span>
            <h1>요리 <em>여러 가지</em>,<br />한 번에 끝내는 순서</h1>
            <p>
              따로 하면 {fmtMin(first.plan.sequential)}, 같이 하면 <b>{fmtMin(first.plan.total)}</b>.<br />
              끓이고 재우는 동안 다음 요리를 시작하도록 순서를 짜 드려요.
            </p>
            {/* 큰 검색창: 첫 화면에서 바로 검색 (헤더 검색창과 같은 기능) */}
            <div className="yj-hero-search"><SearchBox big /></div>
            <div className="yj-hero-btns">
              <Link to="/timeline" className="dn-btn big">타임라인 만들기</Link>
              <a href="#combos" className="dn-btn line big">예시 조합 보기</a>
            </div>
          </div>
          {/* 오른쪽: 가스레인지 위 세 요리 그림 + "따로 → 같이" 말풍선 (누르면 타임라인) */}
          <Link to="/timeline" className="yj-hero-art" aria-label="병렬 조리 타임라인 만들기">
            <HeroStove before={fmtMin(first.plan.sequential)} after={fmtMin(first.plan.total)} />
          </Link>
        </div>
      </section>

      {/* 2. 핵심 기능 3개 */}
      <section className="yj-bleed yj-band">
        <div className="yj-in yj-feat">
          <Link to="/timeline">
            <i className="yj-pic p1"><FeatTimeline /></i>
            <em>메인 기능</em><b>병렬 조리 타임라인</b>
            <span>여러 요리를 동시에 만드는 순서를 시간표로 보여 줘요 (최대 3개)</span><u>타임라인 만들기 ›</u>
          </Link>
          <Link to={searchTo(sample)}>
            <i className="yj-pic p2"><FeatSearch /></i>
            <em>검색</em><b>문장으로 찾기</b>
            <span>“15분 안에 끝나는 반찬” 처럼 원하는 걸 문장으로 적어서 찾아요</span><u>검색해 보기 ›</u>
          </Link>
          <Link to="/fridge">
            <i className="yj-pic p3"><FeatFridge /></i>
            <em>냉장고</em><b>부족 재료 찾기</b>
            <span>가진 재료를 고르면 더 사야 할 재료를 알려 줘요</span><u>재료 고르기 ›</u>
          </Link>
        </div>
      </section>

      {/* 3. 왜 시간이 줄어드나 (원리 3단계) */}
      <section className="yj-sec">
        <h2>왜 시간이 줄어드나요?</h2>
        <p className="yj-sec-sub">요리 시간의 절반은 불 앞에서 기다리는 시간이에요. 그 시간에 다른 요리를 끼워 넣어요.</p>
        <ol className="yj-how">
          <li><i>1</i><b>같이 만들 요리 고르기</b><span>한 번에 최대 3개까지. 레시피를 검색해 담거나 예시 조합으로 바로 볼 수 있어요.</span></li>
          <li><i>2</i><b>손으로 하는 일 · 기다리는 일 나누기</b><span>썰기 · 볶기는 손이 묶이고, 끓이기 · 재우기는 손이 비어요.</span></li>
          <li><i>3</i><b>기다리는 동안 다음 요리 시작</b><span>겹치지 않게 순서를 짜서 한 장의 시간표로 보여 줘요.</span></li>
        </ol>
      </section>

      {/* 4. 예시 조합 */}
      <section className="yj-sec" id="combos">
        <h2>예시 조합으로 바로 보기</h2>
        <p className="yj-sec-sub">조합을 누르면 시간표와 순서가 바로 나와요.</p>
        <div className="yj-combos">
          {picks.map(c => {
            const i = c.i
            return (
            <Link key={c.name} to={`/timeline?combo=${i}`} className="yj-combo">
              {/* 조합 사진: public/combos/combo-<번호>.jpg (Pexels 무료 사진, 출처는 푸터). 못 불러오면 사진만 숨김 */}
              <i className={`yj-pic yj-photo q${(i % 3) + 1}`}>
                <img src={`/combos/combo-${i}.jpg`} alt={`${c.name} 예시 사진`} loading="lazy"
                  onError={e => { e.currentTarget.style.display = 'none' }} />
              </i>
              <div className="yj-combo-h"><b>{c.name}</b><span>{c.desc}</span></div>
              <MiniGantt dishes={c.dishes} plan={c.plan} />
              <dl>
                <div><dt>따로 만들면</dt><dd>{fmtMin(c.plan.sequential)}</dd></div>
                <div className="on"><dt>같이 만들면</dt><dd>{fmtMin(c.plan.total)}</dd></div>
                <div className="save"><dt>줄어드는 시간</dt><dd>{fmtMin(Math.max(0, c.plan.saved))}</dd></div>
              </dl>
            </Link>
            )
          })}
        </div>
      </section>

      {/* 5. 문장 검색 */}
      <section className="yj-bleed yj-band">
        <div className="yj-in yj-ask">
          <div>
            <h2>무엇을 만들지 아직 못 정했다면</h2>
            <p>상황을 문장으로 적으면 어울리는 메뉴를 찾아 드려요.</p>
          </div>
          <div className="yj-ask-chips">
            {SENTENCES.map(s => <Link key={s} to={searchTo(s)}>“{s}”</Link>)}
            {FEATURES.legacyPages ? <Link to="/menu" className="more">조건 골라 추천받기 ›</Link> : <Link to="/recipes" className="more">레시피 전체 보기 ›</Link>}
          </div>
        </div>
      </section>
    </div>
  )
}
