// 음식 월드컵: 요리 두 개 중 더 먹고 싶은 걸 계속 골라 1등을 뽑음 (8002 /api/v1/worldcup/games)
//   시작 POST games {round_size} → 고르기 POST games/{번호}/pick → 마지막에 champion 이 옴. 대진과 진행은 백엔드가 기억함
//   주소에 ?g=게임번호 를 붙여 두어서 새로고침해도 하던 곳부터 이어짐
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { Thumb } from '../components/dn'
import { useApi } from '../components/ui'
import { AddToTimeline } from '../components/Basket'
import { pickRecipe, queryOf } from '../dishPhoto'

const SIZES = [8, 16, 32]                          // 백엔드는 4강도 되지만 너무 짧아서 뺌
const roundName = n => (n === 2 ? '결승' : `${n}강`)

// 백엔드가 요리 사진(image_url)을 비워서 주므로, 제목이 요리 이름과 가장 똑같은 우리 레시피의 사진을 씀 (고르는 규칙: dishPhoto.js)
// 한 번 찾은 요리는 기억해 두고 다시 찾지 않음
const found = new Map()
function findRecipe(name) {
  if (!found.has(name)) {
    const p = api.searchRecipes({ q: queryOf(name), page: 1, size: 50 }).then(r => pickRecipe(r.items, name))
    p.catch(() => found.delete(name))              // 실패하면 다음에 다시 찾음
    found.set(name, p)
  }
  return found.get(name)
}
// undefined = 찾는 중, null = 없음
function useRecipeOf(dish) {
  const [got, setGot] = useState({ name: null, r: undefined })
  useEffect(() => {
    if (!dish) return
    let on = true
    findRecipe(dish.name).then(r => on && setGot({ name: dish.name, r }), () => on && setGot({ name: dish.name, r: null }))
    return () => { on = false }
  }, [dish?.name])  // eslint-disable-line react-hooks/exhaustive-deps
  return got.name === dish?.name ? got.r : undefined
}
function DishPhoto({ dish, recipe }) {
  const src = dish.image_url || recipe?.imageUrl
  if (!src && recipe === undefined) return <div className="dn-thumb yj-wc-wait" aria-hidden="true" />
  return <Thumb key={src} src={src} alt="" />
}

function Choice({ dish, state, disabled, onPick }) {
  const recipe = useRecipeOf(dish)
  return (
    <button type="button" className={`yj-wc-card ${state}`} disabled={disabled} onClick={onPick}>
      <DishPhoto dish={dish} recipe={recipe} />
      <b>{dish.name}</b>
    </button>
  )
}

function Champion({ dish, onAgain }) {
  const recipe = useRecipeOf(dish)
  return (
    <section className="yj-wc-champ">
      <span>오늘의 1등</span>
      <h2>{dish.name}</h2>
      <DishPhoto dish={dish} recipe={recipe} />
      <div className="yj-wc-btns">
        <Link className="dn-btn" to={`/recipes?q=${encodeURIComponent(dish.name)}`}>{dish.name} 레시피 보기</Link>
        {recipe && <AddToTimeline id={recipe.id} title={recipe.title} imageUrl={recipe.imageUrl} kind={recipe.kind ?? recipe.dishType} />}
        <button type="button" className="dn-btn line" onClick={onAgain}>다시 하기</button>
      </div>
      {recipe && <p className="yj-note">사진 레시피: <Link to={`/recipes/${recipe.id}`}>{recipe.title}</Link> (만개의레시피)</p>}
    </section>
  )
}

// 인기 순위: 지금까지 모두가 고른 결과 (순서는 백엔드가 준 그대로). 통계를 못 받아도 게임은 할 수 있게 조용히 숨김
const TOP = 10
function RankRow({ d, no }) {
  const recipe = useRecipeOf(d)
  const rate = Math.round((d.win_rate || 0) * 100)
  return (
    <li>
      <b className="no">{no}</b>
      <DishPhoto dish={d} recipe={recipe} />
      <Link to={`/recipes?q=${encodeURIComponent(d.name)}`}>{d.name}</Link>
      <span className="champ">우승 <strong>{d.champion_count}</strong>번</span>
      <span className="rate">
        <em>승률 <strong>{rate}%</strong> <small>({d.matches}번 중 {d.wins}번 이김)</small></em>
        <i aria-hidden="true"><u style={{ width: `${rate}%` }} /></i>
      </span>
    </li>
  )
}
function Ranking() {
  const { data } = useApi(() => api.worldcupStats(), [])
  const [all, setAll] = useState(false)
  if (!Array.isArray(data) || !data.length) return null
  return (
    <section className="yj-wc-rank">
      <h2>인기 요리 순위</h2>
      <p>지금까지 월드컵에서 고른 결과예요. 5번 이상 대결한 요리만 나와요.</p>
      <ol>{(all ? data : data.slice(0, TOP)).map((d, i) => <RankRow key={d.dish_id} d={d} no={i + 1} />)}</ol>
      {!all && data.length > TOP && <div className="yj-vmore"><button type="button" className="dn-btn line" onClick={() => setAll(true)}>전체 {data.length}개 보기</button></div>}
    </section>
  )
}

