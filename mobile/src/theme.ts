// 디자인 토큰. 기준: 프로젝트 루트 DESIGN.md (2026-10-02 냉장고 내부 방향).
// 예전 이름(card·sub·line·soft·warn·warnSoft)은 기존 화면이 쓰므로 새 값으로 유지한다.
export const colors = {
  bg: '#EDEFEC', // 부엌 벽 (화면 배경)
  surface: '#FFFFFF', // 냉장고 몸체·시트·입력칸
  card: '#FFFFFF',
  interior: '#F5F8F6', // 냉장실 안쪽
  freezer: '#E2EDF4',
  freezerInk: '#2C5874',
  pantry: '#F2EADF',
  pantryInk: '#6A4C2C',
  text: '#1D2420',
  sub: '#56605A', // textMuted
  line: '#D3DAD5', // border
  primary: '#2F6B4F',
  primaryText: '#FFFFFF',
  soft: '#E1EEE6', // primarySoft
  urgent: '#F6C453', // D-0~D-1 스티커
  urgentInk: '#3D2A00',
  soon: '#FBE8B8', // D-2~D-3 스티커
  soonInk: '#4A3500',
  warn: '#8A4B12',
  warnSoft: '#FBEBD5',
  danger: '#9E3329',
  dangerSoft: '#F7E3E0',
};

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 };
export const radius = { sm: 6, md: 12, lg: 22 };
export const font = { xs: 12, sm: 14, base: 16, lg: 19, xl: 23, xxl: 28 };

// 냉장고 몸체·하단 바에만 쓰는 그림자 (DESIGN.md 12)
export const shadow = {
  shadowColor: '#1D2420',
  shadowOpacity: 0.08,
  shadowRadius: 8,
  shadowOffset: { width: 0, height: 2 },
  elevation: 2,
};
