// PC 넓은 화면에서 같은 모양 카드를 여러 열로 놓는 틀 (FINAL-1). 카드 디자인은 그대로, 배치만 바꾼다.
// cols=1 이면 기존처럼 세로 한 줄. 카드가 펼쳐져 길어져도 옆 카드는 늘어나지 않게 위쪽 정렬.
import { Children, ReactNode, useState } from 'react';
import { View } from 'react-native';

import { space } from '../theme';

export function Grid({ cols, gap = space.md, children }: { cols: number; gap?: number; children: ReactNode }) {
  const [w, setW] = useState(0);
  const items = Children.toArray(children).filter(Boolean);
  if (cols <= 1) return <View style={{ gap }}>{items}</View>;
  const itemW = w > 0 ? Math.floor((w - gap * (cols - 1)) / cols) : undefined;
  return (
    <View
      onLayout={(e) => setW(e.nativeEvent.layout.width)}
      style={{ flexDirection: 'row', flexWrap: 'wrap', gap, alignItems: 'flex-start' }}
    >
      {items.map((child, i) => (
        <View key={i} style={{ width: itemW ?? `${Math.floor(100 / cols) - 2}%` }}>
          {child}
        </View>
      ))}
    </View>
  );
}
