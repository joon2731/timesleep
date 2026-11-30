import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { board, store } from '../api';
import { remember } from '../discovery';
import type { BoardInfo } from '../types';
import { Card, Row, Screen } from '../ui';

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
      <p className="lead">이 보드와 연결할까요?</p>
      <Card label="연결할 보드">
        {info ? (
          <>
            <Row k="기기 ID" v={info.device_id} />
            <Row k="이름" v={info.name} />
            <Row k="주소" v={store.addr?.replace(/^https?:\/\//, '')} />
            <Row k="API 버전" v={info.api_version} />
          </>
        ) : (
          <p className="muted">{error ?? '보드 정보를 불러오는 중…'}</p>
        )}
      </Card>
      <Card tone="tint" label="테스트 안내">
        프로토타입에서는 페어링 코드 입력을 생략하고 바로 연결해요.
        실제 앱에서는 보드 라벨의 코드를 넣어야 토큰을 받아요.
      </Card>
      {info && error && <p className="error">{error}</p>}
      <button className="btn primary big" disabled={!info || busy} onClick={pair}>
        {busy ? '연결 중…' : '연결하기'}
      </button>
    </Screen>
  );
}
