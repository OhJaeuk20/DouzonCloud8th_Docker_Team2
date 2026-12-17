import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, auth, localDay } from '../api'
import { useApi, State } from '../components/ui'
import { Panel } from '../components/v3'
import { Thumb } from '../components/dn'
import Analysis from './Analysis'
import { ReportGallery } from '../components/Report'

export default function MyPage() {
  const [sp, setSp] = useSearchParams()
  if (!auth.token()) return <div className="state">로그인이 필요해요. <Link to="/login?next=/mypage">로그인</Link></div>
  // 데이터 분석 · 보고서 차트 탭은 관리자만
  // 첫 탭은 내 정보 (먹은 기록 주간 요약 API 는 새 백엔드에 아직 없음)
  const tabs = [['prefs', '내 정보 · 취향'], ['meals', '먹은 기록'], ...(auth.isAdmin() ? [['analysis', '데이터 분석'], ['report', '보고서 차트']] : [])]
  const tab = tabs.some(t => t[0] === sp.get('tab')) ? sp.get('tab') : 'prefs'
  return (
    <div className="v3-page mypage">
      <div className="seg mypage-tabs" role="tablist">
        {tabs.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={`${tab === k ? 'on' : ''} ${k === 'analysis' || k === 'report' ? 'admin-only' : ''}`} onClick={() => setSp({ tab: k })}>{l}</button>)}
      </div>
      {tab === 'meals' && <MealLog />}
      {tab === 'prefs' && <Prefs />}
      {tab === 'analysis' && <div className="mypage-admin"><p className="v3-sub">관리자에게만 보이는 탭이에요.</p><Analysis /></div>}
      {tab === 'report' && <div className="mypage-admin"><p className="v3-sub">관리자에게만 보이는 탭이에요.</p><ReportGallery /></div>}
    </div>
  )
}

// ── 먹은 기록 ──
// 새 백엔드 GET /api/v1/meals (최근순 목록)로 그림. 옛 주간 요약(영양 · 재료비) API 는 새 백엔드에 없어서 뺌
const WD = ['일', '월', '화', '수', '목', '금', '토']
const md = iso => { const [, m, d] = iso.split('-'); return `${+m}/${+d}` }

// 기록 목록 응답에는 사진 · 요리 종류가 없어서, 첫 레시피 상세(GET /api/v1/recipes/{id})를 받아 사진 또는 종류별 예시 사진을 보여 줌
const recipeCache = {}
function MealThumb({ id }) {
  const [r, setR] = useState(null)
  useEffect(() => {
    if (!id) return
    ;(recipeCache[id] ||= api.recipe(id).catch(() => null)).then(setR)
  }, [id])
  return <span className="meal-thumb"><Thumb src={r?.imageUrl} kind={r ? (r.kind ?? '') : undefined} alt={r?.title || ''} /></span>
}

function MealLog() {
  const list = useApi(() => api.meals())
  const items = list.data?.items || []
  const byDay = {}
  items.forEach(m => { (byDay[m.day || '날짜 없음'] ||= []).push(m) })
  const days = Object.keys(byDay).sort().reverse()
  return (
    <State loading={list.loading} error={list.error}>
      <div className="v3-title-row">
        <div><h1>먹은 기록</h1><span className="v3-sub">레시피 화면의 ‘먹었어요’와 타임라인 끝의 ‘기록’으로 남긴 것 · 최근순</span></div>
      </div>
      {!items.length ? (
        <div className="state">아직 기록이 없어요. <Link to="/recipes">레시피</Link>에서 ‘먹었어요’를 눌러 보세요.</div>
      ) : (
        <Panel title={`기록 ${list.data.total}개`} sub="날짜별">
          <div className="meal-days">
            {days.map(day => (
              <div key={day} className="meal-day">
                <h3 className="v3-h3">{/^\d{4}-/.test(day) ? `${md(day)} (${WD[new Date(day + 'T00:00').getDay()]})` : day}</h3>
                {byDay[day].map((m, i) => (
                  <div key={m.id ?? `${day}-${i}`} className="meal-row">
                    <MealThumb id={m.recipes[0]?.id} />
                    <div className="meal-main">
                      <div>{m.recipes.map((r, j) => <span key={r.id}>{j > 0 && ' + '}<Link to={`/recipes/${r.id}`}><b>{r.title}</b></Link></span>)}</div>
                      {m.memo && <span className="muted small">“{m.memo}”</span>}
                    </div>
                    <span className="meal-n">{m.stars ? '★'.repeat(m.stars) : ''}{m.totalMin ? ` · ${m.totalMin}분` : ''}</span>
                  </div>
                ))}
              </div>
            ))}
          </div>
        </Panel>
      )}
    </State>
  )
}

