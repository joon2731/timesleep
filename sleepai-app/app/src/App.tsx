import { useEffect, useRef, useState } from 'react';
import { Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { board, onSignal, store, useConn } from './api';
import { relocate, remember } from './discovery';
import { flushPending, onPendingResult } from './pendingSettings';
import { SYNC_INTERVAL_MS, syncAll } from './sync';
import { fmtMin, hm } from './format';
import type { BoardEvent } from './types';
import Setup from './screens/Setup';
import DeviceSearch from './screens/DeviceSearch';
import Pairing from './screens/Pairing';
import Home from './screens/Home';
import SleepSettings from './screens/SleepSettings';
import ScheduleEdit from './screens/ScheduleEdit';
import History from './screens/History';
import SessionDetail from './screens/SessionDetail';
import Coaching from './screens/Coaching';
import Calibration from './screens/Calibration';
import DeviceInfo from './screens/DeviceInfo';
import WifiSetup from './screens/WifiSetup';

/** 연결 전 3개 화면(Setup → DeviceSearch → Pairing)을 거쳐야 나머지 화면에 들어간다 */
function Guard({ children }: { children: JSX.Element }) {
  if (!store.setupDone) return <Navigate to="/setup" replace />;
  if (!store.addr) return <Navigate to="/search" replace />;
  if (!store.token) return <Navigate to="/pair" replace />;
  return children;
}

export default function App() {
  const nav = useNavigate();
  const loc = useLocation();
  const [upgrade, setUpgrade] = useState(false);
  const [alarm, setAlarm] = useState<BoardEvent | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // 401이면 어느 화면에서든 Pairing으로, 426이면 업데이트 안내
  useEffect(() => onSignal((s) => {
    if (s === 'unauthorized') nav('/pair', { replace: true });
    if (s === 'upgrade') setUpgrade(true);
  }), [nav]);

  // 연결된 동안 /events를 수 초마다 조회해 입면·기상·알람을 받는다
  const connected = !!store.token && !['/setup', '/search', '/wifi-setup', '/pair'].includes(loc.pathname);
  const seq = useRef<number | undefined>(undefined);
  useEffect(() => {
    if (!connected) { seq.current = undefined; return; }
    let stop = false;
    const tick = async () => {
      if (document.hidden) return;
      try {
        const r = await board.events(seq.current);
        if (stop) return;
        seq.current = r.latest_seq;
        for (const e of r.events) {
          if (e.type === 'alarm') setAlarm(e);
          else if (e.type === 'sleep_onset') setToast('입면이 확정됐어요');
          else if (e.type === 'wake') setToast('기상이 감지됐어요');
          else if (e.type === 'session_end') setToast('수면 세션이 종료됐어요');
        }
      } catch { /* 연결 상태는 api.ts가 기록한다 */ }
    };
    tick();
    const id = setInterval(tick, 3000);
    return () => { stop = true; clearInterval(id); };
  }, [connected]);

  // 예전 버전에서 연결해 device_id가 없으면 한 번 받아 둔다 (다시 찾기에 필요)
  useEffect(() => {
    if (!connected || store.deviceId || !store.addr) return;
    const addr = store.addr;
    board.info(addr).then((info) => remember(addr, info)).catch(() => { /* 다음 실행 때 다시 */ });
  }, [connected]);

  // 연결이 끊기면 같은 device_id의 보드를 다시 찾아 주소를 고친다 (IP가 바뀐 경우).
  // 잠깐 끊긴 것일 수 있어 5초 뒤 처음 찾고, 이후 끊긴 동안 60초마다 다시 찾는다.
  const { online } = useConn();
  useEffect(() => {
    const deviceId = store.deviceId;
    if (!connected || online || !deviceId) return;
    const ctrl = new AbortController();
    let running = false;
    const attempt = async () => {
      if (running || document.hidden) return;
      running = true;
      try {
        const addr = await relocate(deviceId, ctrl.signal);
        if (addr && addr !== store.addr && !ctrl.signal.aborted) {
          store.addr = addr;
          setToast('보드 주소가 바뀌어 다시 연결했어요');
        }
      } finally {
        running = false;
      }
    };
    const first = setTimeout(attempt, 5000);
    const id = setInterval(attempt, 60000);
    return () => { ctrl.abort(); clearTimeout(first); clearInterval(id); };
  }, [connected, online]);

  // 연결이 끊긴 동안 바꾼 설정은 보드와 다시 연결되면 보낸다 (ADR-0008)
  // 다시 연결되면 먼저 대기 중인 설정을 보내고, 보드의 값을 한 번에 받아 사본을 최신화한다 (ADR-0009)
  useEffect(() => {
    if (connected && online) flushPending().then(() => syncAll());
  }, [connected, online]);
  // 켜 둔 동안 5분마다, 앱으로 돌아올 때마다 최신화한다
  useEffect(() => {
    if (!connected) return;
    const run = () => { if (!document.hidden) syncAll(); };
    const id = setInterval(run, SYNC_INTERVAL_MS);
    document.addEventListener('visibilitychange', run);
    return () => { clearInterval(id); document.removeEventListener('visibilitychange', run); };
  }, [connected]);
  useEffect(() => onPendingResult((r) => setToast(r.kind === 'synced'
    ? '연결이 끊긴 동안 바꾼 설정을 보드에 반영했어요'
    : `보드가 설정 변경을 받지 않았어요: ${r.message}`)), []);

  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => setToast(null), 3500);
    return () => clearTimeout(id);
  }, [toast]);

  return (
    <div className="phone">
      <Routes>
        <Route path="/setup" element={<Setup />} />
        <Route path="/search" element={<DeviceSearch />} />
        <Route path="/wifi-setup" element={<WifiSetup />} />
        <Route path="/pair" element={<Pairing />} />
        <Route path="/home" element={<Guard><Home /></Guard>} />
        <Route path="/settings" element={<Guard><SleepSettings /></Guard>} />
        <Route path="/settings/:id" element={<Guard><ScheduleEdit /></Guard>} />
        <Route path="/history" element={<Guard><History /></Guard>} />
        <Route path="/session/:id" element={<Guard><SessionDetail /></Guard>} />
        <Route path="/coaching" element={<Guard><Coaching /></Guard>} />
        <Route path="/calibration" element={<Guard><Calibration /></Guard>} />
        <Route path="/device" element={<Guard><DeviceInfo /></Guard>} />
        <Route path="*" element={<Navigate to="/home" replace />} />
      </Routes>

      {toast && <div className="toast" role="status">{toast}</div>}

      {alarm && (
        <div className="alarm" role="alertdialog" aria-label="알람">
          <span className="num">{hm(alarm.at)}</span>
          <div className="t">일어날 시간이에요</div>
          <p className="r">
            {alarm.payload.reason === 'goal_met' ? '목표 수면시간을 채웠어요' : '최종 기상 시각이 됐어요'}
            {typeof alarm.payload.accumulated_sleep_minutes === 'number' && (
              <><br />누적 수면 <b className="num">{fmtMin(alarm.payload.accumulated_sleep_minutes)}</b></>
            )}
          </p>
          <button className="btn" onClick={() => setAlarm(null)}>알람 끄기</button>
          <p className="alarm-note">
            프로토타입: 울림 화면만 구현했어요. 백그라운드 실행과 소리는 네이티브 기능으로 붙여요.
          </p>
        </div>
      )}

      {upgrade && (
        <div className="alarm" role="alertdialog" aria-label="업데이트 안내">
          <div className="t">앱 업데이트가 필요해요</div>
          <p className="r">보드와 앱의 버전이 맞지 않아요 (426).</p>
          <button className="btn" onClick={() => setUpgrade(false)}>닫기</button>
        </div>
      )}
    </div>
  );
}
