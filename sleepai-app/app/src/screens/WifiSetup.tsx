// 새 보드 설치: 블루투스로 보드에 집 Wi-Fi를 알려 준다 (ADR-0006, 연결 계획 6단계).
// 보드 찾기 → 페어링 코드 → Wi-Fi 고르기 → 비밀번호 → 접속 확인 → Pairing
import { useEffect, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { probe, remember } from '../discovery';
import { connectErrorText, SetupError, SetupLink, type Hello, type Network } from '../wifiSetup';
import { bleAvailable, bleErrorText, fakeTransport, openBle, pickBoard } from '../wifiSetupBle';
import { Card, Row, Screen } from '../ui';

type Step = 'start' | 'already' | 'code' | 'networks' | 'password' | 'joining' | 'verify';
type Target = { ssid: string; secure: boolean; hidden?: boolean };

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

function bars(signal: number) {
  return signal >= 70 ? '▂▄▆█' : signal >= 50 ? '▂▄▆' : signal >= 30 ? '▂▄' : '▂';
}

export default function WifiSetup() {
  const nav = useNavigate();
  const [params] = useSearchParams();
  const fake = import.meta.env.DEV && params.has('fake');
  const linkRef = useRef<SetupLink | null>(null);

  const [step, setStep] = useState<Step>('start');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [hello, setHello] = useState<Hello | null>(null);
  const [code, setCode] = useState('');
  const [networks, setNetworks] = useState<Network[] | null>(null);
  const [target, setTarget] = useState<Target | null>(null);
  const [password, setPassword] = useState('');
  const [showPw, setShowPw] = useState(false);
  const [joined, setJoined] = useState<{ ssid: string; addr: string } | null>(null);

  useEffect(() => () => { linkRef.current?.close(); }, []);

  const fail = (e: unknown) => {
    if (e instanceof SetupError) {
      setError(connectErrorText(e.code));
      if (e.code === 'disconnected' || e.code === 'auth_required') {
        linkRef.current = null;
        setStep('start');
      }
    } else {
      setError(bleErrorText(e) || null);
    }
  };

  const run = async (f: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try { await f(); } catch (e) { fail(e); } finally { setBusy(false); }
  };

  // 1. 보드 찾기
  const find = () => run(async () => {
    await linkRef.current?.close();
    const t = fake ? fakeTransport() : await openBle((await pickBoard()).deviceId);
    const link = new SetupLink(t);
    linkRef.current = link;
    const h = await link.hello();
    setHello(h);
    setCode('');
    setStep(h.wifi.connected ? 'already' : 'code');
  });

  // 이미 Wi-Fi에 있는 보드는 그 주소로 바로 연결한다
  const useCurrent = () => run(async () => {
    if (!hello?.wifi.ip) throw new SetupError('not_found');
    await verify(hello.wifi.ssid ?? '', `http://${hello.wifi.ip}:${hello.port}`);
  });

  // 2. 페어링 코드
  const sendCode = () => run(async () => {
    const r = await linkRef.current!.auth(code.trim());
    if (r.ok) { setStep('networks'); await rescan(); return; }
    setCode('');
    setError(r.error === 'locked'
      ? `코드를 여러 번 틀렸어요. ${r.retry_after}초 뒤에 다시 시도해 주세요.`
      : `코드가 맞지 않아요. ${r.remaining}번 더 시도할 수 있어요.`);
  });

  // 3. Wi-Fi 목록 (보드가 검색한다. 아이폰 앱은 지금 Wi-Fi 이름을 읽을 수 없다)
  const rescan = async () => {
    setNetworks(null);
    setNetworks(await linkRef.current!.scan());
  };

  const choose = (t: Target) => {
    setTarget(t);
    setPassword('');
    setShowPw(false);
    setError(null);
    setStep('password');
  };

  // 4. 접속
  const join = () => run(async () => {
    if (!target) return;
    const link = linkRef.current!;
    setStep('joining');
    const pw = target.secure || password ? password : null;
    const r = await link.connect(target.ssid, pw).catch((e) => { setStep('password'); throw e; });
    if (r.status === 'failed') {
      setStep(r.error === 'auth_failed' || r.error === 'bad_password' ? 'password' : 'networks');
      // 이유를 모를 때는 보드가 보낸 nmcli 원문을 함께 보여 준다
      setError(connectErrorText(r.error) + (r.error === 'unknown' && r.detail ? ` ${r.detail}` : ''));
      return;
    }
    if (!r.ip) { setStep('networks'); setError(connectErrorText('unknown')); return; }
    await verify(target.ssid, `http://${r.ip}:${r.port}`);
  });

  // 5. 폰에서 보드 주소로 /info가 되는지 확인. 보드가 주소를 받는 데 몇 초 걸릴 수 있다
  const verify = async (ssid: string, addr: string) => {
    setJoined({ ssid, addr });
    setStep('verify');
    for (let i = 0; i < 4; i++) {
      const info = await probe(addr, undefined, 2500);
      if (info) {
        remember(addr, info);
        await linkRef.current?.close();
        linkRef.current = null;
        nav('/pair', { replace: true });
        return;
      }
      await sleep(2000);
    }
    setError(`보드는 ${ssid || 'Wi-Fi'}에 연결됐지만 폰에서 ${addr.replace(/^https?:\/\//, '')}에 닿지 않아요. `
      + '폰이 같은 Wi-Fi에 있는지, 보드 서버가 켜져 있는지 확인해 주세요.');
  };
  const retryVerify = () => joined && run(() => verify(joined.ssid, joined.addr));

  if (!bleAvailable() && !fake) {
    return (
      <Screen title="새 보드 설치" back="/search">
        <Card tone="warn">
          이 브라우저에서는 블루투스를 쓸 수 없어요. 아이폰은 sleep ai 앱에서 설치해 주세요.
          이미 Wi-Fi에 연결된 보드는 기기 찾기에서 고르면 돼요.
        </Card>
      </Screen>
    );
  }

  return (
    <Screen title="새 보드 설치" back="/search">
      {fake && <Card tone="tint" label="개발용">가짜 보드예요. 코드 123456, 비밀번호 sleepai123</Card>}

      {step === 'start' && (
        <>
          <p className="lead">블루투스로 보드에 집 Wi-Fi를 알려 줄게요.</p>
          <Card label="준비">
            <p>1. 보드 전원을 켜고 폰을 보드 가까이 두세요.</p>
            <p>2. 폰의 블루투스를 켜 주세요.</p>
            <p>3. 폰은 보드를 연결할 Wi-Fi(2.4GHz)에 붙어 있어야 해요.</p>
          </Card>
          <button className="btn primary big" disabled={busy} onClick={find}>
            {busy ? '보드 찾는 중…' : '보드 찾기'}
          </button>
        </>
      )}

      {step === 'already' && hello && (
        <>
          <p className="lead">이 보드는 이미 Wi-Fi에 연결돼 있어요.</p>
          <Card label={hello.name}>
            <Row k="기기 ID" v={hello.device_id} />
            <Row k="Wi-Fi" v={hello.wifi.ssid ?? '—'} />
            <Row k="주소" v={hello.wifi.ip ?? '—'} />
          </Card>
          <div className="btn-row">
            <button className="btn primary" disabled={busy || !hello.wifi.ip} onClick={useCurrent}>이대로 연결</button>
            <button className="btn" disabled={busy} onClick={() => { setError(null); setStep('code'); }}>
              다른 Wi-Fi로 바꾸기
            </button>
          </div>
        </>
      )}

      {step === 'code' && (
        <>
          <p className="lead">보드 라벨의 페어링 코드 6자리를 넣어 주세요.</p>
          {hello && <p className="muted small">{hello.name} · {hello.device_id}</p>}
          <div className="field-row">
            <input
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              placeholder="000000"
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
              aria-label="페어링 코드"
            />
            <button className="btn primary" disabled={busy || code.length !== 6} onClick={sendCode}>
              {busy ? '확인 중' : '확인'}
            </button>
          </div>
        </>
      )}

      {step === 'networks' && (
        <>
          <p className="lead">보드를 연결할 Wi-Fi를 골라 주세요.</p>
          <Card label="보드 근처의 Wi-Fi">
            {networks === null && <p className="muted">보드가 Wi-Fi를 찾는 중…</p>}
            {networks?.length === 0 && <p className="muted">찾은 Wi-Fi가 없어요.</p>}
            {networks?.map((n) => (
              <button
                key={n.ssid}
                className="list-item"
                disabled={busy || n.enterprise}
                onClick={() => choose({ ssid: n.ssid, secure: n.secure })}
              >
                <span>
                  <strong>{n.ssid}</strong>
                  <small>
                    {bars(n.signal)} {n.secure ? '🔒 비밀번호' : '열린 망'}
                    {n.enterprise && ' · 회사용 인증은 지원 안 해요'}
                  </small>
                </span>
                <span aria-hidden>›</span>
              </button>
            ))}
            <button className="link" disabled={busy || networks === null} onClick={() => run(rescan)}>다시 찾기</button>
            <button className="link" disabled={busy} onClick={() => choose({ ssid: '', secure: true, hidden: true })}>
              목록에 없는 Wi-Fi 직접 입력
            </button>
          </Card>
          <p className="muted small">보드는 2.4GHz Wi-Fi만 쓸 수 있어요. 5GHz 전용 망은 목록에 보이지 않아요.</p>
        </>
      )}

      {step === 'password' && target && (
        <>
          <p className="lead">{target.hidden ? 'Wi-Fi 이름과 비밀번호를 넣어 주세요.' : `${target.ssid}`}</p>
          <Card>
            {target.hidden && (
              <div className="field-row">
                <input
                  placeholder="Wi-Fi 이름"
                  value={target.ssid}
                  onChange={(e) => setTarget({ ...target, ssid: e.target.value })}
                  aria-label="Wi-Fi 이름"
                />
              </div>
            )}
            {(target.secure || target.hidden) && (
              <div className="field-row">
                <input
                  type={showPw ? 'text' : 'password'}
                  autoComplete="off"
                  placeholder={target.hidden ? '비밀번호 (열린 망이면 비워 두세요)' : 'Wi-Fi 비밀번호'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  aria-label="Wi-Fi 비밀번호"
                />
                <button className="btn" onClick={() => setShowPw(!showPw)}>{showPw ? '숨기기' : '보기'}</button>
              </div>
            )}
            {!target.secure && !target.hidden && <p className="muted">비밀번호가 없는 망이에요.</p>}
          </Card>
          <div className="btn-row">
            <button className="btn" disabled={busy} onClick={() => { setError(null); setStep('networks'); }}>목록으로</button>
            <button
              className="btn primary"
              disabled={busy || !target.ssid || (target.secure && !target.hidden && password.length < 8)}
              onClick={join}
            >
              연결
            </button>
          </div>
        </>
      )}

      {step === 'joining' && target && (
        <Card>
          <p className="strong">보드가 {target.ssid}에 접속하는 중…</p>
          <p className="muted small">최대 40초 걸릴 수 있어요. 보드 가까이에 있어 주세요.</p>
        </Card>
      )}

      {step === 'verify' && joined && (
        <Card>
          <p className="strong">보드가 {joined.ssid || 'Wi-Fi'}에 연결됐어요.</p>
          <Row k="주소" v={joined.addr.replace(/^https?:\/\//, '')} />
          {busy
            ? <p className="muted small">폰에서 보드에 닿는지 확인하는 중…</p>
            : (
              <div className="btn-row">
                <button className="btn primary" onClick={retryVerify}>다시 확인</button>
                <button className="btn" onClick={() => nav('/search')}>기기 찾기로</button>
              </div>
            )}
        </Card>
      )}

      {error && <p className="error">{error}</p>}
    </Screen>
  );
}
