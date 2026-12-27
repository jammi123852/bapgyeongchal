// 디자인 토큰. 기준: 프로젝트 루트 DESIGN.md.
// 2026-11-25 귀여운 일러스트 냉장고 방향(사용자 승인 시안 ~/sandbox/bap-astryx): 따뜻한 부엌 벽 + 민트 냉장고 + 진한 녹색 외곽선.
// 예전 이름(card·sub·line·soft·warn·warnSoft)은 기존 화면이 쓰므로 새 값으로 유지한다.
export const colors = {
  bg: '#F4F1EA', // 부엌 벽 (화면 배경, 따뜻한 미색)
  surface: '#FFFFFF', // 용기·시트·입력칸
  card: '#FFFFFF',
  interior: '#FAFDFB', // 냉장실 안쪽
  freezer: '#DCEEF8',
  freezerInk: '#2C5874',
  pantry: '#F2E4CF',
  pantryInk: '#6A4C2C',
  text: '#22302A',
  sub: '#5B6761', // textMuted
  line: '#D8D3C8', // 연한 구분선 (미색 배경에 맞춘 따뜻한 회색)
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
  dangerSoft: '#F9DEDA',
  // 일러스트 요소 (2026-11-25)
  outline: '#2E4A3E', // 냉장고·용기·스티커 외곽선
  body: '#BFE5D3', // 냉장고 몸체 민트
  bodyHi: '#D6F0E3',
  bodyLo: '#9DD0B9',
  glass: '#CFE6EE', // 유리 선반
  glassEdge: '#9CC4D2',
  wood: '#E3B985', // 나무 선반
  woodLo: '#C9965E',
  memo: '#FFF4B8', // 메모지
  memoInk: '#5A5130',
  pin: '#F08A7E', // 압정·볼터치
  lidOver: '#E8867A', // 뚜껑 색 = 기한 (지남)
  lidSoon: '#F8DC8E',
  lidCalm: '#9FD3B8',
  lidNone: '#CFD8D3',
};

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 };
export const radius = { sm: 6, md: 14, lg: 24, pill: 999 };
export const font = { xs: 12, sm: 14, base: 16, lg: 19, xl: 23, xxl: 28 };
export const stroke = { thin: 2, bold: 3 }; // 일러스트 외곽선 두께

// 부드러운 그림자 (기존 화면 호환)
export const shadow = {
  shadowColor: '#22302A',
  shadowOpacity: 0.08,
  shadowRadius: 8,
  shadowOffset: { width: 0, height: 2 },
  elevation: 2,
};

// 일러스트 그림자: 번지지 않고 아래로 딱 떨어지는 그림자 (냉장고·메모·먼저 딱지 용기)
export const pop = {
  shadowColor: '#22302A',
  shadowOpacity: 0.16,
  shadowRadius: 0,
  shadowOffset: { width: 0, height: 4 },
  elevation: 3,
};

// 공통 모양 조각 (2026-11-25): 화면마다 소재는 달라도 선·모서리·그림자 언어는 같게
export const ink = { borderWidth: stroke.thin, borderColor: colors.outline } as const;
// 종이 카드 (레시피 카드·기록지·쪽지 등): 흰 바탕 + 외곽선 + 아래로 떨어지는 그림자
export const paper = {
  backgroundColor: colors.surface,
  borderRadius: 18,
  borderWidth: stroke.thin,
  borderColor: colors.outline,
  ...pop,
} as const;
// 알약 칩/버튼
export const pillBase = {
  borderRadius: radius.pill,
  borderWidth: stroke.thin,
  borderColor: colors.outline,
  backgroundColor: colors.surface,
  minHeight: 44,
  paddingHorizontal: space.md + 2,
  justifyContent: 'center',
  alignItems: 'center',
} as const;
export const pillOn = { backgroundColor: colors.primary, borderColor: colors.outline } as const;
// 입력칸: 흰 바탕 + 외곽선, 모서리 중간
export const field = {
  minHeight: 48,
  borderRadius: radius.md,
  borderWidth: stroke.thin,
  borderColor: colors.outline,
  backgroundColor: colors.surface,
  paddingHorizontal: space.md,
  fontSize: font.base,
  color: colors.text,
} as const;
