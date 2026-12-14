import { useEffect, useRef, type ReactNode } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { useConn } from './api';
import { hm } from './format';
import { Icon, type IconName } from './icons';

export function Screen(props: {
  title?: string;
  back?: boolean | string;
  tabs?: boolean;
  /** 제목 자리에 제목 대신 넣을 내용 (홈의 연결 상태 등) */
  head?: ReactNode;
  children: ReactNode;
}) {
  const nav = useNavigate();
  const showTop = props.title || props.back || props.head;
  return (
    // 탭 화면은 한 화면 높이에 맞춰 페이지가 스크롤되지 않게 한다 (스크롤이 필요한 부분만 .scrollarea로 따로 둔다)
    <div className={props.tabs ? 'screen fit' : 'screen'}>
      {showTop && (
        <header className="top">
          {props.back && (
            <button
              className="back"
              aria-label="뒤로"
              onClick={() => (typeof props.back === 'string' ? nav(props.back) : nav(-1))}
            >
              <Icon name="back" />
            </button>
          )}
          {props.head ?? <h1>{props.title}</h1>}
        </header>
      )}
      <main className={props.tabs ? 'body with-tabs' : 'body'}>{props.children}</main>
      {props.tabs && <TabBar />}
    </div>
  );
}

const TABS: { to: string; label: string; icon: IconName }[] = [
  { to: '/home', label: '홈', icon: 'moon' },
  { to: '/history', label: '기록', icon: 'bars' },
  { to: '/coaching', label: '코칭', icon: 'sun' },
  { to: '/device', label: '기기', icon: 'device' },
];

function TabBar() {
  return (
    <nav className="tabbar glass" aria-label="탭">
      {TABS.map((t) => (
        <NavLink key={t.to} to={t.to} className={({ isActive }) => (isActive ? 'tab on' : 'tab')}>
          <Icon name={t.icon} />
          {t.label}
        </NavLink>
      ))}
    </nav>
  );
}

/** 아래에서 올라오는 글래스 시트. 바깥을 누르거나 Esc로 닫는다 */
export function Sheet(props: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const { onClose } = props;
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.querySelector<HTMLElement>('button')?.focus();
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('keydown', key); prev?.focus?.(); };
  }, [onClose]);
  return (
    <>
      <button className="scrim" aria-label="닫기" tabIndex={-1} onClick={onClose} />
      <div ref={ref} className="sheet glass" role="dialog" aria-modal="true" aria-label={props.title}>
        <div className="grab" aria-hidden />
        <h2>{props.title}</h2>
        {props.children}
      </div>
    </>
  );
}

/** 묶음 목록의 한 줄: 왼쪽 이름, 오른쪽 값 */
export function Row(props: { k: ReactNode; v: ReactNode }) {
  return (
    <div className="li">
      <span className="k">{props.k}</span>
      <span className="v">{props.v}</span>
    </div>
  );
}

/** 오늘이면 시각만, 아니면 날짜와 시각 */
function whenLabel(ts: number): string {
  const d = new Date(ts);
  return d.toDateString() === new Date().toDateString() ? hm(ts) : `${d.getMonth() + 1}/${d.getDate()} ${hm(ts)}`;
}

/** 연결이 끊기면 마지막 값임을 알린다 (설계서 3장) */
export function OfflineNote() {
  const conn = useConn();
  if (conn.online) return null;
  return (
    <div className="callout" role="status">
      <Icon name="cloudoff" />
      <span>
        보드와 연결이 끊겼어요.{' '}
        {conn.lastOkAt
          ? <><span className="num">{whenLabel(conn.lastOkAt)}</span>에 받은 값을 보여주고 있어요.</>
          : '저장된 값이 없어요.'}
      </span>
    </div>
  );
}

export function NonMedical() {
  return <p className="foot">수면 기록은 비의료 참고 정보이며 진단이 아니에요.</p>;
}

export function Loading(props: { error?: string | null }) {
  return <p className="muted center">{props.error ?? '불러오는 중…'}</p>;
}