export default function Worldcup() {
  const [sp, setSp] = useSearchParams()
  const gid = sp.get('g')
  const [game, setGame] = useState(null)
  const [busy, setBusy] = useState(false)
  const [picked, setPicked] = useState(null)       // 방금 고른 요리 번호 (잠깐 강조해서 보여 줌)
  const [msg, setMsg] = useState('')
  const lock = useRef(false)                       // 두 번 눌러서 다음 대결까지 골라지는 것 방지

  // 새로고침했거나 주소로 바로 들어왔으면 하던 게임을 불러옴
  useEffect(() => {
    if (!gid) { setGame(null); return }
    if (String(game?.game_id) === gid) return
    let on = true
    api.worldcupGet(gid).then(g => on && setGame(g), () => { if (on) { setMsg('하던 게임을 찾지 못했어요. 새로 시작해 주세요.'); setSp({}, { replace: true }) } })
    return () => { on = false }
  }, [gid])  // eslint-disable-line react-hooks/exhaustive-deps

  async function start(size) {
    if (lock.current) return
    lock.current = true; setBusy(true); setMsg('')
    try { const g = await api.worldcupStart(size); setGame(g); setSp({ g: String(g.game_id) }, { replace: true }) }
    catch (e) { setMsg(`시작하지 못했어요: ${e.message}`) }
    finally { lock.current = false; setBusy(false) }
  }
  async function pick(dish) {
    if (lock.current) return
    lock.current = true; setBusy(true); setMsg(''); setPicked(dish.dish_id)
    try {
      // 고른 쪽이 강조되는 걸 볼 수 있게 최소 0.45초는 머무름
      const [g] = await Promise.all([api.worldcupPick(game.game_id, game.match, dish.dish_id), new Promise(r => setTimeout(r, 450))])
      setGame(g)
    } catch (e) { setMsg(`고르지 못했어요. 다시 눌러 주세요. (${e.message})`) }
    finally { lock.current = false; setBusy(false); setPicked(null) }
  }
  const again = () => { setGame(null); setMsg(''); setSp({}, { replace: true }) }
  const m = game?.match, p = game?.progress

  return (
    <div className="yj-tl">
      <div className="yj-bleed yj-pagehead">
        <div className="yj-in">
          <h1>음식 월드컵</h1>
          <p>둘 중 더 먹고 싶은 걸 고르다 보면 오늘 먹을 메뉴가 정해져요</p>
        </div>
      </div>
      <div className="yj-wc">
        {msg && <p className="yj-msg" role="alert">{msg}</p>}
        {!game && !gid && (
          <section className="yj-wc-start">
            <h2>몇 개 중에서 고를까요?</h2>
            <div>{SIZES.map(n => <button key={n} type="button" disabled={busy} onClick={() => start(n)}><b>{n}강</b><small>{n - 1}번 고르기</small></button>)}</div>
          </section>
        )}
        {!game && gid && <p className="yj-note">하던 게임을 불러오는 중이에요…</p>}
        {game && !game.done && m && (
          <section>
            <div className="yj-wc-top">
              <b>{roundName(m.round_no)}{m.round_no > 2 && <small> {m.match_no} / {m.round_no / 2}</small>}</b>
              <div role="progressbar" aria-label="진행" aria-valuemin={0} aria-valuemax={p.total} aria-valuenow={p.done}><i style={{ width: `${(p.done / p.total) * 100}%` }} /></div>
              <button type="button" className="yj-basket-clear" onClick={again}>그만하기</button>
            </div>
            <div className="yj-wc-vs">
              {[m.left, m.right].map(d => (
                <Choice key={d.dish_id} dish={d} disabled={busy} onPick={() => pick(d)}
                  state={picked == null ? '' : picked === d.dish_id ? 'win' : 'lose'} />
              ))}
              <span aria-hidden="true">VS</span>
            </div>
          </section>
        )}
        {game?.done && game.champion && <Champion dish={game.champion} onAgain={again} />}
        {((!game && !gid) || game?.done) && <Ranking />}
      </div>
    </div>
  )
}
