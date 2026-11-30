import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { normalizeAddr } from '../api';
import { discover, probe, remember, type Found, type Progress, type Via } from '../discovery';
import { Card, Screen } from '../ui';

const VIA_LABEL: Record<Via, string> = {
  last: '마지막 연결',
  default: '기본 주소',
  name: '이름',
  scan: '같은 대역',
};

function progressText(p: Progress | null): string {
  if (!p || p.phase === 'quick') return '찾는 중…';
  if (p.phase === 'scan') {
    return `${p.subnets.map((s) => `${s}.x`).join(', ')} 확인 중 (${p.done}/${p.total})`;
  }
  return '';
}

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
      <p className="lead">같은 Wi-Fi에 있는 보드를 골라 주세요.</p>
      <Card label="찾은 보드">
        {found.map((f) => (
          <button key={f.info.device_id} className="list-item" onClick={() => choose(f)}>
            <span>
              <strong>{f.info.name}</strong>
              <small>
                {f.info.device_id} · {f.addr.replace(/^https?:\/\//, '')} · {VIA_LABEL[f.via]}
              </small>
            </span>
            <span aria-hidden>›</span>
          </button>
        ))}
        {searching && <p className="muted small">{progressText(progress)}</p>}
        {!searching && found.length === 0 && (
          <p className="muted">찾은 보드가 없어요. 아래에 주소를 직접 넣어 주세요.</p>
        )}
        {scannedNothing && (
          <p className="muted small">앱 주소로 Wi-Fi 대역을 알 수 없어 주변 주소는 확인하지 않았어요.</p>
        )}
        {searching
          ? <button className="link" onClick={stop}>그만 찾기</button>
          : <button className="link" onClick={search}>다시 찾기</button>}
      </Card>
      <Card label="주소로 연결">
        <div className="field-row">
          <input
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
        {error && <p className="error">{error}</p>}
        <p className="muted small">포트를 생략하면 8000번으로 연결해요.</p>
      </Card>
      <Card label="새 보드 설치">
        <p className="muted small">아직 Wi-Fi에 연결하지 않은 보드는 블루투스로 Wi-Fi를 알려 줘요.</p>
        <button className="btn" onClick={() => { ctrlRef.current?.abort(); nav('/wifi-setup'); }}>
          블루투스로 Wi-Fi 설정하기
        </button>
      </Card>
    </Screen>
  );
}
