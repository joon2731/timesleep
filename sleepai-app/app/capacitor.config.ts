import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'kr.sleepai.app',
  appName: 'sleep ai',
  webDir: 'dist',
  server: {
    // 보드는 로컬 Wi-Fi에서 일반 HTTP로 응답한다. 앱 화면도 http로 띄워야
    // Android WebView가 보드 요청을 막지 않는다.
    androidScheme: 'http',
    cleartext: true,
  },
};

export default config;
