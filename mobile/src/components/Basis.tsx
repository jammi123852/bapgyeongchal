// 기준·한계·면책 문장을 패널 맨 아래 '기준 ▼' 하나로 접는다(FINAL-2 문구 원칙, docs/UX_WRITING.md).
// 내용은 지우지 않고 기본 화면에서만 감춘다.
import { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { colors, font, space } from '../theme';

export function Basis({ items, label = '기준' }: { items: (string | null | undefined | false)[]; label?: string }) {
  const [open, setOpen] = useState(false);
  const list = items.filter((x): x is string => !!x && x.trim().length > 0);
  if (!list.length) return null;
  return (
    <View style={{ gap: 2 }}>
      <Pressable accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={() => setOpen(!open)} style={styles.toggle}>
        <Text style={styles.label}>{label} {open ? '▲' : '▼'}</Text>
      </Pressable>
      {open && list.map((t) => <Text key={t} style={styles.body}>{t}</Text>)}
    </View>
  );
}

const styles = StyleSheet.create({
  toggle: { minHeight: 36, justifyContent: 'center', alignSelf: 'flex-start' },
  label: { fontSize: font.sm, fontWeight: '700', color: colors.sub },
  body: { fontSize: font.sm, color: colors.text, lineHeight: 21, marginBottom: space.xs },
});
