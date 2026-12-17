// 병렬 조리 타임라인: 요리를 최대 3개 고르면, 한 사람이 동시에 만들 때의 순서를 한 장의 시간표로 보여 줌
// 화면 구성: 왼쪽 = 요리 고르기(고정), 오른쪽 = 결과(요약 숫자 → 시간표 → 순서 목록)
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { SAMPLE_COMBOS, buildDish, schedule, fmtMin } from '../timeline'
import { ENDPOINTS, DISH_COLORS } from '../config'
import { readBasket, writeBasket } from '../components/Basket'
import { Thumb } from '../components/dn'

// 백엔드에 타임라인 전용 API 가 있는지 (src/config.js 의 ENDPOINTS.timeline 이 비어 있으면 false → 브라우저에서 계산)
const ENDPOINT_TIMELINE_ON = Boolean(ENDPOINTS.timeline)

const MAX = 3                 // 한 번에 고를 수 있는 요리 수. 늘리려면 이 숫자와 config.js 의 DISH_COLORS 색 개수를 같이 늘림
const BUFFERS = [0, 1, 2, 3]  // 고를 수 있는 여유시간(분). 단계마다 들어가서 3분만 돼도 전체가 많이 길어짐
const COLORS = DISH_COLORS    // 요리별 색 (초록 · 주황 · 파랑)

// 알림음 (소리 파일 없이 브라우저 내장 소리 기능으로 "띠링")
// 브라우저는 사용자가 누른 순간에 만든 소리 장치만 허용하므로, 버튼을 누를 때 armSound() 로 미리 켜 두고 계속 재사용함
let audioCtx = null
function armSound() {
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext
    if (!audioCtx) audioCtx = new Ctx()
    if (audioCtx.state === 'suspended') audioCtx.resume()
  } catch { /* 소리를 못 내는 브라우저면 깜빡임만 */ }
}
function beep() {
  if (!audioCtx) return
  try {
    if (audioCtx.state === 'suspended') audioCtx.resume()
    // 높이가 다른 음 두 개를 이어서 냄 (880Hz → 1175Hz, 각 0.18초)
    ;[[880, 0], [1175, 0.2]].forEach(([hz, at]) => {
      const osc = audioCtx.createOscillator(), gain = audioCtx.createGain()
      const t0 = audioCtx.currentTime + at
      osc.type = 'sine'; osc.frequency.value = hz
      gain.gain.setValueAtTime(0.5, t0)
      gain.gain.exponentialRampToValueAtTime(0.01, t0 + 0.18)   // 끝을 부드럽게 줄임
      osc.connect(gain); gain.connect(audioCtx.destination)
      osc.start(t0); osc.stop(t0 + 0.2)
    })
  } catch { /* 무시 */ }
}
// 요리 사진. 레시피에서 담은 요리 · 예시 조합(timeline.js 의 SAMPLE_PHOTO) 모두 같은 모양
const DishPic = ({ d }) => (d && d.kind !== undefined ? <span className="yj-dpic"><Thumb src={d.imageUrl} alt="" kind={d.kind ?? ''} /></span> : null)

