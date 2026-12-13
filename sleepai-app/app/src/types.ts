// 보드 API 응답 형식 (프로토타입 초안). 가짜 보드 서버 mock-board/server.py와 맞춘다.

export type BoardState = 'AWAY' | 'IN_BED_AWAKE' | 'ASLEEP' | 'SENSOR_ERROR';

export interface BoardInfo {
  device_id: string;
  name: string;
  api_version: string;
  sensor_firmware: string;
  board: string;
  timezone: string;
  /** 보드 호스트 이름. 앱이 `<hostname>.local`로 다시 찾을 때 쓴다 */
  hostname?: string;
  mock?: boolean;
}

export interface Status {
  state: BoardState;
  /** 화면 표시용 상태. 침대를 나오면 state보다 먼저 AWAY가 된다(수면 기록·SmartThings는 state 기준). 이 값을 주지 않는 보드면 없음 */
  display_state?: BoardState;
  sleep_probability: number | null;
  recent_movement: number | null;
  sensor: { ok: boolean; last_received_at: string };
  session_active: boolean;
  /** 진행 중 세션의 침대 진입 시각. 세션이 없거나 이 값을 주지 않는 보드면 null/없음 */
  bed_in_at?: string | null;
  accumulated_sleep_minutes: number;
  /** 수면 목표 (하나) */
  goal_minutes: number;
  /** 지금 자는(잘) 밤의 일정. 일어나는 날 기준. 일정이 없는 날은 null. 이 값을 주지 않는 이전 보드면 없음 */
  tonight?: Tonight | null;
  next_alarm: { earliest: string; latest: string; status: string } | null;
  time_synced: boolean;
  smartthings_connected: boolean;
  calibration: {
    has_profile: boolean;
    completed_at: string | null;
    /** 재실 기준의 단계 (ADR-0011). provisional: 누운 값만 있음, confirmed: 빈 침대 값까지 반영. 보정이 없거나 값을 주지 않는 보드면 null/없음 */
    stage?: 'provisional' | 'confirmed' | null;
    /** 하루를 봐도 침대가 비어 보인 적이 없어 다시 보정해야 함 */
    needs_recalibration?: boolean;
  };
}

/** 요일별 수면 일정 하나 (ADR-0010). 계획 수면 = 취침 → 가장 이른 기상 */
export interface Schedule {
  id: string;
  /** 일어나는 날 기준 요일. 0=일 … 6=토. 한 요일은 일정 하나에만 */
  days: number[];
  bed_time: string;      // "23:30"
  wake_earliest: string; // "06:30"
  wake_latest: string;
  alarm_enabled: boolean;
}

/** 보드 수면 설정 (애플 건강 방식). 목표는 하나, 일정은 요일별 취침·기상. 일정이 없는 요일은 알람 없이 기록만 */
export interface Settings {
  goal_minutes: number;
  schedules: Schedule[];
}

export interface Tonight {
  date: string;            // 일어나는 날 "2026-12-08"
  schedule_id: string;
  bed_time: string;        // ISO, 계획 취침
  planned_minutes: number; // 계획 수면
  wake_earliest: string;   // ISO
  wake_latest: string;     // ISO
  alarm_enabled: boolean;
}

export type EpochLabel = 'sleep' | 'wake' | 'away' | 'none';

export interface SessionSummary {
  id: string;
  nap: boolean;
  date: string;
  bed_in_at: string;
  sleep_onset_at: string;
  wake_at: string;
  end_at: string;
  end_reason: string;
  goal_minutes: number;
  sleep_minutes: number;
  wake_minutes: number;
  away_minutes: number;
  none_minutes: number;
  none_ratio: number;
  mid_wake_count: number;
  mid_wake_minutes: number;
  alarm: { fired_at: string; reason: 'goal_met' | 'deadline'; accumulated_sleep_minutes: number } | null;
}

export interface SessionDetail extends SessionSummary {
  epochs: { t: string; label: EpochLabel; sleep_probability: number | null }[];
}

export interface DaySummary {
  date: string;
  total_sleep_minutes: number | null; // 기록 없는 날은 null
  nap_minutes: number;
  goal_minutes: number;
  sessions: SessionSummary[];
}

export interface SleepDebt {
  status: 'insufficient' | 'met' | 'temporary' | 'persistent';
  debt_minutes: number | null;
  period: { from: string; to: string };
  valid_days: number;
  total_days: number;
  evidence_dates: string[];
  suggestion: { add_minutes: number; new_goal_minutes: number; recommended_bedtime: string } | null;
}

export interface BoardEvent {
  seq: number;
  type: 'state_changed' | 'sleep_onset' | 'wake' | 'session_end' | 'alarm';
  at: string;
  payload: Record<string, unknown>;
}

export interface EventsResponse {
  events: BoardEvent[];
  latest_seq: number;
}

export interface Calibration {
  status: 'idle' | 'running' | 'passed' | 'failed' | 'cancelled';
  active_profile: { id: string; completed_at: string } | null;
  steps: { key: string; guide: string }[];
  step_index: number | null;
  progress: number;
  /** 진행 중일 때 남은 시간(초) */
  seconds_left?: number | null;
  /** 실패 이유 */
  reason?: string;
  /** 통과했을 때: 누운 사람을 본 거리와 재실 기준의 단계 */
  result?: { distance_m: number | null; stage: 'provisional' | 'confirmed' | null };
}