// ── 내 정보 · 취향 ──
function Prefs() {
  const nav = useNavigate()
  const me = useApi(() => api.me())
  const [f, setF] = useState(null)
  const [q, setQ] = useState('')                    // 안 먹는 재료 검색어
  const [found, setFound] = useState([])            // 재료 검색 결과
  useEffect(() => {
    const v = q.trim(); if (!v) { setFound([]); return }
    const t = setTimeout(() => api.ingredients(v).then(r => setFound((r || []).slice(0, 8)), () => setFound([])), 200)
    return () => clearTimeout(t)
  }, [q])
  const addEx = x => { const ex = f.excluded || []; if (!ex.some(e => e.id === x.id)) setF({ ...f, excluded: [...ex, { id: x.id, name: x.name }] }); setQ(''); setFound([]) }
  const chip = (cur, v, label, key) => <button key={label} className={cur === v ? 'on' : ''} onClick={() => setF({ ...f, [key]: cur === v ? null : v })}>{label}</button>
  const [saved, setSaved] = useState('')
  useEffect(() => { if (me.data) setF(me.data) }, [me.data])
  const save = async () => { try { await api.updateMe(f); setSaved('저장했어요') } catch (e) { setSaved(`저장하지 못했어요: ${e.message}`) } }
  const withdraw = async () => {
    if (!window.confirm('탈퇴하면 취향 설정이 사라져요. 탈퇴할까요?')) return
    await api.withdraw(); await api.logout(); nav('/')
  }
  return (
    <State loading={me.loading || !f} error={me.error}>
      {f && (
        <div className="auth wide">
          <h1>내 정보 · 취향</h1>
          {/* 이메일 · 닉네임은 보기만 (새 백엔드에 바꾸는 API 가 없음) */}
          <div className="filter-row"><span>이메일</span><b>{f.email || '-'}</b></div>
          <div className="filter-row"><span>닉네임</span><b>{f.nickname || '-'}</b></div>
          <div className="filter-row"><span>가구원 수</span><div className="chips">{[1, 2, 3, 4, 5, 6].map(n =>
            <button key={n} className={f.householdSize === n ? 'on' : ''} onClick={() => setF({ ...f, householdSize: n })}>{n}명</button>)}</div></div>
          {/* 새 백엔드 PUT /users/me/preferences 칸: burners · taste(spicy, soup_vs_dry) · excluded_ingredient_ids */}
          <div className="filter-row"><span>화구 수</span><div className="chips">{[1, 2, 3, 4].map(n => chip(f.burners, n, `${n}구`, 'burners'))}</div></div>
          <div className="filter-row"><span>맵기</span><div className="chips">{['안 매움', '조금', '보통', '매움'].map((l, i) => chip(f.spicy, i, l, 'spicy'))}</div></div>
          <div className="filter-row"><span>국물</span><div className="chips">{[['soup', '국물 있는 것'], ['dry', '국물 없는 것'], ['both', '상관없음']].map(([v, l]) => chip(f.soupVsDry, v, l, 'soupVsDry'))}</div></div>
          <div className="filter-row"><span>안 먹는 재료</span>
            <div>
              <div className="chips">{(f.excluded || []).map(x =>
                <button key={x.id} className="on" title="누르면 빼요" onClick={() => setF({ ...f, excluded: f.excluded.filter(e => e.id !== x.id) })}>{x.name} ✕</button>)}</div>
              <input className="input" placeholder="재료 이름 (예: 오이)" value={q} onChange={e => setQ(e.target.value)} />
              {found.length > 0 && <div className="chips">{found.map(x => <button key={x.id} onClick={() => addEx(x)}>+ {x.name}</button>)}</div>}
              <p className="muted small">레시피 목록에서 ‘내 취향 제외’를 켜면 이 재료가 든 레시피를 빼고 보여 줘요 (최대 10개).</p>
            </div>
          </div>
          <button className="btn primary wide" onClick={save}>저장</button>
          {saved && <p className="muted">{saved}</p>}
        </div>
      )}
    </State>
  )
}
