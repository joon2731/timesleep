import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { normalizeAddr } from '../api';
import { discover, probe, remember, type Found, type Progress, type Via } from '../discovery';
import { Icon } from '../icons';
import { Screen } from '../ui';

const VIA_LABEL: Record<Via, string> = {
  last: '마지막 연결',
  default: '기본 주소',
  name: '이름',
  scan: '같은 대역',
};

export default function DeviceSearch() {
  const nav = useNavigate();
  const [found, setFound] = useState<Found[]>([]);
  const [searching, setSearching] = useState(true);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [ip, setIp] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const ctrlRef = useRef<AbortController | null>(null);

  // 검색 로직은 discovery.ts에 있다. 네이티브 단계에서는 그 파일만 mDNS로 바꾼다.
  const search = async () => {
    ctrlRef.current?.abort();
    const ctrl = new AbortController();
    ctrlRef.current = ctrl;
    setFound([]);
    setProgress(null);
    setSearching(true);
    await discover({
      signal: ctrl.signal,
      onFound: (f) => { if (!ctrl.signal.aborted) setFound((prev) => [...prev, f]); },
      onProgress: (p) => { if (!ctrl.signal.aborted) setProgress(p); },
    });
    if (!ctrl.signal.aborted) setSearching(false);
  };
  const stop = () => { ctrlRef.current?.abort(); setSearching(false); };

  useEffect(() => {
    search();
    return () => ctrlRef.current?.abort();
  }, []);

  const choose = (f: Pick<Found, 'addr' | 'info'>) => {
    ctrlRef.current?.abort();
    remember(f.addr, f.info);
    nav('/pair');
  };

  const connectByIp = async () => {
    setError(null);
    setChecking(true);
    const addr = normalizeAddr(ip);
    const info = await probe(addr, undefined, 4000);
    setChecking(false);
    if (info) choose({ addr, info });
    else setError(`${addr} 에서 보드를 찾지 못했어요. 주소와 Wi-Fi를 확인해 주세요.`);
  };

  const scannedNothing = !searching && progress?.phase === 'done' && progress.subnets.length === 0;

  return (
    <Screen title="기기 찾기">
      {/* 찾는 중일 때만 파동이 움직인다. 앱 전체에서 유일한 자동 애니메이션 */}
      <div className={searching ? 'radar on' : 'radar'} aria-hidden>
        <i /><i /><i />
        <span className="core"><Icon name="device" /></span>
      </div>
      <p className="radar-text" role="status">
        {searching ? '같은 Wi-Fi에서 보드를 찾고 있어요' : found.length ? `보드 ${found.length}개를 찾았어요` : '찾은 보드가 없어요'}
        {searching && progress?.phase === 'scan' && (
          <>
            <br />
            <span className="small">
              <span className="num">{progress.subnets.map((s) => `${s}.x`).join(', ')}</span> 확인 중{' '}
              <span className="num">{progress.done} / {progress.total}</span>
            </span>
          </>
        )}
        {!searching && found.length === 0 && <><br /><span className="small">아래에 주소를 직접 넣어 주세요.</span></>}
      </p>

      {found.length > 0 && (
        <div className="list found">
          {found.map((f) => (
            <button key={f.info.device_id} className="li" onClick={() => choose(f)}>
              <span>
                <b>{f.info.name}</b>
                <small>{f.info.device_id}, {f.addr.replace(/^https?:\/\//, '')}, {VIA_LABEL[f.via]}</small>
              </span>
              <Icon name="chev" className="chev" />
            </button>
          ))}
        </div>
      )}
      {scannedNothing && (
        <p className="small muted">앱 주소로 Wi-Fi 대역을 알 수 없어 주변 주소는 확인하지 않았어요.</p>
      )}
      {searching
        ? <button className="link" style={{ alignSelf: 'center', marginTop: -10 }} onClick={stop}>그만 찾기</button>
        : <button className="link" style={{ alignSelf: 'center', marginTop: -10 }} onClick={search}>다시 찾기</button>}

      <section className="sec">
        <h3>목록에 없다면 주소로 연결</h3>
        <div className="field">
          <input
            className="input"
            inputMode="url"
            placeholder="예: 192.168.0.12"
            value={ip}
            onChange={(e) => setIp(e.target.value)}
            aria-label="보드 IP 주소"
          />
          <button className="btn" disabled={!ip.trim() || checking} onClick={connectByIp}>
            {checking ? '확인 중' : '연결'}
          </button>
        </div>
        {error && <p className="small error" style={{ marginTop: 8 }}>{error}</p>}
        <p className="small muted" style={{ marginTop: 8 }}>포트를 빼면 8000번으로 연결해요.</p>
      </section>

      <section className="sec">
        <h3>아직 Wi-Fi에 연결하지 않은 새 보드</h3>
        <button className="btn ghost" onClick={() => { ctrlRef.current?.abort(); nav('/wifi-setup'); }}>
          <Icon name="bt" />블루투스로 Wi-Fi 설정하기
        </button>
      </section>
    </Screen>
  );
}
