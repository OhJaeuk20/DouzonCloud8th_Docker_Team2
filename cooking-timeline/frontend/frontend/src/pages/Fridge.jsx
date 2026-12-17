// 내 냉장고 · 부족 재료 찾기 (새 백엔드 기준으로 다시 만든 화면)
//   ① 가진 재료 적기 → ② 내 냉장고에 저장 → ③ 만들 수 있는 레시피 / 더 사야 할 재료 보기
// 쓰는 API
//   GET · PUT /api/v1/users/me/pantry              (8001 auth)   내 냉장고 조회 · 저장
//   GET       /api/v1/ingredients?q=               (8002 recipe) 재료 자동완성
//   POST      /api/v1/recommendations/by-ingredients (8002)      가진 재료로 만들 수 있는 레시피
//   POST      /api/v1/recipes/missing-ingredients    (8002)      부족 재료와 장보기 목록
//   GET       /api/v1/stores/nearby                  (8005 store) 근처 가게 지도 (components/NearbyStores.jsx)
// 저장하는 곳
//   로그인함   → 계정(백엔드)에만. 이 브라우저에는 남기지 않음 (남기면 로그아웃한 뒤 다른 사람에게 보임)
//   로그인 안 함 → 이 탭(sessionStorage)에만. 새로고침해도 남고, 탭을 닫으면 지워짐
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, auth } from '../api'
import { AddToTimeline } from '../components/Basket'
import { NearbyStores } from '../components/NearbyStores'

const GUEST_KEY = 'yj_pantry_guest'
try { localStorage.removeItem('yj_pantry') } catch { /* 예전 화면이 남긴 복사본 지우기 */ }
const loadGuest = () => { try { return JSON.parse(sessionStorage.getItem(GUEST_KEY) || '[]') } catch { return [] } }
const saveGuest = list => { try { sessionStorage.setItem(GUEST_KEY, JSON.stringify(list)) } catch { /* 저장 못 해도 화면은 계속 */ } }

// 백엔드 응답 모양이 아직 정해지지 않아서, 흔한 모양 몇 가지를 받아 "이름 목록" 으로 바꿈
const toNames = d => (Array.isArray(d) ? d : d?.items || d?.ingredients || d?.pantry || [])
  .map(x => (typeof x === 'string' ? x : x?.name || x?.ingredientName || x?.title)).filter(Boolean)
// 레시피 목록도 같은 방식으로 받아 화면에 쓸 모양으로 바꿈
const toRecipes = d => (Array.isArray(d) ? d : d?.items || d?.recipes || d?.results || []).map((r, i) => ({
  id: r.id ?? r.recipeId ?? r.recipe_id ?? i,
  title: r.title || r.name || r.recipeTitle || `레시피 ${i + 1}`,
  missing: toNames(r.missing || r.missingIngredients || r.missing_ingredients || []),
  imageUrl: r.imageUrl ?? r.image_url ?? null,
  kind: r.kind ?? r.dish_type ?? null,
  cookMin: r.cookMin ?? r.cook_min ?? r.cook_time_min ?? r.minutes ?? null,
}))

