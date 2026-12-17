// 헤더 검색창: 레시피 제목 자동완성 (GET /api/v1/search/recipes size=8 · 엘라스틱서치) + 검색 → /search (상황 문장 추천 + ES 레시피 검색)
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { api } from '../api'

// 검색창을 눌렀을 때 보여 주는 예시 (옛 OMM 문구 대신 요리조리 기능에 맞춘 것)
const EXAMPLES = ['된장찌개', '감자 양파로 만드는 요리', '15분 안에 끝나는 반찬', '손님 초대 상차림']

// 문장 검색 예시 (첫 화면 아래쪽과 빈 검색 화면에서 같이 씀. 누르면 /search?q=문장 으로 이동)
export const SENTENCES = ['냉장고에 남은 감자로 할 만한 거', '간단하게 만드는 술안주', '아이 도시락 반찬', '다이어트할 때 먹기 좋은 요리']
export const searchTo = q => `/search?q=${encodeURIComponent(q)}`

// focus = 화면이 열리면 바로 적을 수 있게 커서를 둠 (예시 목록은 펼치지 않음)
// big = 첫 화면 배너에 넣는 큰 검색창 (같은 기능, 크기만 다름)
export default function SearchBox({ big = false, focus = false }) {
  const nav = useNavigate()
  const { pathname } = useLocation()
  const [q, setQ] = useState('')
  const [sug, setSug] = useState([])
  const [open, setOpen] = useState(false)
  const [hi, setHi] = useState(-1)
  const box = useRef(null)
  const input = useRef(null), quiet = useRef(false)
  useEffect(() => { if (focus) { quiet.current = true; input.current?.focus(); quiet.current = false } }, [focus])
  useEffect(() => { setOpen(false) }, [pathname])
  useEffect(() => {
    const v = q.trim()
    if (v.length < 1 || /\s/.test(v) && v.length > 12) { setSug([]); return }      // 긴 문장은 자동완성 안 함
    let on = true
    // 2글자부터 (1글자는 결과가 너무 넓음). 검색 API 로 레시피 제목 8개
    if (v.length < 2) { setSug([]); return }
    const t = setTimeout(() => api.suggest(v).then(r => on && setSug((r.items || []).slice(0, 8)), () => on && setSug([])), 250)
    return () => { on = false; clearTimeout(t) }
  }, [q])
  useEffect(() => {
    const off = e => { if (box.current && !box.current.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', off); return () => document.removeEventListener('mousedown', off)
  }, [])
  const go = text => { const v = (text ?? q).trim(); setOpen(false); setHi(-1); if (v) { nav(`/search?q=${encodeURIComponent(v)}`); setQ('') } }
  const pick = m => { setOpen(false); setQ(''); nav(`/recipes/${m.id}`) }
  const key = e => {
    if (!open || !sug.length) return
    if (e.key === 'ArrowDown') { e.preventDefault(); setHi(h => (h + 1) % sug.length) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setHi(h => (h <= 0 ? sug.length - 1 : h - 1)) }
    else if (e.key === 'Enter' && hi >= 0) { e.preventDefault(); pick(sug[hi]) }
    else if (e.key === 'Escape') setOpen(false)
  }
  return (
    <div className={`dn-search-wrap ${big ? 'big' : ''}`} ref={box}>
      <form className="dn-search" role="search" onSubmit={e => { e.preventDefault(); go() }}>
        <input ref={input} type="search" value={q} onChange={e => { setQ(e.target.value); setOpen(true); setHi(-1) }} onFocus={() => { if (!quiet.current) setOpen(true) }} onClick={() => setOpen(true)} onKeyDown={key}
          placeholder={big ? '레시피 이름이나 먹고 싶은 걸 적어 보세요' : '레시피 검색'} aria-label="메뉴 · 레시피 · 상황 검색" autoComplete="off"
          role="combobox" aria-expanded={open} aria-controls="dn-sug" />
        <button type="submit" aria-label="검색"><svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" strokeWidth="2.2" /><path d="M20 20L16.5 16.5" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" /></svg></button>
      </form>
      {open && (
        <div className="dn-sug" id="dn-sug" role="listbox">
          {q.trim() && sug.length > 0 && <>
            <div className="dn-sug-h">레시피 바로 가기</div>
            {sug.map((m, i) => (
              <button key={m.id} type="button" role="option" aria-selected={i === hi} className={i === hi ? 'on' : ''} onMouseDown={e => e.preventDefault()} onClick={() => pick(m)}>
                <b>{m.title}</b><small>{m.dishType || ''}{m.cookMin ? ` · ${m.cookMin}분` : ''}</small>
              </button>
            ))}
          </>}
          {q.trim()
            ? <button type="button" className="dn-sug-all" onMouseDown={e => e.preventDefault()} onClick={() => go()}>‘{q.trim()}’ 로 메뉴 추천 · 레시피 검색 ›</button>
            : <>
              <div className="dn-sug-h">이렇게 검색해 보세요</div>
              {EXAMPLES.map(x => <button key={x} type="button" onMouseDown={e => e.preventDefault()} onClick={() => go(x)}><b>{x}</b></button>)}
            </>}
        </div>
      )}
    </div>
  )
}
