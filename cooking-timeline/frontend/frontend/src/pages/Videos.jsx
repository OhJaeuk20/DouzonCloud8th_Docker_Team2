// 인기 영상: 지금 많이 보는 요리 유튜브 영상 순위 (GET /api/v1/videos/trending · 8002)
// 순위는 백엔드가 "하루 평균 조회수"로 매김. 영상은 저장하지 않고, 누르면 유튜브가 새 창으로 열림
import { useState } from 'react'
import { api } from '../api'
import { useApi, State } from '../components/ui'

const TOP = 5                                      // 맨 위에 크게 보여 줄 개수
const STEP = 24                                    // 한 번에 보여 줄 개수 ("더 보기"를 누르면 이만큼씩 늘어남)
const man = n => (n == null ? '-' : n >= 10000 ? `${(n / 10000).toFixed(n >= 100000 ? 0 : 1)}만` : Number(n).toLocaleString())
const len = s => (s == null ? '' : `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`)
const day = t => { const d = new Date(t); return Number.isNaN(+d) ? '' : `${d.getMonth() + 1}월 ${d.getDate()}일` }

// 어제와 비교한 순위 변화
function Move({ v }) {
  if (v.trend === 'new') return <em className="new">NEW</em>
  const n = Math.abs(v.rank_change || 0)
  if (v.trend === 'up') return <em className="up" aria-label={`${n}계단 오름`}>▲ {n}</em>
  if (v.trend === 'down') return <em className="down" aria-label={`${n}계단 내림`}>▼ {n}</em>
  return <em aria-label="순위 그대로">–</em>
}

// 영상 한 칸 (사진 · 순위 · 제목 · 조회수)
function Card({ v }) {
  return (
    <li>
      <a href={`https://www.youtube.com/watch?v=${encodeURIComponent(v.video_id)}`} target="_blank" rel="noreferrer" title={v.title}>
        <div className="yj-vthumb">
          <img src={v.thumbnail_url} alt="" loading="lazy" referrerPolicy="no-referrer" />
          <b>{v.rank}</b>
          <i aria-hidden="true"><svg width="20" height="20" viewBox="0 0 24 24"><path d="M8 5v14l11-7z" fill="currentColor" /></svg></i>
          <span>{len(v.duration_sec)}</span>
        </div>
        <strong>{v.title}</strong>
        <small>{v.channel}</small>
        <small className="yj-vstat"><Move v={v} /> 하루 {man(v.views_per_day)}회 · 전체 {man(v.view_count)}회</small>
      </a>
    </li>
  )
}

export default function Videos() {
  const { data, loading, error } = useApi(() => api.videosTrending(100), [])
  const [only, setOnly] = useState('all')          // all = 전체, new = 오늘 새로 순위에 들어온 영상
  const [show, setShow] = useState(STEP)
  const all = data?.videos || []
  const list = only === 'new' ? all.filter(v => v.trend === 'new') : all
  // 전체 보기에서는 1~5위를 맨 위에 크게 따로 보여 주고, 아래 목록은 6위부터 시작
  const top = only === 'all' ? list.slice(0, TOP) : []
  const rest = list.slice(top.length)
  const pick = k => { setOnly(k); setShow(STEP) }
  return (
    <div className="yj-tl">
      <div className="yj-bleed yj-pagehead">
        <div className="yj-in">
          <h1>인기 요리 영상</h1>
          <p>지금 유튜브에서 많이 보는 요리 영상이에요{data?.fetched_at ? ` · ${day(data.fetched_at)} 기준` : ''}</p>
        </div>
      </div>
      <State loading={loading} error={error} empty={data && !all.length && '아직 모은 영상이 없어요.'}>
        <div className="yj-vtabs" role="group" aria-label="영상 고르기">
          {[['all', '전체', all.length], ['new', '새로 뜬 영상', all.filter(v => v.trend === 'new').length]].map(([k, l, n]) => (
            <button key={k} type="button" aria-pressed={only === k} className={only === k ? 'on' : ''} onClick={() => pick(k)}>{l} <small>{n}</small></button>
          ))}
        </div>
        {top.length > 0 && (
          <section className="yj-vtop">
            <h2>지금 인기 TOP {top.length}</h2>
            <ol className="yj-videos">{top.map(v => <Card key={v.video_id} v={v} />)}</ol>
          </section>
        )}
        <ul className="yj-videos">
          {rest.slice(0, show).map(v => (
            <Card key={v.video_id} v={v} />
          ))}
        </ul>
        {show < rest.length && <div className="yj-vmore"><button type="button" className="dn-btn line" onClick={() => setShow(n => n + STEP)}>더 보기 ({rest.length - show}개 남음)</button></div>}
      </State>
    </div>
  )
}
