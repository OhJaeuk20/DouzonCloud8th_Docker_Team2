import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import './styles.css'
import './dn.css'
// 요리조리 색 · 흰 배경 · 타임라인 화면 스타일 (맨 마지막에 불러와서 위 스타일을 덮어씀)
import './yorijori.css'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>
)
