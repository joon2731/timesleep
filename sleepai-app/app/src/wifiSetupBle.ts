// BLE 연결 (@capacitor-community/bluetooth-le). iOS·Android 앱과 Web Bluetooth가 되는 브라우저(크롬)에서 동작한다.
// 아이폰 Safari는 Web Bluetooth가 없어 앱으로만 된다.
import { BleClient } from '@capacitor-community/bluetooth-le';
import { Capacitor } from '@capacitor/core';
import { RX_UUID, SERVICE_UUID, TX_UUID, type Transport } from './wifiSetup';

export function bleAvailable(): boolean {
  return Capacitor.isNativePlatform() || (typeof navigator !== 'undefined' && 'bluetooth' in navigator);
}

/** 근처의 설치 대기 중인 보드를 고른다. 플랫폼의 기기 선택 창이 뜬다 */
export async function pickBoard(): Promise<{ deviceId: string; name?: string }> {
  await BleClient.initialize({ androidNeverForLocation: true });
  const d = await BleClient.requestDevice({ services: [SERVICE_UUID] });
  return { deviceId: d.deviceId, name: d.name };
}

export async function openBle(deviceId: string): Promise<Transport> {
  let onData: ((d: Uint8Array) => void) | null = null;
  let onClose: (() => void) | null = null;
  await BleClient.connect(deviceId, () => onClose?.());
  await BleClient.startNotifications(deviceId, SERVICE_UUID, TX_UUID, (v) => {
    onData?.(new Uint8Array(v.buffer, v.byteOffset, v.byteLength));
  });
  return {
    write: (d) => BleClient.write(deviceId, SERVICE_UUID, RX_UUID, new DataView(d.buffer, d.byteOffset, d.byteLength)),
    onData: (cb) => { onData = cb; },
    onClose: (cb) => { onClose = cb; },
    close: async () => {
      try { await BleClient.stopNotifications(deviceId, SERVICE_UUID, TX_UUID); } catch { /* 이미 끊김 */ }
      await BleClient.disconnect(deviceId);
    },
  };
}

/** BLE 권한 거부 등 플랫폼 오류를 사용자 문구로 */
export function bleErrorText(e: unknown): string {
  const msg = e instanceof Error ? e.message : String(e);
  if (/cancel/i.test(msg)) return '';
  if (/unauthorized|denied|permission/i.test(msg)) {
    return '블루투스 권한이 꺼져 있어요. 설정 앱에서 sleep ai의 블루투스를 켜 주세요.';
  }
  if (/disabled|powered off|not enabled/i.test(msg)) return '폰의 블루투스를 켜 주세요.';
  if (/unsupported|not supported/i.test(msg)) return '이 기기에서는 블루투스를 쓸 수 없어요.';
  return `보드에 블루투스로 연결하지 못했어요. 보드 가까이에서 다시 시도해 주세요. (${msg})`;
}

// ---- 개발용 가짜 보드 (npm run dev에서 #/wifi-setup?fake=1). 보드 쪽 FakeBackend와 같은 값

export function fakeTransport(): Transport {
  const CODE = '123456';
  const PASSWORD = 'sleepai123';
  const networks = [
    { ssid: 'Home-2.4G', signal: 82, secure: true },
    { ssid: 'Cafe Free WiFi', signal: 55, secure: false },
    { ssid: 'Office:2F', signal: 40, secure: true },
  ];
  let onData: ((d: Uint8Array) => void) | null = null;
  let authed = false;
  let fails = 0;
  const enc = new TextEncoder();
  const reply = (m: object, ms = 300) =>
    setTimeout(() => onData?.(enc.encode(JSON.stringify(m) + '\n')), ms);
  let buf = '';
  return {
    async write(d) {
      buf += new TextDecoder().decode(d);
      let i: number;
      while ((i = buf.indexOf('\n')) >= 0) {
        const m = JSON.parse(buf.slice(0, i));
        buf = buf.slice(i + 1);
        if (m.op === 'hello') {
          authed = false;
          reply({ op: 'hello', proto: 1, device_id: 'sleepai-fake', name: 'sleep ai (fake)', port: 8000,
            wifi: { connected: false, ssid: null, ip: null } });
        } else if (m.op === 'auth') {
          if (m.code === CODE) { authed = true; fails = 0; reply({ op: 'auth', ok: true }); }
          else if (++fails >= 5) { fails = 0; reply({ op: 'auth', ok: false, error: 'locked', retry_after: 60 }); }
          else reply({ op: 'auth', ok: false, error: 'bad_code', remaining: 5 - fails });
        } else if (!authed) {
          reply({ op: m.op, error: 'auth_required' });
        } else if (m.op === 'scan') {
          reply({ op: 'scan', networks }, 1000);
        } else if (m.op === 'connect') {
          reply({ op: 'connect', status: 'connecting', ssid: m.ssid }, 100);
          const net = networks.find((n) => n.ssid === m.ssid);
          if (!net) reply({ op: 'connect', status: 'failed', ssid: m.ssid, error: 'not_found' }, 2000);
          else if (net.secure && m.password !== PASSWORD) {
            reply({ op: 'connect', status: 'failed', ssid: m.ssid, error: 'auth_failed' }, 2000);
          } else {
            // 연결 후 /info 확인은 같은 컴퓨터의 보드 서버(board/, --source fake)로 이어진다
            reply({ op: 'connect', status: 'connected', ssid: m.ssid, ip: location.hostname || 'localhost',
              port: 8000, device_id: 'sleepai-fake' }, 2000);
          }
        }
      }
    },
    onData: (cb) => { onData = cb; },
    onClose: () => { /* 끊기지 않는다 */ },
    close: async () => { onData = null; },
  };
}
