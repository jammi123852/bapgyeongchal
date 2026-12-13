// 요리 분류 칩 (배달앱 카테고리처럼 가로로 넘겨 고른다). 지금 만들 수 있는 요리가 없는 분류는 흐리게.
import { Pressable, ScrollView, StyleSheet, Text } from 'react-native';

import type { StyleCount } from '../api';
import { colors, radius, space } from '../theme';

interface Props {
  styles: StyleCount[];
  selected: string | null; // null = 전체
  onSelect: (style: string | null) => void;
}

export function StyleChips({ styles: items, selected, onSelect }: Props) {
  const chips: { key: string | null; label: string; count: number | null }[] = [
    { key: null, label: '전체', count: null },
    ...items.map((s) => ({ key: s.style, label: s.style, count: s.count })),
  ];
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.row}>
      {chips.map((c) => {
        const on = selected === c.key;
        const empty = c.count === 0;
        return (
          <Pressable
            key={c.label}
            accessibilityRole="tab"
            accessibilityState={{ selected: on, disabled: empty }}
            aria-selected={on}
            disabled={empty}
            onPress={() => onSelect(c.key)}
            style={[styles.chip, on && styles.chipOn, empty && styles.chipEmpty]}
          >
            <Text style={[styles.text, on && styles.textOn]}>
              {c.label}
              {c.count !== null && c.count > 0 ? ` ${c.count}` : ''}
            </Text>
          </Pressable>
        );
      })}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  row: { gap: space.sm, paddingVertical: space.xs },
  chip: {
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.card,
    borderRadius: 999,
    paddingHorizontal: space.md,
    minHeight: 44,
    justifyContent: 'center',
  },
  chipOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  chipEmpty: { opacity: 0.4 },
  text: { fontSize: 14, color: colors.text, fontWeight: '600' },
  textOn: { color: colors.primaryText },
});
