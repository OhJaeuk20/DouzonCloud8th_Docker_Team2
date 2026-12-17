// 레시피 상세 (UI v3): 재료 · 양 · 오늘 시세 · 재료비 · 영양. 조리 순서는 원문(만개의레시피)에서
import { Link, useParams, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useApi, State, won, num, costOk } from '../components/ui'
import { Panel, PriceBadge, Photo, Source, wonUnit, fmtPct } from '../components/v3'
import { AteButton } from '../components/Meal'
import { RecipeFacts, PairIngredients } from '../components/Facts'
import { dishPic } from '../components/dn'
import { AddToTimeline } from '../components/Basket'

const REL = { REL_A: ['A', '양이 거의 다 정량이에요 · 따라 하기 쉬움'], REL_B: ['B', '대부분 정량이에요'], REL_C: ['C', "'약간' 같은 표기가 섞여 있어요"], REL_D: ['D', '양 표기가 모호해요'] }
const views = n => (n == null ? '-' : n >= 10000 ? `${(n / 10000).toFixed(1)}만` : n.toLocaleString())

export default function RecipeDetail() {
  const { id } = useParams()
  const nav = useNavigate()
  const { data: r, loading, error } = useApi(() => api.recipe(id), [id])
  const main = r?.ingredients.filter(l => !l.seas) || []
  const ids = main.filter(l => l.iid).map(l => l.iid)
  // 레시피를 쓴 사람이 나눈 묶음 순서 그대로 ([재료] · [양념] · [고사리 밑간 재료] …)
  const groups = []
  for (const l of r?.ingredients || []) { const g = l.grp || l.group || '[재료]'; const last = groups.at(-1); if (last && last[0] === g) last[1].push(l); else groups.push([g, [l]]) }
  // 조리 순서: 상세 응답에 steps 가 있으면 그대로 쓰고, 없을 때만 따로 부름
  const steps = useApi(() => (!r ? Promise.resolve(null) : r.steps?.length ? Promise.resolve({ steps: r.steps }) : api.recipeSteps(id)), [id, r ? r.steps?.length ?? 0 : -1])
  // 재료 시세 · 재료비는 뺌 (이번 프로젝트는 가격 데이터를 수집하지 않음)
  const rel = REL[r?.reliability]
  return (
    <div className="v3-page">
      <button type="button" className="v3-back" onClick={() => (window.history.length > 1 ? nav(-1) : nav('/recipes'))}>
        <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5L8 12L15 19" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>이전 화면으로
      </button>
      <State loading={loading} error={error}>
        {r && (
          <div className="v3-detail">
            <div className="v3-detail-left">
              {/* 레시피 사진이 없으면 요리 종류별 예시 사진 (목록·검색과 같은 사진) */}
              <div className="v3-photo-wrap">
                <Photo src={r.imageUrl || dishPic(r.kind)} alt={r.title} className="big" label={r.imageUrl ? '사진: 만개의레시피' : '예시 사진'} />
                {!r.imageUrl && <span className="dn-thumb-ex">예시 사진</span>}
              </div>
              <div>
                <span className="v3-kicker">{r.menuId ? <Link to={`/menus/${r.menuId}`}>{r.menu}</Link> : '메뉴 미분류'} · {r.dishType || '기타'}</span>
                <h1 className="v3-h1">{r.title}</h1>
              </div>
              {r.intro && <p className="v3-say v3-intro">{r.intro}</p>}
              <div className="v3-chips">
                {r.servings && <span className="v3-tag plain">{r.servings}인분</span>}
                {r.cookMin && <span className="v3-tag plain">{r.cookMin}분 이내</span>}
                {r.difficulty && <span className="v3-tag plain">{r.difficulty}</span>}
                <span className="v3-tag plain">조회 {views(r.views)}</span>
                {r.rating && <span className="v3-tag plain">★ {r.rating}</span>}
                {rel && <span className="v3-tag">신뢰도 {rel[0]} · {rel[1]}</span>}
              </div>
              {r.tastes.length > 0 && <div className="v3-chips">{r.tastes.slice(0, 6).map(t => <span key={t} className="v3-tag plain">#{t}</span>)}</div>}
              <a className="v3-cta" href="#steps" onClick={e => { e.preventDefault(); document.querySelector('.v3-steps, #steps')?.scrollIntoView({ behavior: 'smooth' }) }}>조리 순서 보기</a>
              <AddToTimeline id={r.id} title={r.title} imageUrl={r.imageUrl} kind={r.kind} className="yj-add-big" />
              <AteButton recipeId={r.id} name={r.title} />
              <a className="v3-more" href={r.sourceUrl} target="_blank" rel="noreferrer">만개의레시피 원문 열기 ↗</a>
            </div>

            <div className="v3-detail-right">
              <RecipeFacts r={r} />
              <Panel title="재료" sub={`${r.ingredients.length}가지 · 레시피에 적힌 그대로`}>
                {groups.map(([g, lines]) => (
                  <div key={g} className="v3-ing-group">
                    <h3 className="v3-h3">{g.replace(/^\[|\]$/g, '') || '재료'}</h3>
                    <ul className="v3-ing">
                      {lines.map(l => (
                        <li key={l.seq}>
                          <span className="v3-ing-name">{l.rawName || l.raw}{l.seas && <em>양념</em>}</span>
                          <span className="v3-ing-amt">{l.amount || '-'}{l.grams && !/^\s*[\d.]+\s*g\s*$/i.test(l.amount || '') ? <small> ≈{num(l.grams)}g</small> : null}</span>
                          <span className="v3-ing-std">{l.iid ? l.std : <span className="muted">사전 없음</span>}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
                <PairIngredients names={[...new Set(main.filter(l => l.iid).map(l => l.std))]} title="이 레시피 재료와 자주 같이 쓰는 재료" />
                <Source>오른쪽은 집에 있는 재료인지 확인할 때 쓰는 이름이에요. 예: '달걀'과 '계란'은 같은 재료로 봐요.</Source>
              </Panel>

              <Panel title="조리 순서" sub="만개의레시피 원문 · 작성자 저작물">
                <State loading={steps.loading} error={steps.error}>
                  {steps.data?.steps?.length > 0 ? (
                    <ol className="v3-steps">
                      {steps.data.steps.map(st => (
                        <li key={st.no}>
                          <span className="v3-step-no">{st.no}</span>
                          <div className="v3-step-body">
                            <p>{st.text}</p>
                          </div>
                        </li>
                      ))}
                    </ol>
                  ) : <p className="v3-help">{steps.data?.error || '작성자가 조리 순서를 적지 않은 레시피예요.'} <a href={r.sourceUrl} target="_blank" rel="noreferrer">원문에서 보기 ↗</a></p>}
                  {steps.data?.tips?.length > 0 && <div className="v3-tip green">{steps.data.tips.map((t, i) => <span key={i}>{t}</span>)}</div>}
                </State>
                <Source>조리 순서는 만개의레시피 작성자의 저작물이에요 (수업용 · 내부망). 단계 사진은 원문에서 보세요. <a href={r.sourceUrl} target="_blank" rel="noreferrer">원문 보기 ↗</a></Source>
              </Panel>
            </div>
          </div>
        )}
      </State>
    </div>
  )
}
