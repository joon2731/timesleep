import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { board, store } from '../api';
import { remember } from '../discovery';
import { withJosa } from '../format';
import { Icon } from '../icons';
import type { BoardInfo } from '../types';
import { Row, Screen } from '../ui';

export default function Pairing() {
  const nav = useNavigate();
  const [info, setInfo] = useState<BoardInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!store.addr) { nav('/search', { replace: true }); return; }
    const addr = store.addr;
    board.info(addr)
      .then((i) => { remember(addr, i); setInfo(i); })
      .catch(() => setError('보드가 응답하지 않아요.'));
  }, [nav]);

  const pair = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await board.pair();
      store.token = r.token;
      nav('/home', { replace: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : '연결하지 못했어요');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen title="페어링" back="/search">
      <section className="board-card">
        <span className="devicon"><Icon name="device" /></span>
        {info ? (
          <>
            <p className="name">{withJosa(info.name, '와', '과')} 연결할까요?</p>
            <p className="id">{info.device_id}</p>
            <Row k="주소" v={store.addr?.replace(/^https?:\/\//, '')} />
            <Row k="API 버전" v={info.api_version} />
          </>
        ) : (
          <p className="name muted" style={{ paddingBottom: 14 }}>{error ?? '보드 정보를 불러오는 중…'}</p>
        )}
      </section>
      <div className="dock">
        <button className="btn primary" disabled={!info || busy} onClick={pair}>
          {busy ? '연결하는 중…' : '연결하기'}
        </button>
        {info && error && <p className="hint error">{error}</p>}
      </div>
    </Screen>
  );
}
