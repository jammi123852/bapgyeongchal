// PC 웹 화면 폭 단계 (FINAL-1, 2026-11-29). 디자인 토큰(theme.ts)은 그대로 두고 배치만 화면 폭에 맞춘다.
// - phone(<760): 기존 모바일 1열 그대로
// - tablet(760~1099): 1열이지만 내용 폭을 조금 넓힘
// - wide(>=1100): 목록 + 상세를 나란히 놓는 2열 배치
// 내용 성격별 최대 폭: 읽기·입력 화면은 좁게(reading), 목록·비교 화면은 넓게(wide).
import { useWindowDimensions } from 'react-native';

export const WIDTH = { phone: 560, reading: 760, medium: 1120, wide: 1440 } as const;

export function useLayout() {
  const { width, height } = useWindowDimensions();
  const wide = width >= 1100;
  const tablet = width >= 760 && !wide;
  return { width, height, wide, tablet, phone: width < 760 };
}

// 화면 내용 틀: 폭 단계별 최대 폭 (phone 은 기존 560)
export function frame(max: number, wide: boolean, tablet: boolean) {
  return { maxWidth: wide ? max : tablet ? Math.min(max, WIDTH.reading) : WIDTH.phone, width: '100%' as const, alignSelf: 'center' as const };
}
