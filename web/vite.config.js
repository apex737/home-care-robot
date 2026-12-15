import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// /api 요청은 Spring 서버(8080)로 넘긴다. 서버에 CORS 설정이 필요 없다.
// 서버가 다른 PC 에 있으면: API_TARGET=http://192.168.0.10:8080 npm run dev
const target = process.env.API_TARGET || 'http://localhost:8080'

export default defineConfig({
  plugins: [vue()],
  server: {
    host: true, // 같은 LAN 의 다른 PC·태블릿에서도 열 수 있게
    port: 5173,
    proxy: {
      '/api': { target, changeOrigin: true },
    },
  },
  // npm run build → Spring 이 함께 제공 (http://<서버IP>:8080 하나로 관제 화면까지)
  build: {
    outDir: '../server/src/main/resources/static',
    emptyOutDir: true,
  },
})
