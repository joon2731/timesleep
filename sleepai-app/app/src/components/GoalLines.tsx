/**
 * 막대그래프의 그날 목표 점선. 목표가 같은 날이 이어지면 한 줄로 그리고,
 * 점선 무늬를 x=0 기준으로 맞춰 줄이 끊겨도 같은 높이면 이어져 보이게 한다.
 * 값이 없는(null) 날은 비운다.
 */
const DASH = 3, GAP = 4, PERIOD = DASH + GAP;

export default function GoalLines({ goals, left, slot, y }: {
  goals: (number | null)[];
  left: number;
  slot: number;
  y: (m: number) => number;
}) {
  const runs: { from: number; to: number; g: number }[] = [];
  goals.forEach((g, i) => {
    const last = runs[runs.length - 1];
    if (g === null) return;
    if (last && last.g === g && last.to === i - 1) last.to = i;
    else runs.push({ from: i, to: i, g });
  });
  return (
    <g>
      {runs.map((r) => {
        const x1 = left + slot * r.from + 2, x2 = left + slot * (r.to + 1) - 2;
        return (
          <line key={r.from} className="goal" x1={x1} x2={x2} y1={y(r.g)} y2={y(r.g)}
            strokeDasharray={`${DASH} ${GAP}`} strokeDashoffset={x1 % PERIOD} />
        );
      })}
    </g>
  );
}
