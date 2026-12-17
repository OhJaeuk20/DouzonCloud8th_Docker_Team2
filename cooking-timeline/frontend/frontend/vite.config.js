import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

// 개발용(npm run dev) 설정. 컨테이너에서는 nginx 가 /api 를 백엔드로 넘기므로 아래 proxy 는 쓰이지 않음.
// .env.local 에 VITE_API_BASE=/ 를 넣으면 /api 요청을 API_TARGET 으로 넘김.
// VITE_API_BASE 가 없으면 public/mock-data.json 예시 데이터로 동작.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  return {
    plugins: [react()],
    server: { port: 5173, proxy: { '/api': { target: env.API_TARGET || 'http://localhost:8000', changeOrigin: true } } },
  }
})
