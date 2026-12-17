// 근처 가게 지도 (부족 재료 찾기 화면의 내 냉장고 아래)
//   ① 내 위치(브라우저 위치 권한) → ② GET /api/v1/stores/nearby (8005 store, 카카오 로컬 검색 결과) → ③ 지도에 번호 핀 + 거리순 목록
// 지도 그림: 카카오 지도 JavaScript SDK (키는 config.js). 지도를 못 불러와도 가게 목록은 그대로 나옴
// 이 화면은 위치를 저장하지 않음. 가게를 찾을 때 주소(lat · lng)에 담아 백엔드로 보냄
import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { KAKAO_JS_KEY } from '../config'

const TYPES = [['mart', '마트'], ['convenience', '편의점'], ['market', '시장']]
const RADII = [[1000, '1km'], [3000, '3km'], [5000, '5km']]      // 백엔드가 받는 최대 반경이 5000
const CITY_HALL = { lat: 37.5663, lng: 126.9779 }                // 위치를 못 받았을 때 보여 줄 곳
const meter = m => (m == null ? '' : m < 1000 ? `${Math.round(m)}m` : `${(m / 1000).toFixed(1)}km`)
// 카카오맵 링크만 씀. http 로 오는 것은 https 로 바꿈
const kakaoUrl = u => (/^https?:\/\/place\.map\.kakao\.com\//.test(u || '') ? u.replace(/^http:/, 'https:') : null)

// 카카오 지도 프로그램은 지도가 처음 필요할 때 한 번만 받음 (다른 화면은 느려지지 않게)
let sdk
const loadKakao = () => (sdk ??= new Promise((ok, no) => {
  const fail = () => { sdk = null; no(new Error('kakao')) }      // 실패하면 다음에 다시 시도
  const el = document.createElement('script')
  el.src = `https://dapi.kakao.com/v2/maps/sdk.js?appkey=${KAKAO_JS_KEY}&libraries=services&autoload=false`
  el.onload = () => (window.kakao?.maps?.load ? window.kakao.maps.load(() => ok(window.kakao.maps)) : fail())
  el.onerror = fail
  document.head.append(el)
}))

export function NearbyStores() {
  const [type, setType] = useState('mart')
  const [radius, setRadius] = useState(1000)
  const [center, setCenter] = useState(null)       // { lat, lng, mine(내 위치인지) }
  const [list, setList] = useState(null)           // 가게 목록
  const [total, setTotal] = useState(0)
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [moved, setMoved] = useState(false)        // 지도를 손으로 옮겼는지
  const [sel, setSel] = useState(-1)
  const [place, setPlace] = useState('')           // 직접 적은 동네 · 역 이름
  const [mapErr, setMapErr] = useState(false)      // 지도를 못 불러왔는지
  const box = useRef(null), map = useRef(null), pins = useRef([]), popup = useRef(null)

  // 내 위치 받기. 거절하거나 못 받으면 서울시청 근처를 보여 주고, 지도를 옮겨 찾게 안내
  function locate() {
    setMsg(''); setBusy(true)
    const fail = why => { setBusy(false); setMsg(`${why} 우선 서울시청 근처를 보여 줘요. 역이나 건물 이름을 적으면 그 근처를 찾아요.`); setCenter({ ...CITY_HALL, mine: false }) }
    if (!navigator.geolocation) return fail('이 브라우저는 위치를 알려 주지 않아요.')
    navigator.geolocation.getCurrentPosition(
      p => {
        setBusy(false)
        // accuracy = 브라우저가 말하는 오차(m). PC 는 GPS 가 없어 와이파이 · IP 로 짐작하므로 크게 틀릴 수 있음
        const err = p.coords.accuracy
        // 5km 넘게 틀릴 수 있으면 엉뚱한 동네라서 지도에 쓰지 않음. 칸에 적어 둔 이름이 있으면 그걸로 찾음
        if (err > 5000) {
          if (place.trim()) return findPlace()
          return setMsg(`이 기기는 정확한 위치를 몰라요 (오차 약 ${Math.round(err / 1000)}km). 역이나 건물 이름을 적고 ‘찾기’를 눌러 주세요.`)
        }
        if (err > 200) setMsg(`이 기기가 알려 준 위치는 약 ${meter(err)}까지 틀릴 수 있어요. 다르면 역이나 건물 이름으로 찾아 주세요.`)
        setCenter({ lat: p.coords.latitude, lng: p.coords.longitude, mine: true })
      },
      e => fail(e.code === 1 ? '위치 권한이 꺼져 있어요.' : '지금 위치를 찾지 못했어요.'),
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 })
  }

  // 역 · 건물 · 동네 이름으로 위치 찾기 (카카오 지도 SDK). 주소처럼 생긴 말은 주소 검색부터, 나머지는 장소 이름 검색부터
  async function findPlace(e) {
    e?.preventDefault()
    const v = place.trim()
    if (!v) return
    setMsg(''); setBusy(true)
    try {
      const K = await loadKakao(), S = K.services
      const ask = f => new Promise((ok, no) => f((d, st) => (st === S.Status.OK ? ok(d[0]) : st === S.Status.ZERO_RESULT ? ok(null) : no(new Error(st)))))
      const byAddr = () => ask(cb => new S.Geocoder().addressSearch(v, cb)), byName = () => ask(cb => new S.Places().keywordSearch(v, cb))
      const isAddr = /(동|읍|면|리|구|군|시|로|길|가|\d)$/.test(v)
      const hit = isAddr ? await byAddr() || await byName() : await byName() || await byAddr()
      if (!hit) return setMsg(`‘${v}’을(를) 찾지 못했어요. 지도는 그대로예요. 가까운 역 이름으로 다시 찾아 주세요.`)
      setMsg(`‘${hit.place_name || hit.address_name}’ 근처예요.`)
      setCenter({ lat: +hit.y, lng: +hit.x, mine: false })
    } catch { setMsg('위치 검색이 안 돼요. 잠시 뒤 다시 해 주세요.') } finally { setBusy(false) }
  }

  // 위치 · 종류 · 반경이 바뀌면 가게를 다시 부름 (백엔드가 한 번에 최대 15곳을 줌)
  useEffect(() => {
    if (!center) return
    let on = true
    setBusy(true); setSel(-1)
    api.storesNearby({ lat: center.lat, lng: center.lng, type, radius, size: 15 }).then(
      r => { if (on) { const d = (r?.data || []).slice().sort((a, b) => a.distance_m - b.distance_m); setList(d); setTotal(r?.page?.total ?? d.length) } },
      e => { if (on) { setList([]); setTotal(0); setMsg(`가게를 불러오지 못했어요: ${e.message}`) } },
    ).finally(() => on && setBusy(false))
    return () => { on = false }
  }, [center, type, radius])

  // 가게 이름 · 거리 · 주소 말풍선. 밖에서 온 글자라 HTML 이 아니라 글자로만 넣음
  function showPopup(K, s) {
    popup.current?.setMap(null)
    const el = document.createElement('div'), b = document.createElement('b'), p = document.createElement('div')
    el.className = 'yj-pop'; b.textContent = s.name; p.textContent = `${meter(s.distance_m)} · ${s.address || ''}`; el.append(b, p)
    popup.current = new K.CustomOverlay({ map: map.current, position: new K.LatLng(s.lat, s.lng), content: el, yAnchor: 1, zIndex: 10 })
  }

  // 지도 그리기
  useEffect(() => {
    if (!center || !list) return
    let on = true
    loadKakao().then(K => {
      if (!on || !box.current) return
      setMapErr(false)
      const at = new K.LatLng(center.lat, center.lng)
      if (!map.current) {
        map.current = new K.Map(box.current, { center: at, level: 5 })
        map.current.addControl(new K.ZoomControl(), K.ControlPosition.RIGHT)
        // PC 에서는 화면을 내리다가 지도가 커지지 않게 휠 확대를 끔 (폰의 두 손가락 확대는 그대로)
        if (!window.matchMedia('(pointer: coarse)').matches) map.current.setZoomable(false)
        K.event.addListener(map.current, 'dragend', () => setMoved(true))
      }
      popup.current?.setMap(null); pins.current.forEach(o => o.setMap(null))
      const bounds = new K.LatLngBounds(); bounds.extend(at)
      const pin = (pos, cls, text, title, onClick) => {
        const el = document.createElement(onClick ? 'button' : 'div')
        el.className = `yj-pin ${cls}`; el.textContent = text; el.title = title
        if (onClick) { el.type = 'button'; el.setAttribute('aria-label', title); el.addEventListener('click', onClick) }
        return new K.CustomOverlay({ map: map.current, position: pos, content: el, yAnchor: .5, xAnchor: .5, clickable: Boolean(onClick), zIndex: onClick ? 2 : 1 })
      }
      pins.current = [...list.map((s, i) => {
        const pos = new K.LatLng(s.lat, s.lng); bounds.extend(pos)
        return pin(pos, '', String(i + 1), s.name, () => { setSel(i); showPopup(K, s) })
      }), pin(at, 'me', '', center.mine ? '내 위치' : '찾는 위치')]
      map.current.relayout()
      map.current.setBounds(bounds, 36, 36, 36, 36)
      if (map.current.getLevel() < 3) map.current.setLevel(3)      // 가게가 한 곳뿐일 때 너무 가까이 보이지 않게
      setMoved(false)
    }, () => on && setMapErr(true))
    return () => { on = false }
  }, [center, list])

  const here = () => { const c = map.current.getCenter(); setMsg(''); setCenter({ lat: c.getLat(), lng: c.getLng(), mine: false }) }
  const pick = i => { setSel(i); const s = list[i], K = window.kakao?.maps; if (map.current && K) { map.current.panTo(new K.LatLng(s.lat, s.lng)); showPopup(K, s) } }

  const placeForm = (
    <form className="yj-search" style={{ marginTop: 10 }} onSubmit={findPlace}>
      <input value={place} onChange={e => setPlace(e.target.value)} placeholder="역 · 건물 · 동네 이름" aria-label="역 · 건물 · 동네 이름" />
      <button type="submit" className="dn-btn line" disabled={busy}>찾기</button>
    </form>
  )

  return (
    <section className="yj-card yj-near">
      <h2>근처에서 장보기</h2>
      {!center && <>
        <p className="yj-note">부족한 재료를 살 수 있는 가까운 가게를 지도로 보여 줘요.</p>
        <button type="button" className="dn-btn" disabled={busy} onClick={locate}>{busy ? '위치를 찾는 중이에요…' : '내 위치로 찾기'}</button>
        {placeForm}
        {msg && <p className="yj-msg" role="status">{msg}</p>}
        <p className="yj-tag">버튼을 누르면 브라우저가 위치 권한을 물어봐요. 위치는 가까운 가게를 찾는 데만 써요.</p>
      </>}
      {center && <>
        <div className="yj-near-opt" role="group" aria-label="가게 종류">
          {TYPES.map(([k, n]) => <button key={k} type="button" aria-pressed={type === k} onClick={() => setType(k)}>{n}</button>)}
        </div>
        <div className="yj-near-opt sm" role="group" aria-label="찾는 거리">
          {RADII.map(([k, n]) => <button key={k} type="button" aria-pressed={radius === k} onClick={() => setRadius(k)}>{n}</button>)}
          <button type="button" className="re" onClick={locate}>내 위치</button>
        </div>
        {placeForm}
        {msg && <p className="yj-msg" role="status">{msg}</p>}
        {mapErr && <p className="yj-empty" style={{ marginTop: 12 }}>지도를 불러오지 못했어요. 아래 목록은 그대로 볼 수 있어요.</p>}
        <div className="yj-map-wrap" hidden={mapErr}>
          <div ref={box} className="yj-map" aria-label="근처 가게 지도" />
          {moved && <button type="button" className="dn-btn yj-map-here" onClick={here}>이 위치에서 찾기</button>}
        </div>
        {busy && <p className="yj-tag">가게를 찾는 중이에요…</p>}
        {!busy && list?.length === 0 && <p className="yj-empty" style={{ marginTop: 12 }}>{radius / 1000}km 안에 없어요. 거리를 넓혀 보세요.</p>}
        {list?.length > 0 && <>
          <p className="yj-tag">{total > list.length ? `${total}곳 중 가까운 ${list.length}곳` : `${list.length}곳`} · 가까운 순</p>
          <ol className="yj-near-list">
            {list.map((s, i) => (
              <li key={`${s.name}-${s.lat}-${s.lng}`} className={sel === i ? 'on' : ''}>
                <button type="button" onClick={() => pick(i)}><i>{i + 1}</i><span><b>{s.name}</b><small>{meter(s.distance_m)} · {s.address}</small></span></button>
                {kakaoUrl(s.place_url) && <a href={kakaoUrl(s.place_url)} target="_blank" rel="noreferrer" aria-label={`${s.name} 카카오맵에서 보기`}>길찾기 ↗</a>}
              </li>
            ))}
          </ol>
        </>}
        <p className="yj-tag">가게 정보 · 지도: 카카오</p>
      </>}
    </section>
  )
}