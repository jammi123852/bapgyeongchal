// 날짜는 시각 없는 'YYYY-MM-DD' 로 다룬다 (백엔드 expiry_date 가 DATE 타입).

function pad(n: number): string {
  return String(n).padStart(2, '0');
}

export function toIsoDate(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function daysFromToday(offset: number): string {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return toIsoDate(d);
}

// QA-01: 형식(YYYY-MM-DD)과 달력상 존재 여부를 나눠 안내한다(2026-02-30 은 형식은 맞지만 없는 날짜)
export function dateInputProblem(value: string): 'FORMAT' | 'NOT_A_DATE' | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return 'FORMAT';
  return isValidIsoDate(value) ? null : 'NOT_A_DATE';
}
export const DATE_PROBLEM_TEXT = {
  FORMAT: '날짜를 2026-10-01 처럼 연-월-일 순서로 입력해 주세요.',
  NOT_A_DATE: '없는 날짜예요. 월과 일을 다시 확인해 주세요.',
} as const;

export function isValidIsoDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [y, m, d] = value.split('-').map(Number);
  const date = new Date(y, m - 1, d);
  return date.getFullYear() === y && date.getMonth() === m - 1 && date.getDate() === d;
}

// 목록용 짧은 표시. 판정 표현(상함 등)은 쓰지 않는다.
export function dDayLabel(expiry: string | null): string {
  if (!expiry) return '기한 없음';
  const [y, m, d] = expiry.split('-').map(Number);
  const target = new Date(y, m - 1, d);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const diff = Math.round((target.getTime() - today.getTime()) / 86_400_000);
  if (diff < 0) return `D+${-diff}`;
  if (diff === 0) return 'D-DAY';
  return `D-${diff}`;
}

// 오늘부터 기한까지 남은 일수 (지났으면 음수). 기한 없으면 null.
export function daysLeft(expiry: string | null): number | null {
  if (!expiry) return null;
  const [y, m, d] = expiry.split('-').map(Number);
  const target = new Date(y, m - 1, d);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return Math.round((target.getTime() - today.getTime()) / 86_400_000);
}

// 화면 표시용 한국어 날짜 (Intl). 'YYYY-MM-DD' 는 현지 날짜로 읽는다(UTC 로 읽으면 하루 밀릴 수 있음).
const MONTH_DAY = new Intl.DateTimeFormat('ko-KR', { month: 'long', day: 'numeric' });
const YEAR_MONTH_DAY = new Intl.DateTimeFormat('ko-KR', { year: 'numeric', month: 'long', day: 'numeric' });
const MONTH_DAY_TIME = new Intl.DateTimeFormat('ko-KR', {
  month: 'long',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
});

function parseLocal(value: string): Date {
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const [y, m, d] = value.split('-').map(Number);
    return new Date(y, m - 1, d);
  }
  return new Date(value);
}

// '2026-10-05' → '10월 5일'
export function formatMonthDay(value: string): string {
  return MONTH_DAY.format(parseLocal(value));
}

// '2026-10-05…' → '2026년 10월 5일'
export function formatFullDate(value: string): string {
  return YEAR_MONTH_DAY.format(parseLocal(value));
}

// ISO 시각 → '10월 5일 08:05'
export function formatMonthDayTime(value: string): string {
  return MONTH_DAY_TIME.format(new Date(value));
}
