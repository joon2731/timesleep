import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// base를 './'로 두어야 Capacitor가 앱 안에서 파일을 찾는다.
export default defineConfig({
  base: './',
  plugins: [react()],
  server: { port: 5173 },
});
