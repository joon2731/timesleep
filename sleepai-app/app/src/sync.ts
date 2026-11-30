// 보드의 값을 한 번에 받아 폰의 사본을 최신화한다 (ADR-0009).
// 각 화면을 따로 열지 않아도, 앱을 켤 때·다시 연결될 때·앱으로 돌아올 때·켜 둔 동안 5분마다 돈다.
import { board, cached, cachedPaths, deleteCached, store } from './api';

export const SYNC_INTERVAL_MS = 5 * 60_000;
const DETAIL = /^\/sessions\/[^?/]+$/;
let running = false;

/** 성공하면 true. 중간에 연결이 끊기면 거기서 멈추고 다음에 다시 한다 */
export async function syncAll(): Promise<boolean> {
  if (running || !store.token) return false;
  running = true;
  try {
    await board.info();
    await board.status();
    await board.settings();
    await board.sleepDebt();
    await board.calibration();
    const r = await board.sessions(14);
    await board.sessions(7);

    // 세션 상세: 처음 보는 세션과 최근 이틀 세션만 다시 받는다(지난 세션은 바뀌지 않는다)
    const days = [...r.days].sort((a, b) => a.date.localeCompare(b.date));
    const recent = new Set(days.slice(-2).flatMap((d) => d.sessions.map((s) => s.id)));
    const ids = days.flatMap((d) => d.sessions.map((s) => s.id));
    for (const id of ids) {
      if (!cached(`/sessions/${id}`) || recent.has(id)) await board.session(id);
    }
    // 14일 목록에서 빠진 오래된 상세는 지워 저장 공간을 묶어 둔다
    const keep = new Set(ids.map((id) => `/sessions/${id}`));
    cachedPaths().filter((p) => DETAIL.test(p) && !keep.has(p)).forEach(deleteCached);
    return true;
  } catch {
    return false;
  } finally {
    running = false;
  }
}
