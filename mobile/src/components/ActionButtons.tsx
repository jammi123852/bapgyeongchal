// 원탭 기록 버튼: 먹음 / 일부 / 버림 / 기한지남. '일부'는 남은 양 프리셋 한 번 더.
import { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import type { ActionType } from '../api';
import { colors, font, pillBase, pillOn, pop, space } from '../theme';

const PARTIAL_PRESETS: { label: string; ratio: string }[] = [
  { label: '3/4 남음', ratio: '0.75' },
  { label: '절반 남음', ratio: '0.50' },
  { label: '1/4 남음', ratio: '0.25' },
];

interface Props {
  itemName: string;
  currentRatio: string | null;
  disabled?: boolean;
  // 기한이 지난 음식: '다 먹음'을 강조하지 않고 '버림'을 앞에 둔다 (먹어도 된다는 신호를 주지 않는다)
  expired?: boolean;
  onAction: (action: ActionType, remainingRatio?: string) => void;
}

export function ActionButtons({ itemName, currentRatio, disabled, expired, onAction }: Props) {
  const [choosingPartial, setChoosingPartial] = useState(false);
  const current = currentRatio === null ? 1 : Number(currentRatio);
  const presets = PARTIAL_PRESETS.filter((p) => Number(p.ratio) < current);

  if (choosingPartial) {
    return (
      <View style={styles.row}>
        {presets.map((p) => (
          <Chip
            key={p.ratio}
            label={p.label}
            accessibilityLabel={`${itemName} ${p.label}`}
            disabled={disabled}
            onPress={() => {
              setChoosingPartial(false);
              onAction('PARTIALLY_CONSUMED', p.ratio);
            }}
          />
        ))}
        <Chip label="취소" subtle onPress={() => setChoosingPartial(false)} />
      </View>
    );
  }

  // QA-01: 버튼은 모두 '누르면 바로 기록되는 행동'(같은 모양). 이미 고른 상태처럼 보이는 진한 강조는 쓰지 않는다. 버림은 주의 테두리
  const discard = (
    <Chip
      key="discard"
      label="버렸어요"
      danger
      accessibilityLabel={`${itemName} 버림 기록`}
      disabled={disabled}
      onPress={() => onAction('DISCARDED')}
    />
  );
  return (
    <View style={{ gap: space.xs, marginTop: space.md }}>
    <Text style={styles.state}>지금 상태: {current < 1 ? `보관 중 · ${Math.round(current * 100)}% 남음` : '보관 중'} · 아래 버튼을 누르면 바로 기록돼요(10분 안에 되돌릴 수 있어요)</Text>
    <View style={[styles.row, { marginTop: 0 }]}>
      {expired && discard}
      <Chip
        label="다 먹었어요"
        accessibilityLabel={`${itemName} 다 먹음 기록`}
        disabled={disabled}
        onPress={() => onAction('CONSUMED')}
      />
      {presets.length > 0 && (
        <Chip
          label="일부 먹었어요"
          accessibilityLabel={`${itemName} 일부 먹음 기록`}
          disabled={disabled}
          onPress={() => setChoosingPartial(true)}
        />
      )}
      {!expired && discard}
      <Chip
        label="기한 지났어요"
        accessibilityLabel={`${itemName} 기한 지남 기록`}
        disabled={disabled}
        onPress={() => onAction('MARKED_EXPIRED')}
      />
    </View>
    </View>
  );
}

interface ChipProps {
  label: string;
  onPress: () => void;
  primary?: boolean;
  subtle?: boolean;
  danger?: boolean;
  disabled?: boolean;
  accessibilityLabel?: string;
}

function Chip({ label, onPress, primary, subtle, danger, disabled, accessibilityLabel }: ChipProps) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? label}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.chip,
        primary && styles.chipPrimary,
        subtle && styles.chipSubtle,
        danger && styles.chipDanger,
        (pressed || disabled) && { opacity: 0.6 },
      ]}
    >
      <Text style={[styles.chipText, primary && styles.chipTextPrimary, danger && styles.chipTextDanger]}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: space.xs, marginTop: space.md },
  chip: {
    ...pillBase,
    flex: 1,
    minHeight: 46,
    paddingHorizontal: space.xs,
  },
  chipPrimary: { ...pillOn, ...pop },
  chipSubtle: { borderColor: 'transparent', backgroundColor: 'transparent' },
  chipText: { fontSize: font.sm, color: colors.text, fontWeight: '700' },
  chipTextPrimary: { color: colors.primaryText },
  chipDanger: { borderColor: colors.danger, borderWidth: 2 },
  chipTextDanger: { color: colors.danger },
  state: { fontSize: font.sm, color: colors.text },
});
