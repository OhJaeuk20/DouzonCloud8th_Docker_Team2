import { useEffect, useLayoutEffect, useState } from 'react'
import { Routes, Route, Link, NavLink, Navigate, useNavigate, useLocation, useNavigationType, useParams } from 'react-router-dom'
import { api, auth, directApi } from './api'
import { BRAND, FEATURES } from './config'
import Home from './pages/Home'
import Timeline from './pages/Timeline'
import { Main, Candidates } from './pages/Recommend'
import Explore from './pages/Explore'
import RecipeList from './pages/RecipeList'
import RecipeDetail from './pages/RecipeDetail'
import Fridge from './pages/Fridge'
import Videos from './pages/Videos'
import Worldcup from './pages/Worldcup'
import MenuDetail from './pages/MenuDetail'
import Trends from './pages/Trends'
import { Login, Signup } from './pages/Auth'
import { ErrorBoundary } from './components/ui'
import MyPage from './pages/MyPage'
import Admin from './pages/Admin'
import Compare from './pages/Compare'
import ChatBot from './components/ChatBot'
import OmmMark from './components/OmmMark'
import Wordmark from './components/Wordmark'
import SearchBox from './components/SearchBox'
import Search from './pages/Search'
import { CompareBar } from './components/dn'
import { BasketBar } from './components/Basket'

// 위쪽 가로 메뉴 (옛 OMM 의 3단 헤더 = 안내 줄 + 큰 검색줄 + 전체 메뉴 띠 를 한 줄로 줄임)
// [주소, 이름, 현재 위치인지 판단하는 함수]
// 넷째 칸이 true 인 메뉴는 옛 OMM 전용 화면 → config.js 의 FEATURES.legacyPages 가 false 면 숨김
const NAV_ALL = [
  ['/timeline', '병렬 타임라인', p => p.startsWith('/timeline')],
  ['/menu', '메뉴 추천', p => p === '/menu' || p.startsWith('/recommend') || p.startsWith('/menus') || p.startsWith('/compare'), true],
  ['/fridge', '부족 재료 찾기', p => p.startsWith('/fridge')],
  ['/recipes', '레시피', p => p.startsWith('/recipes')],
  ['/videos', '인기 영상', p => p.startsWith('/videos')],
  ['/worldcup', '음식 월드컵', p => p.startsWith('/worldcup')],
  ['/explore', '재료 시세', p => p.startsWith('/explore'), true],
  ['/trends', '트렌드', p => p.startsWith('/trends'), true],
]
const NAV = NAV_ALL.filter(n => FEATURES.legacyPages || !n[3])

function Header() {
  const navigate = useNavigate()
  const { pathname, key } = useLocation()
  const [open, setOpen] = useState(false)          // 좁은 화면에서 왼쪽 사이드바가 열렸는지
  const loggedIn = Boolean(auth.token())
  useEffect(() => setOpen(false), [key])           // 메뉴나 검색으로 화면을 옮기면 사이드바를 닫음
  useEffect(() => {                                // Esc 키로 닫기 · 화면을 다시 넓히면 닫기
    if (!open) return
    const onKey = e => { if (e.key === 'Escape') setOpen(false) }
    const wide = window.matchMedia('(min-width: 1161px)')
    const onWide = e => { if (e.matches) setOpen(false) }
    document.addEventListener('keydown', onKey); wide.addEventListener('change', onWide)
    return () => { document.removeEventListener('keydown', onKey); wide.removeEventListener('change', onWide) }
  }, [open])
  return (
    <header className="yj-gnb">
      <div className="yj-in">
        {/* 좁은 화면에서만 보이는 메뉴 버튼 (왼쪽). 누르면 사이드바가 왼쪽에서 나옴 */}
        <button type="button" className="yj-burger" aria-expanded={open} aria-label="메뉴 열기" onClick={() => setOpen(true)}>
          <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>
        </button>
        {/* 로고: <a href="/"> 로 둬서 누르면 첫 화면을 새로 불러옴 (예시 조합도 새로 섞임) */}
        <a href="/" className="yj-logo" aria-label={`${BRAND.name} 처음으로`}><Wordmark height={46} label={BRAND.name} /></a>
        {/* 넓은 화면: 가로 메뉴. 새 메뉴는 위 NAV_ALL 에 한 줄 추가하면 가로 메뉴와 사이드바에 같이 나옴 */}
        <nav aria-label="주 메뉴" className="yj-nav">
          {NAV.map(([to, label, match]) => <Link key={to} to={to} className={match(pathname) ? 'on' : ''}>{label}</Link>)}
        </nav>
        {/* 첫 화면은 가운데 큰 검색창이 있으니 위쪽 작은 검색창을 자리만 남기고 숨김 (다른 화면은 그대로) */}
        <div className="yj-gsearch" style={{ visibility: pathname === '/' ? 'hidden' : 'visible' }}><SearchBox /></div>
        <div className="yj-auth">
          {loggedIn ? <>
            <NavLink to="/mypage">{auth.nickname() || '내'}님</NavLink>
            {auth.isAdmin() && <NavLink to="/admin">관리</NavLink>}
            <button type="button" onClick={async () => { if (await api.logout()) navigate('/'); else window.alert('로그아웃이 안 됐어요. 잠시 뒤 다시 눌러 주세요.') }}>로그아웃</button>
          </> : <>
            <NavLink to="/login">로그인</NavLink>
            <NavLink to="/signup" className="yj-join">회원가입</NavLink>
          </>}
        </div>
      </div>
      {/* 왼쪽 사이드바: 바깥(어두운 부분)을 누르거나 ✕ · Esc 로 닫음 */}
      {open && (
        <div className="yj-drawer" onClick={e => { if (e.target === e.currentTarget) setOpen(false) }}>
          <div className="yj-drawer-in" role="dialog" aria-modal="true" aria-label="메뉴">
            <div className="yj-drawer-h"><b>메뉴</b><button type="button" aria-label="메뉴 닫기" autoFocus onClick={() => setOpen(false)}>✕</button></div>
            <SearchBox />
            <nav aria-label="사이드 메뉴">
              {NAV.map(([to, label, match]) => <Link key={to} to={to} className={match(pathname) ? 'on' : ''}>{label}</Link>)}
            </nav>
          </div>
        </div>
      )}
    </header>
  )
}