export default function Fridge() {
  const [items, setItems] = useState(() => (auth.token() ? [] : loadGuest()))      // 가진 재료 이름 목록
  const [q, setQ] = useState('')
  const [sug, setSug] = useState([])                 // 자동완성 후보
  const [note, setNote] = useState('')               // 저장 · 불러오기 안내
  const [mode, setMode] = useState('')               // can = 만들 수 있는 레시피, miss = 부족 재료
  const [res, setRes] = useState(null)               // { list } 또는 { error }
  const [busy, setBusy] = useState(false)
  const loggedIn = Boolean(auth.token())
  const [loaded, setLoaded] = useState(false)        // 계정 냉장고를 다 불러왔는지. 그 전에는 못 고치게 함 (빈 목록이 계정에 저장되면 안 되니까)
  const ready = !loggedIn || loaded
  const queue = useRef(Promise.resolve())            // 저장은 한 번에 하나씩 차례로 (빨리 여러 번 눌러도 순서가 안 바뀜)
  const latest = useRef(items)

  // 로그인했으면 백엔드의 내 냉장고를 불러옴. 계정이 비어 있고 로그인 전에 이 탭에서 적은 재료가 있으면 그걸 보여 줌
  useEffect(() => {
    if (!loggedIn) return
    api.pantry().then(d => { const n = toNames(d), g = loadGuest(); setItems(n.length ? n : g); setLoaded(true); if (!n.length && g.length) setNote('로그인 전에 적은 재료예요. 저장을 누르면 계정에 저장돼요.') },
      e => setNote(`내 냉장고를 불러오지 못했어요. 새로고침해 주세요: ${e.message}`))
  }, [loggedIn])

  // 재료 자동완성 (글자를 치고 0.2초 쉬면 부름. 백엔드가 없으면 조용히 건너뜀)
  useEffect(() => {
    const v = q.trim()
    if (!v) { setSug([]); return }
    let on = true
    const t = setTimeout(() => api.ingredients(v, 8).then(d => on && setSug(toNames(d).slice(0, 8)), () => on && setSug([])), 200)
    return () => { on = false; clearTimeout(t) }
  }, [q])

  const add = name => {
    const v = (name ?? q).trim()
    if (!ready) return
    if (!v || items.includes(v)) { setQ(''); return }
    change([...items, v]); setQ(''); setSug([]); setRes(null)
  }
  const remove = name => { change(items.filter(x => x !== name)); setRes(null) }
  // 재료를 넣거나 ✕를 누르면 바로 저장 (안 그러면 새로고침 때 계정의 옛 목록이 다시 나옴)
  function change(next) { setItems(next); if (loggedIn) push(next); else saveGuest(next) }
  function push(next) {
    latest.current = next; setNote('저장하는 중이에요…')
    queue.current = queue.current.then(async () => {
      if (latest.current !== next) return            // 그 사이에 또 고쳤으면 마지막 목록만 저장
      try {
        const missed = await api.savePantry(next)
        saveGuest([])
        if (latest.current === next) setNote(missed.length ? `저장했어요. 재료 사전에 없는 ${missed.join(', ')}은(는) 계정에 저장되지 않아요.` : '내 냉장고에 저장했어요.')
      } catch (e) { if (latest.current === next) setNote(`계정에 저장하지 못했어요. 새로고침하면 예전 목록이 나올 수 있어요: ${e.message}`) }
    })
  }

  // 내 냉장고 저장 (백엔드)
  function save() {
    if (!loggedIn) { setNote('로그인하면 계정에 저장돼요. 지금은 이 탭을 닫으면 지워져요.'); return }
    push(items)
  }

  // 결과 보기 (만들 수 있는 레시피 / 부족 재료)
  async function find(kind) {
    setMode(kind); setBusy(true); setRes(null)
    try {
      const d = kind === 'can' ? await api.canMake(items) : await api.missing(items)
      setRes({ list: toRecipes(d), shopping: toNames(d?.shoppingList || d?.shopping_list || []) })
    } catch (e) { setRes({ error: e.message }) } finally { setBusy(false) }
  }

  return (
    <div className="yj-tl">
      <div className="yj-bleed yj-pagehead">
        <div className="yj-in">
          <h1>부족 재료 찾기</h1>
          <p>냉장고에 있는 재료를 적으면, 지금 만들 수 있는 레시피와 더 사야 할 재료를 알려 줘요</p>
        </div>
      </div>

      <div className="yj-work">
        {/* 왼쪽: 내 냉장고 + 근처 가게 지도 */}
        <div className="yj-side">
        <aside className="yj-card yj-pick">
          <h2>내 냉장고 <small>{items.length}가지</small></h2>
          <form className="yj-search" style={{ marginTop: 12 }} onSubmit={e => { e.preventDefault(); add() }}>
            <input value={q} onChange={e => setQ(e.target.value)} placeholder="재료 이름 (예: 감자)" aria-label="재료 이름" />
            <button type="submit" className="dn-btn" disabled={!ready}>넣기</button>
          </form>
          {sug.length > 0 && <div className="yj-sug">{sug.map(s => <button key={s} type="button" onClick={() => add(s)}>{s}</button>)}</div>}
          {items.length
            ? <div className="yj-chips">{items.map(x => <span key={x}>{x}<button type="button" aria-label={`${x} 빼기`} onClick={() => remove(x)}>✕</button></span>)}</div>
            : <p className="yj-tag">{!ready ? '내 냉장고를 불러오는 중이에요…' : '아직 비어 있어요. 재료 이름을 적고 넣기를 눌러 주세요.'}</p>}
          <h3>저장</h3>
          <button type="button" className="dn-btn line" style={{ width: '100%' }} disabled={!ready} onClick={save}>내 냉장고에 저장</button>
          {note && <p className="yj-msg" role="status">{note}</p>}
          {!loggedIn && <p className="yj-tag"><Link to="/login?next=/fridge">로그인</Link>하면 다른 기기에서도 볼 수 있어요.</p>}
        </aside>
        <NearbyStores />
        </div>

        {/* 오른쪽: 결과 */}
        <div className="yj-result">
          <section className="yj-card">
            <div className="yj-card-h">
              <h2>이 재료로 무엇을 할까요?</h2>
              <div className="yj-run-btns">
                <button type="button" className={`dn-btn ${mode === 'can' ? '' : 'line'}`} disabled={!items.length || busy} onClick={() => find('can')}>만들 수 있는 레시피</button>
                <button type="button" className={`dn-btn ${mode === 'miss' ? '' : 'line'}`} disabled={!items.length || busy} onClick={() => find('miss')}>더 사야 할 재료</button>
              </div>
            </div>
            {!mode && <p className="yj-note" style={{ margin: 0 }}>왼쪽에 재료를 넣고 위 버튼을 눌러 주세요.</p>}
            {busy && <p className="yj-note" style={{ margin: 0 }}>찾는 중이에요…</p>}
            {res?.error && <p className="yj-empty">{res.error}</p>}
            {res && !res.error && !res.list.length && !res.shopping.length && <p className="yj-empty">맞는 결과가 없어요. 재료를 더 넣어 보세요.</p>}
            {res?.shopping?.length > 0 && <p className="yj-msg">장보기 목록: {res.shopping.join(', ')}</p>}
            {res?.list?.length > 0 && (
              <ul className="yj-rlist">
                {res.list.map(r => (
                  <li key={r.id}>
                    <Link to={`/recipes/${r.id}`}><b>{r.title}</b>{r.cookMin ? <small> · {r.cookMin}분</small> : null}</Link>
                    <span>{r.missing.length ? `더 필요: ${r.missing.join(', ')}` : '재료가 다 있어요'}</span>
                    <AddToTimeline id={r.id} title={r.title} imageUrl={r.imageUrl} kind={r.kind} />
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  )
}
