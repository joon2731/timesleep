// 새 보드 설치: 블루투스로 보드에 집 Wi-Fi를 알려 준다 (ADR-0006, 연결 계획 6단계).
// 보드 찾기 → 페어링 코드 → Wi-Fi 고르기 → 비밀번호 → 접속 확인 → Pairing
import { useEffect, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { probe, remember } from '../discovery';
import { connectErrorText, SetupError, SetupLink, type Hello, type Network } from '../wifiSetup';
import { bleAvailable, bleErrorText, fakeTransport, openBle, pickBoard } from '../wifiSetupBle';
import { Icon, Signal } from '../icons';
import { Row, Screen } from '../ui';

type Step = 'start' | 'already' | 'code' | 'networks' | 'password' | 'joining' | 'verify';
type Target = { ssid: string; secure: boolean; hidden?: boolean };

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

const STEPS = ['보드 찾기', '페어링 코드', 'Wi-Fi', '연결 확인'];
const STEP_AT: Record<Step, number> = { start: 0, already: 0, code: 1, networks: 2, password: 2, joining: 2, verify: 3 };

/** 위의 4단계 표시 */
function Steps({ at }: { at: number }) {
  return (
    <div className="steps" aria-label={`${STEPS.length}단계 중 ${at + 1}단계, ${STEPS[at]}`}>
      {STEPS.map((t, i) => (
        <span key={t} className={i < at ? 'done' : i === at ? 'cur' : undefined} aria-hidden>{t}</span>
      ))}
    </div>
  );
}

/** 페어링 코드 6칸. 실제 입력은 칸 위에 투명하게 겹친 input 하나가 받는다 (숫자 키패드) */
function CodeInput(props: { value: string; onChange: (v: string) => void; onDone: () => void; disabled: boolean }) {
  const cells = Array.from({ length: 6 }, (_, i) => props.value[i] ?? '');
  const cur = Math.min(props.value.length, 5);
  return (
    <div className="code">
      {cells.map((c, i) => (
        <span key={i} className={i === cur && !props.disabled ? 'num cur' : 'num'} aria-hidden>{c}</span>
      ))}
      <input
        inputMode="numeric"
        autoComplete="one-time-code"
        autoFocus
        maxLength={6}
        value={props.value}
        disabled={props.disabled}
        onChange={(e) => props.onChange(e.target.value.replace(/\D/g, '').slice(0, 6))}
        onKeyDown={(e) => { if (e.key === 'Enter' && props.value.length === 6) props.onDone(); }}
        aria-label="페어링 코드 6자리"
      />
    </div>
  );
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
        <div className="callout warn">
          <Icon name="bt" />
          <span>
            이 브라우저에서는 블루투스를 쓸 수 없어요. 아이폰은 sleep ai 앱에서 설치해 주세요.
            이미 Wi-Fi에 연결된 보드는 기기 찾기에서 고르면 돼요.
          </span>
        </div>
      </Screen>
    );
  }

  const errorLine = error && <p className="small error" role="alert">{error}</p>;

  return (
    <Screen title="새 보드 설치" back="/search">
      <Steps at={STEP_AT[step]} />
      {fake && <p className="testnote">개발용 가짜 보드예요. 코드 123456, 비밀번호 sleepai123</p>}

      {step === 'start' && (
        <>
          <p className="lead2">블루투스로 보드에 집 Wi-Fi를 알려 줄게요.</p>
          <div className="list prep">
            <div className="li"><span className="num">1</span>보드 전원을 켜고 폰을 보드 가까이 두세요.</div>
            <div className="li"><span className="num">2</span>폰의 블루투스를 켜 주세요.</div>
            <div className="li"><span className="num">3</span>폰은 보드를 연결할 Wi-Fi(2.4GHz)에 붙어 있어야 해요.</div>
          </div>
          {errorLine}
          <div className="dock">
            <button className="btn primary" disabled={busy} onClick={find}>
              {busy ? '보드 찾는 중…' : '보드 찾기'}
            </button>
          </div>
        </>
      )}

      {step === 'already' && hello && (
        <>
          <section>
            <p className="lead2">이 보드는 이미 Wi-Fi에 연결돼 있어요.</p>
            <p className="small muted" style={{ marginTop: 4 }}>{hello.name}, {hello.device_id}</p>
          </section>
          <div className="list">
            <Row k="Wi-Fi" v={hello.wifi.ssid ?? '—'} />
            <Row k="주소" v={hello.wifi.ip ?? '—'} />
          </div>
          {errorLine}
          <div className="dock">
            <button className="btn primary" disabled={busy || !hello.wifi.ip} onClick={useCurrent}>이대로 연결</button>
            <button className="btn quiet" style={{ marginTop: 8 }} disabled={busy}
              onClick={() => { setError(null); setStep('code'); }}>
              다른 Wi-Fi로 바꾸기
            </button>
          </div>
        </>
      )}

      {step === 'code' && (
        <>
          <section>
            <p className="lead2">보드 라벨의 페어링 코드 6자리를 넣어 주세요.</p>
            {hello && <p className="small muted" style={{ marginTop: 4 }}>{hello.name}, {hello.device_id}</p>}
          </section>
          <CodeInput value={code} onChange={(v) => { setCode(v); setError(null); }} onDone={sendCode} disabled={busy} />
          {errorLine}
          <div className="dock">
            <button className="btn primary" disabled={busy || code.length !== 6} onClick={sendCode}>
              {busy ? '확인하는 중…' : '확인'}
            </button>
          </div>
        </>
      )}

      {step === 'networks' && (
        <>
          <p className="lead2">보드를 연결할 Wi-Fi를 골라 주세요.</p>
          {networks === null && <p className="muted" role="status">보드가 Wi-Fi를 찾는 중…</p>}
          {networks?.length === 0 && <p className="muted">찾은 Wi-Fi가 없어요. 다시 찾아 주세요.</p>}
          {!!networks?.length && (
            <div className="list wifi">
              {networks.map((n) => (
                <button
                  key={n.ssid}
                  className="li"
                  disabled={busy || n.enterprise}
                  onClick={() => choose({ ssid: n.ssid, secure: n.secure })}
                >
                  <Signal level={n.signal} />
                  <span>
                    <b>{n.ssid}</b>
                    <small>{n.enterprise ? '회사용 인증은 지원하지 않아요' : n.secure ? '비밀번호 필요' : '열린 망'}</small>
                  </span>
                  {n.secure && !n.enterprise && <Icon name="lock" className="lock" label="잠김" />}
                </button>
              ))}
            </div>
          )}
          <div className="links">
            <button className="link" disabled={busy} onClick={() => choose({ ssid: '', secure: true, hidden: true })}>
              목록에 없는 Wi-Fi 직접 입력
            </button>
            <button className="link" disabled={busy || networks === null} onClick={() => run(rescan)}>다시 찾기</button>
          </div>
          {errorLine}
          <p className="small muted">보드는 2.4GHz Wi-Fi만 쓸 수 있어요. 5GHz 전용 망은 목록에 보이지 않아요.</p>
        </>
      )}

      {step === 'password' && target && (
        <>
          <p className="lead2">
            {target.hidden ? 'Wi-Fi 이름과 비밀번호를 넣어 주세요.' : `${target.ssid} 비밀번호를 넣어 주세요.`}
          </p>
          {target.hidden && (
            <input
              className="input"
              placeholder="Wi-Fi 이름"
              value={target.ssid}
              onChange={(e) => setTarget({ ...target, ssid: e.target.value })}
              aria-label="Wi-Fi 이름"
            />
          )}
          {(target.secure || target.hidden) && (
            <div className="field">
              <input
                className="input"
                type={showPw ? 'text' : 'password'}
                autoComplete="off"
                autoFocus={!target.hidden}
                placeholder={target.hidden ? '비밀번호 (열린 망이면 비워 두세요)' : 'Wi-Fi 비밀번호'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                aria-label="Wi-Fi 비밀번호"
              />
              <button className="btn" onClick={() => setShowPw(!showPw)}>{showPw ? '숨기기' : '보기'}</button>
            </div>
          )}
          {!target.secure && !target.hidden && <p className="muted">비밀번호가 없는 망이에요.</p>}
          {errorLine}
          <div className="dock">
            <button
              className="btn primary"
              disabled={busy || !target.ssid || (target.secure && !target.hidden && password.length < 8)}
              onClick={join}
            >
              연결
            </button>
            <button className="btn quiet" style={{ marginTop: 8 }} disabled={busy}
              onClick={() => { setError(null); setStep('networks'); }}>
              목록으로
            </button>
          </div>
        </>
      )}

      {step === 'joining' && target && (
        <section role="status">
          <p className="lead2">보드가 {target.ssid}에 접속하는 중…</p>
          <p className="small muted" style={{ marginTop: 4 }}>최대 40초 걸릴 수 있어요. 보드 가까이에 있어 주세요.</p>
        </section>
      )}

      {step === 'verify' && joined && (
        <>
          <p className="lead2">보드가 {joined.ssid || 'Wi-Fi'}에 연결됐어요.</p>
          <div className="list"><Row k="주소" v={joined.addr.replace(/^https?:\/\//, '')} /></div>
          {busy && <p className="muted" role="status">폰에서 보드에 닿는지 확인하는 중…</p>}
          {errorLine}
          {!busy && (
            <div className="dock">
              <button className="btn primary" onClick={retryVerify}>다시 확인</button>
              <button className="btn quiet" style={{ marginTop: 8 }} onClick={() => nav('/search')}>기기 찾기로</button>
            </div>
          )}
        </>
      )}
    </Screen>
  );
}