// 아래쪽 안내 (서비스 소개 · 메뉴 · 데이터 출처)
function Footer() {
  return (
    <footer className="yj-foot">
      <div className="yj-in">
        <div className="yj-foot-brand">
          <a href="/" className="yj-logo"><Wordmark height={36} label={BRAND.name} /></a>
          <p>{BRAND.tagline}</p>
          <p>옛 OMM(오늘 뭐 먹지)을 이어받아 도커로 다시 만든 2팀 프로젝트</p>
        </div>
        <div><b>서비스</b><Link to="/timeline">병렬 조리 타임라인</Link><Link to="/fridge">부족 재료 찾기</Link><Link to="/recipes">레시피 검색</Link><Link to="/videos">인기 요리 영상</Link><Link to="/worldcup">음식 월드컵</Link></div>
        {FEATURES.legacyPages && <div><b>둘러보기</b><Link to="/menu">메뉴 추천</Link><Link to="/explore">재료 시세</Link><Link to="/trends">음식 트렌드</Link></div>}
        <div><b>내 정보</b><Link to="/mypage?tab=meals">먹은 기록</Link><Link to="/mypage?tab=prefs">취향 설정</Link>{FEATURES.legacyPages && <Link to="/admin">관리자</Link>}</div>
      </div>
      <div className="yj-in yj-foot-src">데이터: 만개의레시피(수업용 · 원문 링크 연결), YouTube Data API · 예시 사진: Pexels(무료 라이선스)</div>
    </footer>
  )
}

// 백엔드를 직접 부르는데 연결이 안 될 때 나오는 안내.
// 백엔드는 https://yorijori.kro.kr 에서 연 화면만 허용함(CORS). IP 주소(229)로 들어오면 데이터가 안 나오므로 새 주소로 보냄
function ApiDown() {
  const [down, setDown] = useState(false)
  useEffect(() => {
    const on = () => setDown(true)
    window.addEventListener('yj-api-down', on)
    return () => window.removeEventListener('yj-api-down', on)
  }, [])
  if (!down || !directApi) return null
  // 백엔드 주소 api.yorijori.kro.kr 에서 앞의 api. 만 뗀 것이 사이트 주소
  const site = new URL(directApi).hostname.replace(/^api\./, '')
  const wrongAddr = window.location.hostname !== site
  return (
    <div className="yj-apidown" role="alert">
      <p><b>데이터를 못 불러왔어요.</b> {wrongAddr ? <>사이트 주소가 <b>{site}</b> 로 바뀌었어요. 새 주소로 들어와 주세요.</> : '백엔드가 잠깐 멈췄을 수 있어요. 잠시 뒤 새로고침해 주세요.'}</p>
      {wrongAddr && <a className="dn-btn" href={`https://${site}/`}>새 주소로 가기</a>}
      <button type="button" className="dn-btn line" onClick={() => window.location.reload()}>새로고침</button>
    </div>
  )
}

const ToExplore =() => { const { id } = useParams(); return <Navigate to={`/explore?id=${id}`} replace /> }

export default function App() {
  const loc = useLocation()
  // 다른 화면으로 옮기면 맨 위부터 보여 줌 (예: 목록 아래쪽에서 '타임라인 만들기'). 뒤로 가기(POP)는 보던 자리로 돌아가야 해서 뺌
  const navType = useNavigationType()
  useLayoutEffect(() => { if (navType !== 'POP') window.scrollTo({ top: 0, behavior: 'instant' }) }, [loc.pathname])  // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="v3 dn">
      <Header />
      <ApiDown />
      <main className="v3-main">
        <ErrorBoundary resetKey={loc.pathname + loc.search}>
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/menu" element={<Main />} />
            <Route path="/timeline" element={<Timeline />} />
            <Route path="/recommend" element={<Candidates />} />
            <Route path="/menus/:id" element={<MenuDetail />} />
            <Route path="/insight" element={<Navigate to="/explore" replace />} />
            <Route path="/explore" element={<Explore />} />
            <Route path="/ingredients/:id" element={<ToExplore />} />
            <Route path="/trends" element={<Trends />} />
            <Route path="/search" element={<Search />} />
            <Route path="/recipes" element={<RecipeList />} />
            <Route path="/recipes/:id" element={<RecipeDetail />} />
            <Route path="/fridge" element={<Fridge />} />
            <Route path="/videos" element={<Videos />} />
            <Route path="/worldcup" element={<Worldcup />} />
            <Route path="/compare" element={<Compare />} />
            <Route path="/analysis" element={<Navigate to={`/admin?tab=analysis${loc.search.replace('?', '&')}`} replace />} />
            <Route path="/login" element={<Login />} />
            <Route path="/signup" element={<Signup />} />
            <Route path="/mypage" element={<MyPage />} />
            <Route path="/admin" element={<Admin />} />
            <Route path="*" element={<div className="state">없는 페이지예요. <Link to="/">메인으로</Link></div>} />
          </Routes>
        </ErrorBoundary>
      </main>
      <Footer />
      <BasketBar />
      {FEATURES.legacyPages && <CompareBar />}
      {FEATURES.legacyPages && <ChatBot />}
    </div>
  )
}
