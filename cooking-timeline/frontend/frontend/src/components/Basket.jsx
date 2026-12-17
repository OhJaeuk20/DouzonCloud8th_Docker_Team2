// 타임라인에 담기: 고른 요리를 이 브라우저(localStorage)에만 최대 3개 보관. 서버에는 저장하지 않음
//   담기 버튼(AddToTimeline) → 아래쪽 막대(BasketBar) → /timeline?r=번호,번호 → 타임라인 화면이 POST /api/v1/timelines 의 recipe_ids 로 보냄
import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Thumb } from './dn'

const KEY = 'yj_basket'
export const BASKET_MAX = 3      // 백엔드 제한과 같음 (4개 이상 보내면 422 TOO_MANY_RECIPES)
const clean = v => (Array.isArray(v) ? v.filter(x => x && x.id != null).slice(0, BASKET_MAX) : [])
export const readBasket = () => { try { return clean(JSON.parse(localStorage.getItem(KEY) || '[]')) } catch { return [] } }
const listeners = new Set()
export function writeBasket(v) {
  const next = clean(v)
  try { localStorage.setItem(KEY, JSON.stringify(next)) } catch { /* 저장이 막힌 브라우저면 새로고침 전까지만 유지 */ }
  listeners.forEach(f => f(next))
}
const same = (a, b) => String(a) === String(b)

export function useBasket() {
  const [list, setList] = useState(readBasket)
  useEffect(() => {
    const onOtherTab = e => { if (e.key === KEY) setList(readBasket()) }      // 다른 탭에서 담거나 빼도 같이 바뀜
    listeners.add(setList); window.addEventListener('storage', onOtherTab)
    return () => { listeners.delete(setList); window.removeEventListener('storage', onOtherTab) }
  }, [])
  return {
    list,
    full: list.length >= BASKET_MAX,
    has: id => list.some(x => same(x.id, id)),
    add: item => { if (list.length < BASKET_MAX && !list.some(x => same(x.id, item.id))) writeBasket([...list, item]) },
    remove: id => writeBasket(list.filter(x => !same(x.id, id))),
    clear: () => writeBasket([]),
  }
}

// 담기 버튼. 이미 담은 요리면 한 번 더 눌러서 뺌. 3개가 다 찼으면 누를 수 없음
// imageUrl · kind(요리 종류)는 아래쪽 막대에 사진을 보여 주려고 같이 보관 (사진 파일이 아니라 주소만)
export function AddToTimeline({ id, title, imageUrl, kind, className = 'dn-btn line' }) {
  const b = useBasket()
  const on = b.has(id)
  const blocked = !on && b.full
  return (
    <button type="button" className={`yj-add ${className} ${on ? 'on' : ''}`} aria-pressed={on} disabled={blocked}
      aria-label={`${title} ${on ? '타임라인에서 빼기' : '타임라인에 담기'}`}
      title={blocked ? `${BASKET_MAX}개를 다 담았어요. 하나를 빼면 담을 수 있어요` : undefined}
      onClick={() => (on ? b.remove(id) : b.add({ id, title, imageUrl, kind }))}>
      {on ? '✓ 담았어요' : blocked ? `${BASKET_MAX}개 다 담음` : '+ 타임라인에 담기'}
    </button>
  )
}

// 화면 아래쪽 막대: 담은 요리 사진(마우스를 올리면 이름) · 빼기 · 빈자리 · 타임라인 만들기. 타임라인 화면에서는 왼쪽 칸에 같은 목록이 있어서 숨김
export function BasketBar() {
  const b = useBasket()
  const nav = useNavigate()
  const { pathname } = useLocation()
  if (!b.list.length || pathname.startsWith('/timeline')) return null
  return (
    <>
      <div className="yj-basket-gap" aria-hidden="true" />
      <div className="yj-basket" role="region" aria-label="타임라인에 담은 요리">
        <div className="yj-in">
          <b>담은 요리 {b.list.length}/{BASKET_MAX}</b>
          <ul>
            {b.list.map(x => (
              <li key={x.id} title={x.title}>
                <Link to={`/recipes/${x.id}`} aria-label={`${x.title} 레시피 보기`}><Thumb src={x.imageUrl} alt={x.title} kind={x.kind ?? ''} /></Link>
                <button type="button" aria-label={`${x.title} 빼기`} onClick={() => b.remove(x.id)}>✕</button>
              </li>
            ))}
            {Array.from({ length: BASKET_MAX - b.list.length }, (_, i) => <li key={`empty-${i}`} className="empty" aria-hidden="true">+</li>)}
          </ul>
          <button type="button" className="yj-basket-clear" onClick={b.clear}>비우기</button>
          <button type="button" className="dn-btn" onClick={() => nav(`/timeline?r=${b.list.map(x => x.id).join(',')}`)}>타임라인 만들기</button>
        </div>
      </div>
    </>
  )
}
