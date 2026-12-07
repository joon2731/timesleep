// 24시간 취침·기상 다이얼 (APP_UI_REDESIGN_PLAN 4장, 시안 ui-draft-v1.html의 dialcard 스크립트 기준).
// 그라데이션 조각이 수백 개라 끄는 동안에는 React 상태를 거치지 않고 SVG를 직접 고친다.
// 끄는 상태(손잡이, 누적값, 확대 viewBox)는 ref에 두고, 화면은 requestAnimationFrame으로 한 프레임에 한 번만 그린다.
// 값은 손을 뗄 때와 키보드로 바꿀 때만 onChange로 알린다.
// 끝 손잡이 말고 호 가운데를 끌면 취침·기상·최종 기상이 함께 돈다(수면 시간과 기상 구간 길이는 그대로).
import { useEffect, useRef } from 'react';
import { Icon } from '../icons';
import {
  FULL_AT, FULL_VIEW, LATE_MAX, MIN_LEN, R, STEP,
  angleMin, arc, dur, mod, goalOf, gradPieces, hm, moveHandle, pt, targetView, valueOf, wrapDiff, zoomFor,
  type DialValue, type HandleKey, type Stop, type View,
} from '../dialMath';

type Props = { value: DialValue; onChange: (v: DialValue) => void };

// 시간 눈금은 바뀌지 않으므로 한 번만 만든다
const TICKS = Array.from({ length: 24 }, (_, h) => {
  const m = h * 60, major = h % 6 === 0;
  const [x1, y1] = pt(m, 106), [x2, y2] = pt(m, major ? 97 : 101);
  const label = h % 3 === 0 ? pt(m, 84) : null;
  return { h, major, x1, y1, x2, y2, label };
});

