import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { board, cached, store, useConn } from '../api';
import { dateLabelFromIso, fmtMin, hm, STATE_TEXT } from '../format';
import { Icon } from '../icons';
import type { BoardInfo, DaySummary, SessionSummary, Settings, Status } from '../types';
import HomeRing from '../components/HomeRing';
import { usePending, withPending } from '../pendingSettings';
import { currentSettings } from '../schedules';
import { Loading, OfflineNote, Screen, Sheet } from '../ui';


export default function Home() {
  const conn = useConn();
  const [st, setSt] = useState<Status | null>(() => cached<Status>('/status'));
  const [msg, setMsg] = useState<string | null>(null);
  const [ending, setEnding] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [days, setDays] = useState<DaySummary[] | null>(() => cached<{ days: DaySummary[] }>('/sessions?days=7')?.days ?? null);
  const pending = usePending();
  // 지난밤 기상 구간을 그 요일 일정으로 칠하려고 설정도 받아 둔다
  const [sets, setSets] = useState<Settings | null>(currentSettings);

  // 지난밤 기록(링 바깥쪽과 목록)용. 기록 화면과 같은 응답이라 사본도 함께 쓴다
  useEffect(() => {
    board.sessions(7).then((r) => setDays(r.days)).catch(() => { /* 마지막 값 유지 */ });
    board.settings().then((x) => setSets(withPending(x))).catch(() => { /* 마지막 값 유지 */ });
  }, []);

  // 화면이 열려 있는 동안만 /status를 수 초마다 조회한다
  const load = async () => {
    try { setSt(await board.status()); } catch { /* 마지막 값을 유지한다 */ }
  };
  useEffect(() => {
    load();
    const id = setInterval(() => { if (!document.hidden) load(); }, 3000);
    return () => clearInterval(id);
  }, []);

  const endSession = async () => {
    setEnding(true);
    setMsg(null);
    try {
      const r = await board.endSession();
      setMsg(`수면을 끝냈어요. 이번 수면 ${fmtMin(r.sleep_minutes)}`);
      await load();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : '끝내지 못했어요');
    } finally {
      setEnding(false);
      setConfirm(false);
    }
  };

  const night = lastNight(days);
  const nightDiff = night ? night.sleep_minutes - night.goal_minutes : null;
  const name = cached<BoardInfo>('/info')?.name ?? store.addr?.replace(/^https?:\/\//, '') ?? '보드';
  const head = (
    <span className="conn">
      <i className={conn.online ? 'pip ok' : 'pip off'} />
      {name} {conn.online ? '연결됨' : '연결 끊김'}
    </span>
  );

  return (
    <Screen head={head} tabs>
      <OfflineNote />
      {pending && (
        <div className="callout">
          <Icon name="info" />
          <span>보드에 아직 반영되지 않은 설정 변경이 있어요. 연결되면 자동으로 반영돼요. 아래 알람은 보드의 현재 설정 기준이에요.</span>
        </div>
      )}
      {!st ? <Loading error={conn.online ? null : '보드에 연결할 수 없어요'} /> : (
        <>
          {!st.calibration.has_profile && (
            <Link to="/calibration" className="callout warn">
              <Icon name="info" />
              <span>아직 설치 보정을 하지 않았어요. 보정하면 수면 판정이 더 정확해져요.</span>
            </Link>
          )}
          {st.calibration.has_profile && st.calibration.needs_recalibration && (
            <Link to="/calibration" className="callout warn">
              <Icon name="info" />
              <span>하루 동안 침대가 비어 보인 적이 없어요. 센서 주변을 확인하고 다시 보정해 주세요.</span>
            </Link>
          )}
          <section>
            <h1 className={`now-state ${st.display_state ?? st.state}`}>{STATE_TEXT[st.display_state ?? st.state]}</h1>
            <div className="facts">
              <span>
                수면 확률{' '}
                <b className="num">{st.sleep_probability !== null && (st.display_state ?? st.state) !== 'AWAY' ? `${Math.round(st.sleep_probability * 100)}%` : '—'}</b>
              </span>
              <span>{st.sensor.ok ? '센서 정상' : '센서 이상'}</span>
              <span><b className="num">{hm(st.sensor.last_received_at)}</b> 수신</span>
            </div>
          </section>

          <HomeRing st={st} last={night} schedules={sets?.schedules ?? null} />

          {!st.time_synced && (
            <div className="callout warn">
              <Icon name="info" />
              <span>보드 시각을 맞추는 중이라 알람 판단을 기다리고 있어요.</span>
            </div>
          )}

          <div className="list">
            {night && (
              <Link to={`/session/${night.id}`} className="li">
                <span>지난밤</span>
                <span className="v">
                  <span className="num">{fmtMin(night.sleep_minutes)}</span>
                  {nightDiff !== null && (
                    <span className={nightDiff >= 0 ? 'diff over' : 'diff short'}>
                      {nightDiff >= 0 ? `+${fmtMin(nightDiff)}` : `−${fmtMin(-nightDiff)}`}
                    </span>
                  )}
                  <Icon name="chev" className="chev" />
                </span>
              </Link>
            )}
            <Link to="/settings" className="li">
              <span>다음 알람</span>
              <span className="v">
                {st.next_alarm
                  ? <span className="num">{dateLabelFromIso(st.next_alarm.latest)} {hm(st.next_alarm.earliest)}–{hm(st.next_alarm.latest)}</span>
                  : <span className="muted">없음</span>}
                <Icon name="chev" className="chev" />
              </span>
            </Link>
          </div>

          {st.session_active && (
            <button className="btn ghost" disabled={ending || !conn.online} onClick={() => setConfirm(true)}>
              지금 수면 끝내기
            </button>
          )}
          {msg && <p className="muted center" role="status">{msg}</p>}

          {confirm && (
            <Sheet title="지금 수면을 끝낼까요?" onClose={() => setConfirm(false)}>
              <p>여기까지를 이번 수면으로 기록해요. 끝낸 뒤에 다시 누우면 새 수면으로 세요.</p>
              <div className="sum">
                <span className="small muted">지금까지 잔 시간</span>
                <span className="num">{fmtMin(st.accumulated_sleep_minutes)}</span>
              </div>
              <button className="btn primary" disabled={ending || !conn.online} onClick={endSession}>
                {ending ? '끝내는 중…' : '수면 끝내기'}
              </button>
              <button className="btn quiet" onClick={() => setConfirm(false)}>계속 자기</button>
            </Sheet>
          )}
        </>
      )}
    </Screen>
  );
}

/** 오늘이나 어제 끝난 가장 최근 밤잠. 세션은 끝난 날짜에 묶인다 */
function lastNight(days: DaySummary[] | null): SessionSummary | null {
  if (!days) return null;
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const today = new Date();
  const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
  const recent = new Set([iso(today), iso(yesterday)]);
  const nights = days.flatMap((d) => d.sessions).filter((x) => !x.nap && recent.has(x.date));
  return nights.sort((a, b) => Date.parse(b.end_at) - Date.parse(a.end_at))[0] ?? null;
}