export default function Timeline() {
  // 첫 화면의 "예시 조합" 카드에서 넘어오면 주소에 ?combo=번호 가 붙어 있음 → 그 조합으로 시작
  const [sp] = useSearchParams()
  const first = SAMPLE_COMBOS[Number(sp.get('combo'))] || SAMPLE_COMBOS[0]

  const [dishes, setDishes] = useState(first.dishes)              // 처음에는 예시 조합을 보여 줌
  const [source, setSource] = useState('sample')                  // sample = 예시, api = 백엔드에서 받은 레시피
  const [q, setQ] = useState('')
  const [found, setFound] = useState(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [focus, setFocus] = useState(null)                        // 마우스를 올린 칸

  // 계산은 두 군데서 함
  //   담은 레시피(source = api) → 백엔드 timeline(8003) POST /api/v1/timelines 가 계산 (화구 수까지 봄)
  //   예시 조합(source = sample) 또는 백엔드 실패 → 브라우저 계산(schedule) 그대로
  const [buffer, setBuffer] = useState(0)          // 단계 사이 여유시간(분). 0 = 없음
  const local = useMemo(() => schedule(dishes, buffer), [dishes, buffer])
  const [remote, setRemote] = useState(null)       // { id, plan, burners, warnings } 백엔드 계산 결과
  useEffect(() => {
    setRemote(null)
    if (source !== 'api' || !dishes.length) return
    let on = true
    api.timelineCreate(dishes.map(d => d.id), buffer).then(t => {
      if (!on || !t?.items?.length) return
      // 백엔드 단계 → 화면이 쓰는 모양 { dish(몇 번째 요리), dishTitle, no, text, type(active|wait), min, start, end }
      // 백엔드는 "20분간 끓이기"를 한 단계(24분)로 주고 그중 손이 가는 시간만 hands_min(4분)으로 줌
      // → 화면에서는 [손 4분] + [기다리기 20분] 두 칸으로 나눠 보여 줌 (나머지 20분엔 다른 요리를 해도 된다는 뜻)
      const blocks = t.items.flatMap(it => {
        const di = dishes.findIndex(d => String(d.id) === String(it.recipe_id))
        if (di < 0) return []
        const base = { dish: di, dishTitle: dishes[di]?.title ?? '', no: it.step_no }
        const dur = it.end_min - it.start_min, h = Number(it.hands_min)
        if (it.kind === 'wait' && !h) return [{ ...base, key: it.key, text: it.text, type: 'wait', start: it.start_min, end: it.end_min, min: dur }]
        if (h > 0 && h < dur) return [
          { ...base, key: `${it.key}-h`, text: it.text, type: 'active', start: it.start_min, end: it.start_min + h, min: h },
          { ...base, key: `${it.key}-w`, text: '↳ 불에 올려 두고 기다리기 (이때 다른 요리를 해요)', type: 'wait', start: it.start_min + h, end: it.end_min, min: dur - h },
        ]
        return [{ ...base, key: it.key, text: it.text, type: 'active', start: it.start_min, end: it.end_min, min: dur }]
      }).sort((a, b) => a.start - b.start || a.dish - b.dish)
      setRemote({ id: t.timeline_id, burners: t.burners, warnings: t.warnings || [],
        plan: { blocks, total: t.total_min, sequential: t.sequential_min, saved: t.saved_min, idle: 0 } })
    }, () => {})                                     // 실패하면 브라우저 계산을 그대로 씀
    return () => { on = false }
  }, [dishes, source, buffer])
  const plan = remote?.plan ?? local
  const calcBy = remote ? 'server' : 'browser'

  // ── 조리 진행 (조리 시작 → 지금 할 일 → 완성) ──
  // 지금은 브라우저 안의 시계로만 진행함. 백엔드 8003 의 POST /api/v1/timelines/{id}/start · GET .../status 가 구현되면 여기를 그 응답으로 바꿈
  const [run, setRun] = useState('idle')          // idle = 시작 전, on = 진행 중, pause = 잠깐 멈춤
  const [sec, setSec] = useState(0)               // 지나간 시간(초, 요리 시간 기준)
  const [fast, setFast] = useState(false)         // true = 시연용 빠르게(1초에 1분), false = 실제 시간(기본)
  const [sound, setSound] = useState(true)        // 새 단계가 시작될 때 알림음
  const totalSec = plan.total * 60
  useEffect(() => {
    if (run !== 'on') return
    // 0.25초마다 시계를 올림. 빠르게 보기면 0.25초에 15초(= 1초에 1분)씩
    const t = setInterval(() => setSec(s => Math.min(totalSec, s + (fast ? 15 : 0.25))), 250)
    return () => clearInterval(t)
  }, [run, fast, totalSec])
  // 요리 구성이 바뀌면 진행을 처음으로 되돌림
  useEffect(() => { setRun('idle'); setSec(0) }, [dishes, calcBy])
  // ── 백엔드 연동 (8003 timeline · 8004 meal). 실패해도(구현 전 501 포함) 화면은 브라우저 계산으로 계속 진행 ──
  const [tlId, setTlId] = useState(null)          // 백엔드가 만들어 준 타임라인 번호 (없으면 null)
  const [stars, setStars] = useState(0)           // 완성 후 별점
  const [saved, setSaved] = useState('')          // "만들었어요" 저장 결과 안내
  useEffect(() => { setTlId(null); setStars(0); setSaved('') }, [dishes])
  // 조리 시작: 백엔드에 타임라인 생성 → 시작을 알림. 응답을 기다리지 않고 화면은 바로 시작
  async function startCooking() {
    armSound(); setSec(0); setRun('on'); setSaved(''); setStars(0)
    if (source !== 'api') return                  // 예시 조합은 백엔드에 없는 요리라 보내지 않음
    try {
      // 이미 계산해 둔 백엔드 타임라인이 있으면 그걸 시작, 없으면 새로 만들고 시작
      const id = remote?.id ?? (await api.timelineCreate(dishes.map(d => d.id), buffer))?.timeline_id
      if (id != null) { setTlId(id); await api.timelineStart(id) }
    } catch { /* 실패해도 화면 시계로 계속 */ }
  }
  // 완성 후: 만들었어요 기록 + 별점 저장
  async function record() {
    try {
      await api.recordMeal({ timelineId: tlId, recipeIds: source === 'api' ? dishes.map(d => d.id) : [], rating: stars || null, cookedMinutes: plan.total })
      setSaved('기록했어요. 마이페이지에서 볼 수 있어요.')
    } catch (e) { setSaved(`저장은 안 됐어요: ${e.message}`) }
  }
  const nowMin = sec / 60
  const finished = run !== 'idle' && sec >= totalSec
  const doing = run === 'idle' ? [] : plan.blocks.filter(b => b.start <= nowMin && nowMin < b.end)       // 지금 하고 있는 단계
  const upcoming = run === 'idle' ? [] : plan.blocks.filter(b => b.start > nowMin).slice(0, 3)          // 곧 시작할 단계
  // 새 단계가 시작되면 알려 줌: 짧은 알림음 + 카드가 잠깐 깜빡임 (요리 중에는 화면을 계속 못 보니까)
  const doingKey = doing.map(b => `${b.dish}-${b.no}`).join(',')
  const lastKey = useRef('')
  const [flash, setFlash] = useState(false)
  useEffect(() => {
    if (run !== 'on' || !doingKey || doingKey === lastKey.current) { lastKey.current = doingKey; return }
    lastKey.current = doingKey
    setFlash(true); const t = setTimeout(() => setFlash(false), 1200)
    if (sound) beep()
    return () => clearTimeout(t)
  }, [doingKey, run, sound])
  // ── 들어올 때 보여 주는 장면 (요리 구성이 바뀔 때마다 한 번, 약 3초) ──
  //   seq  : 하나씩 따로 만들 때처럼 요리를 줄줄이 이어 놓음 (계단 모양)
  //   fold : 기다리는 시간에 다른 요리가 끼어들며 왼쪽으로 접힘 + 숫자가 따로 → 같이 로 줄어듦
  //   done : 평소 시간표
  const [intro, setIntro] = useState('done')
  const [cnt, setCnt] = useState(null)             // 장면 동안 "같이 만들면" 자리에 보여 줄 숫자(분). null 이면 실제 값
  const [replay, setReplay] = useState(0)          // "다시 보기" 를 누르면 1씩 올라가 장면을 다시 재생
  useEffect(() => {
    // 움직임 줄이기를 켠 사용자(운영체제 설정)와 줄어드는 시간이 없는 경우에는 장면을 건너뜀
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches || plan.sequential <= plan.total) { setIntro('done'); setCnt(null); return }
    setIntro('seq'); setCnt(plan.sequential)
    let raf
    const t1 = setTimeout(() => {
      setIntro('fold')
      const t0 = performance.now()
      // 1.4초 동안 숫자를 따로 만들 때 → 같이 만들 때 로 줄임 (끝으로 갈수록 천천히)
      const step = now => {
        const k = Math.max(0, Math.min(1, (now - t0) / 1400))   // 0~1 로 묶음 (첫 프레임 시각이 t0 보다 앞서면 숫자가 잠깐 늘어나 보이는 것 방지)
        const ease = 1 - Math.pow(1 - k, 3)
        setCnt(Math.round(plan.sequential - (plan.sequential - plan.total) * ease))
        if (k < 1) raf = requestAnimationFrame(step)
      }
      raf = requestAnimationFrame(step)
    }, 1300)
    const t2 = setTimeout(() => { setIntro('done'); setCnt(null) }, 3100)
    return () => { clearTimeout(t1); clearTimeout(t2); cancelAnimationFrame(raf) }
  }, [plan, replay])
  // 따로 만들 때의 시작 시각: 앞 요리들이 다 끝난 뒤 + 같은 요리의 앞 단계가 끝난 뒤
  const seqStart = useMemo(() => {
    const m = {}; let base = 0
    dishes.forEach((d, di) => { let at = base; d.steps.forEach(s => { m[`${di}-${s.no}`] = at; at += s.min }); base = at })
    return m
  }, [dishes])
  const shownTotal = cnt ?? plan.total             // 화면에 보여 줄 "같이 만들면" 값
  const clock = s => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(Math.floor(s % 60)).padStart(2, '0')}`

  // 레시피 검색 (백엔드 GET /api/recipes)
  async function search(e) {
    e.preventDefault()
    if (!q.trim()) return
    setBusy(true); setMsg(''); setFound(null)
    try {
      const r = await api.recipes({ q: q.trim(), size: 8, prefs: 'off' })
      setFound(r.items || [])
      if (!(r.items || []).length) setMsg('검색 결과가 없어요. 다른 이름으로 찾아 보세요.')
    } catch (err) {
      setMsg('백엔드에 연결되지 않아 레시피를 검색할 수 없어요. 아래 예시 조합으로 타임라인을 볼 수 있어요.')
    } finally { setBusy(false) }
  }

  // 레시피를 타임라인에 추가 (백엔드에서 조리 순서를 받아 옴)
  async function add(r) {
    const cur = source === 'sample' ? [] : dishes               // 예시를 보고 있었다면 비우고 시작
    if (cur.length >= MAX) { setMsg(`요리는 ${MAX}개까지 담을 수 있어요.`); return }
    if (cur.some(d => d.id === r.id)) return
    setBusy(true); setMsg('')
    try {
      const d = ENDPOINT_TIMELINE_ON ? await api.timelineDish(r.id) : await api.recipeSteps(r.id)
      const dish = { ...buildDish({ id: r.id, title: r.title, steps: d?.steps }), imageUrl: r.imageUrl, kind: r.kind ?? r.dishType ?? '' }
      if (!dish.steps.length) { setMsg(`‘${r.title}’ 의 조리 순서를 불러오지 못했어요.`); return }
      setDishes([...cur, dish]); setSource('api')
    } catch (err) {
      setMsg(`조리 순서를 불러오지 못했어요: ${err.message}`)
    } finally { setBusy(false) }
  }

  // 주소에 ?r=레시피번호,레시피번호 가 있으면 그 레시피들을 담고 시작 (아래쪽 막대의 '타임라인 만들기' · 링크 공유)
  // ?r 도 ?combo 도 없으면 담아 둔 요리(Basket)로 시작
  useEffect(() => {
    const want = sp.get('r') || (sp.get('combo') == null ? readBasket().map(x => x.id).join(',') : '')
    const ids = [...new Set(want.split(',').map(Number).filter(Boolean))].slice(0, MAX)
    if (!ids.length) return
    let on = true
    setMsg('담은 요리의 조리 순서를 불러오는 중이에요…')
    Promise.allSettled(ids.map(async id => {
      const [r, s] = await Promise.all([api.recipe(id), api.recipeSteps(id)])
      return { ...buildDish({ id, title: r.title, steps: s?.steps }), imageUrl: r.imageUrl, kind: r.kind ?? r.dishType ?? '' }
    })).then(rs => {
      if (!on) return
      const ds = rs.filter(x => x.status === 'fulfilled' && x.value.steps.length).map(x => x.value)
      if (ds.length) { setDishes(ds); setSource('api') }
      // 조리 순서가 없는 레시피는 시간표를 짤 수 없어서 빼고, 몇 개를 뺐는지 알려 줌
      const lost = ids.length - ds.length
      setMsg(lost ? `요리 ${lost}개는 조리 순서를 불러오지 못해서 뺐어요.` : '')
    })
    return () => { on = false }
  }, [])  // eslint-disable-line react-hooks/exhaustive-deps

  // 여기서 더 담거나 뺀 것도 담은 요리(Basket)에 똑같이 저장 → 다른 화면의 담기 버튼 · 막대와 항상 같은 목록
  useEffect(() => { if (source === 'api') writeBasket(dishes.map(d => ({ id: d.id, title: d.title, imageUrl: d.imageUrl, kind: d.kind }))) }, [dishes, source])

  const remove = id => { const next = dishes.filter(d => d.id !== id); setDishes(next.length ? next : SAMPLE_COMBOS[0].dishes); if (!next.length) { setSource('sample'); writeBasket([]) } }
  const useSample = c => { setDishes(c.dishes); setSource('sample'); setMsg(''); setFound(null) }
  const isOn = c => source === 'sample' && c.dishes === dishes

  // 시간 눈금 (5분 또는 10분 간격)
  const tick = plan.total > 60 ? 10 : 5
  const ticks = Array.from({ length: Math.floor(plan.total / tick) + 1 }, (_, i) => i * tick)
  const pos = m => `${(m / plan.total) * 100}%`

  return (
    <div className="yj-tl">
      {/* 제목 줄 */}
      <div className="yj-bleed yj-pagehead">
        <div className="yj-in">
          <h1>병렬 조리 타임라인</h1>
          <p>요리를 여러 개(최대 {MAX}개) 고르면, 한 사람이 동시에 만들 때 무엇을 언제 시작하면 되는지 시간표로 보여 줘요</p>
        </div>
      </div>

      <div className="yj-work">
        {/* 왼쪽: 요리 고르기 */}
        <aside className="yj-card yj-pick">
          <h2>같이 만들 요리 <small>{dishes.length} / {MAX}</small></h2>
          <ul className="yj-picked">
            {dishes.map((d, i) => (
              <li key={d.id} style={{ '--c': COLORS[i] }}>
                <DishPic d={d} /><b title={d.title}>{d.title}</b><small>{fmtMin(d.steps.reduce((a, s) => a + s.min, 0))}</small>
                <button type="button" aria-label={`${d.title} 빼기`} onClick={() => remove(d.id)}>✕</button>
              </li>
            ))}
          </ul>
          {source === 'sample' && <p className="yj-tag">지금은 예시 데이터예요. 레시피를 담으면 바뀌어요.</p>}

          <h3>레시피에서 담기</h3>
          <form className="yj-search" onSubmit={search}>
            <input value={q} onChange={e => setQ(e.target.value)} placeholder="레시피 이름 (예: 김치찌개)" aria-label="레시피 이름" />
            <button type="submit" className="dn-btn" disabled={busy}>{busy ? '찾는 중' : '찾기'}</button>
          </form>
          {msg && <p className="yj-msg" role="status">{msg}</p>}
          {found?.length > 0 && (
            <ul className="yj-found">
              {found.map(r => (
                <li key={r.id}>
                  <span><b>{r.title}</b>{r.cookMin ? <small> · {r.cookMin}분</small> : null}</span>
                  <button type="button" className="dn-btn line" disabled={busy} onClick={() => add(r)}>담기</button>
                </li>
              ))}
            </ul>
          )}

          <h3>예시 조합</h3>
          <div className="yj-samples">
            {SAMPLE_COMBOS.map(c => (
              <button key={c.name} type="button" className={isOn(c) ? 'on' : ''} onClick={() => useSample(c)}><b>{c.name}</b><small>{c.desc}</small></button>
            ))}
          </div>
        </aside>

        {/* 오른쪽: 결과 */}
        <div className="yj-result">
          {/* 요약 숫자 */}
          <section className="yj-sum">
            <div><span>하나씩 따로 만들면</span><b>{fmtMin(plan.sequential)}</b></div>
            <div className={`on ${intro !== 'done' ? 'count' : ''}`}><span>같이 만들면</span><b>{fmtMin(shownTotal)}</b></div>
            <div className="save"><span>줄어드는 시간</span><b>{fmtMin(Math.max(0, plan.sequential - shownTotal))}</b></div>
          </section>

          {/* 조리 진행: 시작을 누르면 지금 할 일과 남은 시간을 보여 줌 */}
          <section className={`yj-card yj-run ${run} ${flash ? 'flash' : ''}`}>
            <div className="yj-card-h">
              <h2>{run === 'idle' ? '이 순서로 요리 시작하기' : finished ? '모든 요리 완성' : '지금 할 일'}</h2>
              <div className="yj-run-btns">
                <label><input type="checkbox" checked={sound} onChange={e => { setSound(e.target.checked); if (e.target.checked) { armSound(); beep() } }} /> 알림음</label>
                <label title="발표 시연용: 1초에 1분씩 지나가요"><input type="checkbox" checked={fast} onChange={e => setFast(e.target.checked)} /> 빠르게 보기 (시연용)</label>
                {run === 'idle' && <button type="button" className="dn-btn" onClick={startCooking}>조리 시작</button>}
                {run === 'on' && !finished && <button type="button" className="dn-btn line" onClick={() => setRun('pause')}>잠깐 멈춤</button>}
                {run === 'pause' && <button type="button" className="dn-btn" onClick={() => { armSound(); setRun('on') }}>계속</button>}
                {run !== 'idle' && <button type="button" className="dn-btn line" onClick={() => { setRun('idle'); setSec(0) }}>처음으로</button>}
              </div>
            </div>
            {run === 'idle'
              ? <>
                <p className="yj-note" style={{ margin: 0 }}>시작을 누르면 시계가 돌면서 지금 해야 할 단계와 남은 시간을 알려 줘요.</p>
                {/* 여유시간: 고르면 시간표를 바로 다시 짬. 조리 중에는 숨김 (도중에 바뀌면 시계와 어긋남) */}
                <div className="yj-buf">
                  <b id="yj-buf-l">단계 사이 여유시간</b>
                  <div role="radiogroup" aria-labelledby="yj-buf-l">
                    {BUFFERS.map(n => <button key={n} type="button" role="radio" aria-checked={buffer === n} className={buffer === n ? 'on' : ''} onClick={() => setBuffer(n)}>{n ? `${n}분` : '없음'}</button>)}
                  </div>
                  <small>{buffer === 0 ? '요리가 서툴면 단계마다 쉬는 시간을 넣어 보세요'
                    : plan.total >= plan.sequential ? '여유가 길어서 하나씩 만드는 것보다 빠르지 않아요'
                    : `한 단계가 끝날 때마다 ${buffer}분씩 여유를 뒀어요`}</small>
                </div>
              </>
              : <>
                <div className="yj-run-top">
                  <b className="yj-run-clock">{clock(sec)}</b>
                  <div className="yj-run-bar"><i style={{ width: `${(sec / totalSec) * 100}%` }} /></div>
                  <span>{fmtMin(plan.total)} 중</span>
                </div>
                {finished
                  ? <>
                    <p className="yj-run-done">{dishes.map(d => d.title).join(' · ')} 완성!{plan.saved > 0 && <> 따로 만들 때보다 {fmtMin(plan.saved)} 빨랐어요.</>}</p>
                    <div className="yj-rate">
                      <span>오늘 요리는 어땠어요?</span>
                      <div role="radiogroup" aria-label="별점">
                        {[1, 2, 3, 4, 5].map(n => <button key={n} type="button" role="radio" aria-checked={stars === n} aria-label={`별 ${n}개`} className={n <= stars ? 'on' : ''} onClick={() => setStars(n)}>★</button>)}
                      </div>
                      <button type="button" className="dn-btn" onClick={record}>만들었어요 기록</button>
                    </div>
                    {saved && <p className="yj-msg" role="status">{saved}</p>}
                  </>
                  : <div className="yj-run-cols">
                    <div>
                      <h3>지금</h3>
                      {doing.length === 0 && <p className="yj-note" style={{ margin: 0 }}>잠깐 쉬는 시간이에요.</p>}
                      {doing.map(b => (
                        <div key={b.key ?? `${b.dish}-${b.no}`} className={`yj-run-item ${b.type}`} style={{ '--c': COLORS[b.dish] }}>
                          <span className="yj-dish" title={`${b.dishTitle} ${b.no}단계`}><DishPic d={dishes[b.dish]} /><b>{b.dishTitle}</b><i>{b.no}</i></span>
                          <span className="yj-text">{b.text}</span>
                          <b>{b.type === 'wait' ? '기다리는 중 · ' : ''}{clock(b.end * 60 - sec)} 남음</b>
                        </div>
                      ))}
                    </div>
                    <div>
                      <h3>다음</h3>
                      {upcoming.length === 0 && <p className="yj-note" style={{ margin: 0 }}>남은 단계가 없어요. 마무리만 하면 돼요.</p>}
                      {upcoming.map(b => (
                        <div key={b.key ?? `${b.dish}-${b.no}`} className="yj-run-item next" style={{ '--c': COLORS[b.dish] }}>
                          <span className="yj-dish" title={`${b.dishTitle} ${b.no}단계`}><DishPic d={dishes[b.dish]} /><b>{b.dishTitle}</b><i>{b.no}</i></span>
                          <span className="yj-text">{b.text}</span>
                          <b>{clock(b.start * 60 - sec)} 뒤</b>
                        </div>
                      ))}
                    </div>
                  </div>}
              </>}
          </section>

          {/* 시간표 (요리마다 한 줄) */}
          <section className="yj-card">
            <div className="yj-card-h">
              <h2>시간표</h2>
              <div className="yj-legend">
                <span><i className="act" />손으로 하는 일</span><span><i className="wait" />기다리는 일 (끓이기 · 재우기)</span>
                {run === 'idle' && intro === 'done' && plan.sequential > plan.total && <button type="button" className="yj-replay" onClick={() => setReplay(x => x + 1)}>▶ 다시 보기</button>}
              </div>
            </div>
            {intro !== 'done' && <p className="yj-intro-cap" role="status">{intro === 'seq' ? `하나씩 따로 만들면 줄줄이 ${fmtMin(plan.sequential)}` : `기다리는 시간에 다른 요리를 끼워 넣으면 ${fmtMin(plan.total)}`}</p>}
            <div className={`yj-gantt ${intro !== 'done' ? `intro ${intro}` : ''} ${run !== 'idle' ? 'running' : ''}`} role="img" aria-label="요리별 조리 시간표">
              <div className="yj-axis">
                <div className="yj-name" />
                <div className="yj-track">{ticks.map(t => <span key={t} style={{ left: pos(t) }}>{t === 0 ? '시작' : `${t}분`}</span>)}</div>
              </div>
              {dishes.map((d, di) => (
                <div className="yj-lane" key={d.id} style={{ '--c': COLORS[di] }}>
                  <div className="yj-name" title={d.title}><DishPic d={d} /><span>{d.title}</span></div>
                  <div className="yj-track">
                    {ticks.map(t => <i key={t} className="yj-grid" style={{ left: pos(t) }} />)}
                    {run !== 'idle' && <i className="yj-now" style={{ left: pos(Math.min(nowMin, plan.total)) }} />}
                    {plan.blocks.filter(b => b.dish === di).map(b => {
                      // 장면 seq 에서는 "따로 만들 때" 위치(전체 = sequential 분), 그 외에는 실제 위치(전체 = total 분)
                      const seq = intro === 'seq'
                      const left = seq ? (seqStart[`${di}-${b.no}`] / plan.sequential) * 100 : (b.start / plan.total) * 100
                      const width = (b.min / (seq ? plan.sequential : plan.total)) * 100
                      // 조리 중: 끝난 단계(past) · 지금 하는 단계(cur) · 아직 안 한 단계(future)
                      const when = run === 'idle' ? '' : b.end <= nowMin ? 'past' : b.start <= nowMin ? 'cur' : 'future'
                      return (
                        <div key={b.key ?? b.no} className={`yj-block ${b.type} ${when} ${focus === `${di}-${b.no}` ? 'hi' : ''}`}
                          style={{ left: `${left}%`, width: `${width}%` }} title={`${b.start}~${b.end}분 · ${b.text}`}
                          onMouseEnter={() => setFocus(`${di}-${b.no}`)} onMouseLeave={() => setFocus(null)}>
                          {/* 지금 하는 단계는 아직 남은 부분을 연하게 덮어 "차오르는" 것처럼 보이게 함 */}
                          {when === 'cur' && <u style={{ left: `${Math.min(100, ((nowMin - b.start) / b.min) * 100)}%` }} />}
                          {/* 끝난 단계는 번호 대신 체크 표시 (아직 안 한 단계와 헷갈리지 않게) */}
                          <span>{when === 'past' ? '✓' : b.no}</span>
                        </div>
                      )
                    })}
                  </div>
                </div>
              ))}
            </div>
            <p className="yj-note">칸의 숫자는 그 요리의 몇 번째 단계인지예요. 칸에 마우스를 올리면 아래 순서에서 같은 단계가 표시돼요.</p>
          </section>

          {/* 순서대로 따라 하기 */}
          <section className="yj-card">
            <div className="yj-card-h"><h2>이 순서대로 하면 돼요</h2></div>
            <ol className="yj-steps">
              {plan.blocks.map(b => (
                <li key={b.key ?? `${b.dish}-${b.no}`} className={focus === `${b.dish}-${b.no}` ? 'hi' : ''}
                  onMouseEnter={() => setFocus(`${b.dish}-${b.no}`)} onMouseLeave={() => setFocus(null)}>
                  {/* "0분"은 무엇을 하라는 건지 헷갈린다는 피드백 → 시작 기준 시각으로 표시 */}
                  <span className="yj-time">{b.start === 0 ? '바로' : `${b.start}분 뒤`}</span>
                  {/* 제목은 … 로 잘려도 단계 번호(i)는 항상 보이게 따로 둠 */}
                  <span className="yj-dish" style={{ '--c': COLORS[b.dish] }} title={`${b.dishTitle} ${b.no}단계`}><DishPic d={dishes[b.dish]} /><b>{b.dishTitle}</b><i>{b.no}</i></span>
                  <span className="yj-text">{b.text}</span>
                  <span className={`yj-kind ${b.type}`}>{b.type === 'wait' ? `기다리기 ${b.min}분` : `${b.min}분 동안`}</span>
                </li>
              ))}
              <li className="done"><span className="yj-time">{plan.total}분 뒤</span><span className="yj-text"><b>모든 요리 완성</b></span></li>
            </ol>
            <p className="yj-note">
              {calcBy === 'server'
                ? <>계산: 서버(timeline 서비스)가 화구 {remote.burners}개 기준으로 짰어요. 한 요리 안에서는 순서를 지키고, 손으로 하는 일은 한 번에 하나만 해요.{remote.warnings.length > 0 && <> {remote.warnings.join(' · ')}.</>}</>
                : <>계산: 브라우저{source === 'api' ? '(서버 계산을 못 받아서 대신 계산)' : '(예시 조합)'}. 한 요리 안에서는 순서를 지키고, 손으로 하는 일은 한 번에 하나만 해요. 시간은 조리 순서 글에 적힌 값(예: 10분)을 쓰고, 없으면 어림한 값이에요.</>}
              {source === 'api' && <> 레시피 원문은 <Link to="/recipes">레시피 검색</Link>에서 볼 수 있어요.</>}
            </p>
          </section>
        </div>
      </div>
    </div>
  )
}
