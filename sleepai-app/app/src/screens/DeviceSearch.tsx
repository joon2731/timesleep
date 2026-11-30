import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { board, defaultAddr, normalizeAddr, store } from '../api';
import type { BoardInfo } from '../types';
import { Card, Screen } from '../ui';

type Found = { addr: string; info: BoardInfo };

export default function DeviceSearch() {
  const nav = useNavigate();
  const [found, setFound] = useState<Found[]>([]);
  const [searching, setSearching] = useState(true);
  const [ip, setIp] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  // 웹에서는 mDNS 검색을 할 수 없어 기본 주소만 확인한다.
  // 앱으로 감쌀 때 이 자리에 네이티브 mDNS 검색을 붙인다.
  const search = async () => {
    setSearching(true);
    const candidates = Array.from(new Set([store.addr ?? defaultAddr(), defaultAddr()]));
    const results: Found[] = [];
    for (const addr of candidates) {
      try { results.push({ addr, info: await board.info(addr) }); } catch { /* 응답 없음 */ }
    }
    setFound(results);
    setSearching(false);
  };
  useEffect(() => { search(); }, []);

  const choose = (addr: string) => { store.addr = addr; nav('/pair'); };

  const connectByIp = async () => {
    setError(null);
    setChecking(true);
    const addr = normalizeAddr(ip);
    try {
      await board.info(addr);
      choose(addr);
    } catch {
      setError(`${addr} 에서 보드를 찾지 못했어요. 주소와 Wi-Fi를 확인해 주세요.`);
    } finally {
      setChecking(false);
    }
  };

  return (
    <Screen title="기기 찾기">
      <p className="lead">같은 Wi-Fi에 있는 보드를 골라 주세요.</p>
      <Card label="찾은 보드">
        {searching && <p className="muted">찾는 중…</p>}
        {!searching && found.length === 0 && (
          <p className="muted">찾은 보드가 없어요. 아래에 주소를 직접 넣어 주세요.</p>
        )}
        {found.map((f) => (
          <button key={f.addr} className="list-item" onClick={() => choose(f.addr)}>
            <span>
              <strong>{f.info.device_id}</strong>
              <small>{f.info.name} · {f.addr.replace(/^https?:\/\//, '')}</small>
            </span>
            <span aria-hidden>›</span>
          </button>
        ))}
        <button className="link" onClick={search} disabled={searching}>다시 찾기</button>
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
    </Screen>
  );
}