export default function SleepDial({ value, onChange }: Props) {
  const cardRef = useRef<HTMLElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const st = useRef<DialValue>(value);
  const api = useRef<{ sync: (v: DialValue) => void; zoomOut: () => void } | null>(null);
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  useEffect(() => {
    const card = cardRef.current!, svg = svgRef.current!;
    const q = <T extends Element>(sel: string) => card.querySelector(sel) as T;
    const out = (k: string) => q<HTMLElement | SVGTextElement>(`[data-out="${k}"]`);
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    let view: View = [...FULL_VIEW];
    let zoomed = false;
    // 'all': 호 가운데를 잡고 통째로 돌리는 중
    let drag: HandleKey | 'all' | null = null, moved = false;
    let base: DialValue = st.current, lastAngle = 0, turned = 0, tapWindow = false;
    let start: [number, number] = [0, 0], last: [number, number] = [0, 0], acc = 0;
    let frame = 0, anim = 0, fineKey = '';

    // 확대했을 때만 보이는 눈금: 호 바로 바깥에 5분·15분 눈금과 15분 시각.
    // 화면 픽셀 기준 크기를 확대 비율로 나눠 그린다
    const drawFine = (z: number) => {
      const v = st.current, from = v.wake - 90, to = v.wake + v.ext + 90;
      const key = `${z.toFixed(2)}|${from}|${to}`;
      if (key === fineKey) return;
      fineKey = key;
      const r0 = R + 19 / z;
      let h = '';
      for (let m = Math.ceil(from / STEP) * STEP; m <= to; m += STEP) {
        const quarter = m % 15 === 0;
        const len = (quarter ? 11 : 7) / z;
        const [x1, y1] = pt(m, r0), [x2, y2] = pt(m, r0 + len);
        h += `<line class="${quarter ? 'q' : 'f'}" x1="${x1.toFixed(2)}" y1="${y1.toFixed(2)}" x2="${x2.toFixed(2)}" y2="${y2.toFixed(2)}"/>`;
        if (quarter) {
          const [tx, ty] = pt(m, r0 + 32 / z);
          h += `<text x="${tx.toFixed(2)}" y="${ty.toFixed(2)}" font-size="${(11 / z).toFixed(2)}">${hm(m)}</text>`;
        }
      }
      q('[data-fine]').innerHTML = h;
    };

    const paint = (key: string, from: number, to: number, stops: Stop[]) => {
      q(`[data-grad="${key}"]`).innerHTML = gradPieces(from, to, stops)
        .map((p) => `<path vector-effect="non-scaling-stroke" stroke="${p.color}" d="${p.d}"/>`).join('');
    };

    const render = () => {
      const v = st.current, z = 300 / view[2], late = v.wake + v.ext;
      svg.setAttribute('viewBox', view.map((n) => n.toFixed(2)).join(' '));
      const cs = getComputedStyle(card), col = (n: string) => cs.getPropertyValue(n).trim();
      // 수면: 깊은 밤이 길게 이어지다 끝쪽에서 일출처럼 밝아진다
      paint('goal', v.bed, v.wake, [[0, col('--g-deep')], [0.62, col('--g-night')], [0.84, col('--g-violet')], [0.95, col('--g-rose')], [1, col('--g-peach')]]);
      // 기상 구간: 처음 10분(구간의 40%까지)만 복숭아빛에서 노랑으로 섞이고 나머지는 노랑
      const blend = v.ext ? Math.min(10, v.ext * 0.4) / v.ext : 0;
      paint('ext', v.wake, late, [[0, col('--g-peach')], [blend, col('--g-sun')], [1, col('--g-sun')]]);

      const hit = q<SVGPathElement>('[data-arc="hit"]');
      if (v.ext) hit.setAttribute('d', arc(v.wake, late)); else hit.removeAttribute('d');
      q<SVGPathElement>('[data-arc="body"]').setAttribute('d', arc(v.bed, late));
      // ‖ 표시: 기상 손잡이에 가리지 않는 노란 부분 가운데. 누르면 확대되는 구간일 때만
      const grip = q<SVGGElement>('[data-grip]');
      const showGrip = v.ext > 0 && v.ext < FULL_AT && !zoomed;
      grip.style.display = showGrip ? '' : 'none';
      if (showGrip) {
        const gm = v.wake + 23.3 + v.ext / 2;
        grip.querySelectorAll('line').forEach((ln, i) => {
          const m = gm + (i ? 3.6 : -3.6);
          const [x1, y1] = pt(m, R - 6), [x2, y2] = pt(m, R + 6);
          ln.setAttribute('x1', String(x1)); ln.setAttribute('y1', String(y1));
          ln.setAttribute('x2', String(x2)); ln.setAttribute('y2', String(y2));
        });
      }
      // 손잡이는 확대해도 거의 같은 크기로 보이게 역비율을 건다
      const k = (1 + (z - 1) * 0.12) / z;
      card.classList.toggle('turning', drag === 'all');
      for (const key of ['bed', 'wake', 'late'] as HandleKey[]) {
        const m = valueOf(v, key);
        const [x, y] = pt(m);
        const h = q<SVGGElement>(`[data-h="${key}"]`);
        h.setAttribute('transform', `translate(${x.toFixed(2)} ${y.toFixed(2)}) scale(${k.toFixed(4)})`);
        h.setAttribute('aria-valuenow', String(Math.round(m) % 1440));
        h.setAttribute('aria-valuetext', hm(m));
      }
      if (z > 1.05) drawFine(z);
      const lateH = q('[data-h="late"]');
      lateH.classList.toggle('show', v.ext >= FULL_AT || drag === 'late');
      lateH.setAttribute('tabindex', zoomed || v.ext >= FULL_AT ? '0' : '-1');
      out('bed').textContent = hm(v.bed);
      out('wake').textContent = hm(v.wake);
      out('late').textContent = hm(late);
      out('dur').textContent = dur(goalOf(v));
      out('durnote').textContent = `기상 구간 ${dur(v.ext)}`;
    };
    const schedule = () => { if (!frame) frame = requestAnimationFrame(() => { frame = 0; render(); }); };

    const animateTo = (to: View) => {
      const id = ++anim, from = view.slice() as View, t0 = performance.now(), D = reduce ? 0 : 380;
      const ease = (t: number) => 1 - Math.pow(1 - t, 3);
      const step = (now: number) => {
        if (id !== anim) return;  // 새로 끌기 시작하면 멈춘다
        const t = D ? Math.min(1, (now - t0) / D) : 1;
        view = from.map((n, i) => n + (to[i] - n) * ease(t)) as View;
        render();
        if (t < 1) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    };
    const zoomIn = () => { if (zoomed) return; zoomed = true; card.classList.add('zoomed'); animateTo(targetView(st.current)); };
    const zoomOut = () => { zoomed = false; card.classList.remove('zoomed'); animateTo([...FULL_VIEW]); };
    const commit = () => onChangeRef.current({ ...st.current });

    const toSvg = (e: PointerEvent) => new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM()!.inverse());
    const pxPerUnit = () => svg.getBoundingClientRect().width / 300;

    const down = (e: PointerEvent) => {
      const target = e.target as Element;
      const h = target.closest<SVGGElement>('.handle');
      const onArc = target.matches('[data-arc]');
      if (!h && (!onArc || zoomed)) return;
      anim++;  // 돌아가는 중이던 확대 애니메이션은 멈춘다
      if (!h) {
        // 호 가운데: 통째로 돌린다. 톡 누르기만 하면 노란 구간은 전처럼 확대
        const p = toSvg(e);
        drag = 'all';
        moved = false;
        base = { ...st.current };
        lastAngle = angleMin(p.x, p.y);
        turned = 0;
        tapWindow = target.matches('[data-arc="hit"]');
        start = [e.clientX, e.clientY];
        try { svg.setPointerCapture(e.pointerId); } catch { /* 지원 안 하는 브라우저 */ }
        e.preventDefault();
        return;
      }
      drag = h.dataset.h as HandleKey;
      moved = false;
      start = last = [e.clientX, e.clientY];
      acc = valueOf(st.current, drag);
      try { svg.setPointerCapture(e.pointerId); } catch { /* 지원 안 하는 브라우저 */ }
      h.focus({ preventScroll: true });
      e.preventDefault();
    };
    const move = (e: PointerEvent) => {
      if (!drag) return;
      if (!moved && Math.hypot(e.clientX - start[0], e.clientY - start[1]) < 3) return;
      moved = true;
      if (drag === 'all') {
        const p = toSvg(e), a = angleMin(p.x, p.y);
        turned += wrapDiff(a - lastAngle);
        lastAngle = a;
        const d = Math.round(turned / STEP) * STEP;
        const wake = mod(base.wake + d);
        // 최종 기상이 자정을 넘는 자리로는 가지 않는다 (그 직전 위치에 멈춘다)
        if (wake + base.ext <= LATE_MAX) st.current = { bed: mod(base.bed + d), wake, ext: base.ext };
        schedule();
        return;
      }
      if (!zoomed) {
        const p = toSvg(e);
        st.current = moveHandle(st.current, drag, angleMin(p.x, p.y));
        schedule();
        return;
      }
      // 확대 중: 손가락이 호를 따라 움직인 거리만큼 값을 바꾼다 (화면이 움직여도 값이 튀지 않게)
      const dx = e.clientX - last[0], dy = e.clientY - last[1];
      last = [e.clientX, e.clientY];
      const ppm = MIN_LEN * (300 / view[2]) * pxPerUnit();  // 화면에서 1분이 몇 px인지
      const th = (valueOf(st.current, drag) / 1440) * 2 * Math.PI - Math.PI / 2;
      acc += (dx * -Math.sin(th) + dy * Math.cos(th)) / ppm;
      st.current = moveHandle(st.current, drag, acc);
      const now = valueOf(st.current, drag);
      if (Math.abs(wrapDiff(acc - now)) > STEP) acc = now;  // 한계에 닿으면 더 민 만큼은 버린다

      // 1시간을 넘으면 반대쪽 끝을 고정한 채 조금씩 축소 (끌던 끝이 안쪽으로 따라 들어온다)
      const zWant = zoomFor(st.current.ext);
      if (zWant < 300 / view[2] - 1e-3) {
        const [ax, ay] = pt(drag === 'late' ? st.current.wake : st.current.wake + st.current.ext);
        const fx = (ax - view[0]) / view[2], fy = (ay - view[1]) / view[3], sz = 300 / zWant;
        view = [ax - fx * sz, ay - fy * sz, sz, sz];
      }
      // 끌던 끝(손잡이와 시각 글자)이 화면 가장자리 56px 안에 계속 보이게 따라간다
      const [px, py] = pt(now, R + 14 / (300 / view[2]));
      const m = 56 / ((300 / view[2]) * pxPerUnit());
      view[0] = Math.min(px - m, Math.max(px + m - view[2], view[0]));
      view[1] = Math.min(py - m, Math.max(py + m - view[3], view[1]));
      schedule();
    };
    const up = () => {
      if (!drag) return;
      if (drag === 'all') {
        if (moved) commit();
        else if (tapWindow && st.current.ext < FULL_AT) zoomIn();
        drag = null;
        render();
        return;
      }
      const ext = st.current.ext;
      if (drag === 'wake' && !moved) zoomed ? zoomOut() : zoomIn();     // 기상 손잡이를 톡 누르면 확대/해제
      else if (moved && zoomed) ext >= FULL_AT ? zoomOut() : animateTo(targetView(st.current));
      else if (drag === 'late' && moved && ext > 0 && ext < FULL_AT) zoomIn();  // 끝 손잡이로 1시간 밑까지 줄이면 확대
      if (moved) commit();
      drag = null;
      render();
    };
    const cancel = () => { if (drag && moved) commit(); drag = null; render(); };

    const key = (e: KeyboardEvent) => {
      const h = (e.target as Element).closest<SVGGElement>('.handle');
      if (!h) return;
      const k = h.dataset.h as HandleKey;
      if (e.key === 'Enter' && k === 'wake') { zoomed ? zoomOut() : zoomIn(); return; }
      if (e.key === 'Escape' && zoomed) { zoomOut(); return; }
      const d = ({ ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 } as Record<string, number>)[e.key];
      if (!d) return;
      e.preventDefault();
      st.current = moveHandle(st.current, k, valueOf(st.current, k) + d * STEP);
      render();
      commit();
      const ext = st.current.ext;
      if (zoomed && k === 'late') ext >= FULL_AT ? zoomOut() : animateTo(targetView(st.current));
      else if (k === 'late' && ext > 0 && ext < FULL_AT) zoomIn();
    };

    svg.addEventListener('pointerdown', down);
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', cancel);
    svg.addEventListener('keydown', key);
    // 테마가 바뀌면 그라데이션 색을 다시 읽어 칠한다
    const mo = new MutationObserver(() => render());
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'class'] });

    api.current = {
      sync: (v) => { if (drag) return; st.current = v; render(); },
      zoomOut,
    };
    render();
    return () => {
      anim++;
      card.classList.remove('zoomed');
      cancelAnimationFrame(frame);
      svg.removeEventListener('pointerdown', down);
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      window.removeEventListener('pointercancel', cancel);
      svg.removeEventListener('keydown', key);
      mo.disconnect();
      api.current = null;
    };
  }, []);

  // 밖에서 값이 바뀌면(보드 값 수신, 저장 후 등) 다시 그린다
  useEffect(() => {
    const v = st.current;
    if (v.bed !== value.bed || v.wake !== value.wake || v.ext !== value.ext) api.current?.sync(value);
  }, [value.bed, value.wake, value.ext]);

  return (
    <section className="dialcard" ref={cardRef} aria-label="취침·기상 시각">
      <div className="dialhead">
        <div>
          <span className="k bed"><Icon name="moon" />취침</span>
          <span className="num" data-out="bed" />
        </div>
        <div>
          <span className="k wake"><Icon name="bell" />기상</span>
          <span className="num" data-out="wake" />
          <span className="lastwake">최종 <span className="num" data-out="late" /></span>
        </div>
      </div>
      <div className="dialwrap">
        <span className="zoomhint" aria-hidden>5분 단위로 맞추는 중</span>
        <svg ref={svgRef} className="dial" viewBox="0 0 300 300">
          <circle className="track" cx="150" cy="150" r="128" vectorEffect="non-scaling-stroke" />
          <circle className="face" cx="150" cy="150" r="108" />
          <g className="ticks" aria-hidden>
            {TICKS.map((t) => (
              <g key={t.h}>
                <line className={t.major ? 'tick major' : 'tick'} vectorEffect="non-scaling-stroke"
                  x1={t.x1} y1={t.y1} x2={t.x2} y2={t.y2} />
                {t.label && <text className={t.major ? 'hr major' : 'hr'} x={t.label[0]} y={t.label[1]}>{t.h}</text>}
              </g>
            ))}
          </g>
          <g className="fine" data-fine aria-hidden />
          <g className="gradarc" data-grad="ext" aria-hidden />
          <g className="gradarc" data-grad="goal" aria-hidden />
          <g className="grip" data-grip aria-hidden><line /><line /></g>
          <path className="bodyarc" data-arc="body" vectorEffect="non-scaling-stroke" aria-hidden />
          <path className="hitarc" data-arc="hit" vectorEffect="non-scaling-stroke" aria-hidden />
          <g className="ctr" aria-hidden>
            <text className="ctr-k" x="150" y="128">수면 시간</text>
            <text className="ctr-v" x="150" y="162" data-out="dur" />
            <text className="ctr-k" x="150" y="186" data-out="durnote" />
          </g>
          <g className="handle bed" data-h="bed" tabIndex={0} role="slider" aria-label="취침 시각"
            aria-valuemin={0} aria-valuemax={1439}>
            <circle r="13" />
            <path transform="scale(.62) translate(-12 -12)" d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z" />
          </g>
          <g className="handle late" data-h="late" tabIndex={-1} role="slider" aria-label="최종 기상 시각"
            aria-valuemin={0} aria-valuemax={1435}>
            <circle r="11" />
            <path d="M-4 0h8M0-4v8" transform="rotate(45)" />
          </g>
          <g className="handle" data-h="wake" tabIndex={0} role="slider"
            aria-label="기상 시각. Enter를 누르면 기상 구간을 확대해요" aria-valuemin={0} aria-valuemax={1435}>
            <circle r="13" />
            <path transform="scale(.85)" d="M-5 3V-1a5 5 0 0 1 10 0v4l1.5 2h-13zM-1.5 7h3" />
          </g>
        </svg>
        <button type="button" className="zoomdone" onClick={() => api.current?.zoomOut()}>완료</button>
      </div>
    </section>
  );
}
