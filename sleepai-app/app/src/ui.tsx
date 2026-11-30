import type { ReactNode } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { useConn } from './api';
import { hm } from './format';

export function Screen(props: {
  title: string;
  back?: boolean | string;
  tabs?: boolean;
  children: ReactNode;
}) {
  const nav = useNavigate();
  return (
    <div className="screen">
      <header className="topbar">
        {props.back && (
          <button
            className="back"
            aria-label="뒤로"
            onClick={() => (typeof props.back === 'string' ? nav(props.back) : nav(-1))}
          >
            ←
          </button>
        )}
        <h1>{props.title}</h1>
      </header>
      <main className={props.tabs ? 'content with-tabs' : 'content'}>{props.children}</main>
      {props.tabs && <TabBar />}
    </div>
  );
}

function TabBar() {
  const tabs = [
    { to: '/home', label: '홈' },
    { to: '/history', label: '기록' },
    { to: '/coaching', label: '코칭' },
    { to: '/device', label: '기기' },
  ];
  return (
    <nav className="tabbar">
      {tabs.map((t) => (
        <NavLink key={t.to} to={t.to} className={({ isActive }) => (isActive ? 'tab on' : 'tab')}>
          {t.label}
        </NavLink>
      ))}
    </nav>
  );
}

export function Card(props: { label?: string; tone?: 'plain' | 'tint' | 'warn'; children: ReactNode }) {
  return (
    <section className={`card ${props.tone ?? 'plain'}`}>
      {props.label && <div className="card-label">{props.label}</div>}
      {props.children}
    </section>
  );
}

export function Row(props: { k: string; v: ReactNode }) {
  return (
    <div className="row">
      <span className="k">{props.k}</span>
      <span className="v">{props.v}</span>
    </div>
  );
}

/** 연결이 끊기면 마지막 값임을 알린다 (설계서 3장) */
/** 오늘이면 시각만, 아니면 날짜와 시각 */
function whenLabel(ts: number): string {
  const d = new Date(ts);
  return d.toDateString() === new Date().toDateString() ? hm(ts) : `${d.getMonth() + 1}/${d.getDate()} ${hm(ts)}`;
}

export function OfflineNote() {
  const conn = useConn();
  if (conn.online) return null;
  return (
    <div className="offline" role="status">
      보드와 연결이 끊겼어요.{' '}
      {conn.lastOkAt ? `${whenLabel(conn.lastOkAt)}에 받은 값을 보여주고 있어요.` : '저장된 값이 없어요.'}
    </div>
  );
}

export function NonMedical() {
  return <p className="nonmedical">수면 기록은 비의료 참고 정보이며 진단이 아니에요.</p>;
}

export function Loading(props: { error?: string | null }) {
  return <p className="muted center">{props.error ?? '불러오는 중…'}</p>;
}
