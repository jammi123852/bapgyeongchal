// 날짜·시각 선택기(M1.3): '2026-11-27 13:00'을 직접 치지 않게 버튼으로 고른다.
// - 아침·점심·저녁·야식은 '그 시간대'(입력 편의용 구간)로 저장한다. 정확한 시각으로 바꾸지 않는다.
// - 날짜만 기억하면 날짜만, 모르면 '기억나지 않아요'(시각 없음).
// - 아직 오지 않은 시간대는 고를 수 없다(버튼 비활성).
import { useMemo, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { colors, font, ink, pillBase, pillOn, radius, space } from '../theme';

export type WhenValue =
  | { precision: 'NOW'; label: string }
  | { precision: 'EXACT'; at: string; label: string }
  | { precision: 'RANGE'; earliest: string; latest: string; label: string }
  | { precision: 'DATE'; date: string; label: string }
  | { precision: 'UNKNOWN'; label: string };

const SLOTS = [
  { key: 'morning', label: '아침', from: 5, to: 10 },
  { key: 'lunch', label: '점심', from: 11, to: 14 },
  { key: 'dinner', label: '저녁', from: 17, to: 21 },
  { key: 'late', label: '야식', from: 21, to: 24 },
] as const;
const DAY_LABEL = ['오늘', '어제', '그저께'];
const pad = (n: number) => String(n).padStart(2, '0');
const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
function dayStart(offset: number): Date {
  const d = new Date();
  d.setHours(0, 0, 0, 0);
  d.setDate(d.getDate() - offset);
  return d;
}
function at(day: Date, h: number, m = 0): Date {
  const d = new Date(day);
  if (h >= 24) d.setHours(23, 59, 0, 0);
  else d.setHours(h, m, 0, 0);
  return d;
}
const dayName = (o: number) => DAY_LABEL[o] ?? `${dayStart(o).getMonth() + 1}/${dayStart(o).getDate()}`;

function Chip({ label, on, disabled, onPress }: { label: string; on?: boolean; disabled?: boolean; onPress: () => void }) {
  return (
    <Pressable
      accessibilityRole="radio"
      accessibilityState={{ checked: !!on, disabled: !!disabled }}
      aria-checked={!!on}
      disabled={disabled}
      onPress={onPress}
      style={[styles.chip, on && pillOn, disabled && styles.off]}
    >
      <Text style={[styles.chipText, on && { color: colors.primaryText }, disabled && { color: colors.sub }]}>{label}</Text>
    </Pressable>
  );
}

// 먹은 때(식사) — 방금 / 오늘·어제·그저께·더 전 × 아침·점심·저녁·야식·날짜만·정확한 시각 / 기억나지 않아요
export function MealWhenPicker({ value, onChange, allowNow = true }: { value: WhenValue | null; onChange: (v: WhenValue) => void; allowNow?: boolean }) {
  const [day, setDay] = useState<number | null>(null);
  const [moreDays, setMoreDays] = useState(false);
  const [exact, setExact] = useState(false);
  const [hour, setHour] = useState(12);
  const [minute, setMinute] = useState(0);
  const now = Date.now();
  const pick = (v: WhenValue) => onChange(v);
  const chooseExact = (h: number, m: number) => {
    if (day === null) return;
    const t = at(dayStart(day), h, m);
    if (t.getTime() > now) return;
    pick({ precision: 'EXACT', at: t.toISOString(), label: `${dayName(day)} ${pad(h)}:${pad(m)}` });
  };
  return (
    <View style={{ gap: space.sm }} accessibilityLabel="먹은 때 고르기">
      <View style={styles.row}>
        {allowNow && <Chip label="방금" on={value?.precision === 'NOW'} onPress={() => { setDay(null); pick({ precision: 'NOW', label: '방금' }); }} />}
        {[0, 1, 2].map((o) => (
          <Chip key={o} label={dayName(o)} on={day === o} onPress={() => { setDay(o); setExact(false); }} />
        ))}
        <Chip label="더 전" on={moreDays} onPress={() => setMoreDays(!moreDays)} />
        <Chip label="기억나지 않아요" on={value?.precision === 'UNKNOWN'} onPress={() => { setDay(null); pick({ precision: 'UNKNOWN', label: '시각 모름' }); }} />
      </View>
      {moreDays && (
        <View style={styles.row}>
          {[3, 4, 5, 6, 7, 8, 9].map((o) => (
            <Chip key={o} label={dayName(o)} on={day === o} onPress={() => { setDay(o); setExact(false); }} />
          ))}
        </View>
      )}
      {day !== null && (
        <View style={styles.row} accessibilityLabel={`${dayName(day)} 언제`}>
          {SLOTS.map((s) => {
            const from = at(dayStart(day), s.from);
            const to = at(dayStart(day), s.to);
            const disabled = from.getTime() > now;
            const on = value?.precision === 'RANGE' && value.label === `${dayName(day)} ${s.label}`;
            return (
              <Chip
                key={s.key}
                label={s.label}
                on={on}
                disabled={disabled}
                onPress={() => pick({ precision: 'RANGE', earliest: from.toISOString(), latest: new Date(Math.min(to.getTime(), now)).toISOString(), label: `${dayName(day)} ${s.label}` })}
              />
            );
          })}
          <Chip label="날짜만 알아요" on={value?.precision === 'DATE' && value.date === ymd(dayStart(day))} onPress={() => pick({ precision: 'DATE', date: ymd(dayStart(day)), label: `${dayName(day)}(시각 모름)` })} />
          <Chip label="정확한 시각" on={exact} onPress={() => setExact(!exact)} />
        </View>
      )}
      {day !== null && exact && (
        <View style={styles.exact}>
          <View style={styles.stepper}>
            <Pressable accessibilityRole="button" accessibilityLabel="한 시간 앞으로" onPress={() => setHour((hour + 23) % 24)} style={styles.step}><Text style={styles.stepText}>−</Text></Pressable>
            <Text style={styles.hour} accessibilityLabel={`${hour}시`}>{pad(hour)}시</Text>
            <Pressable accessibilityRole="button" accessibilityLabel="한 시간 뒤로" onPress={() => setHour((hour + 1) % 24)} style={styles.step}><Text style={styles.stepText}>＋</Text></Pressable>
          </View>
          <View style={styles.row}>
            {[0, 15, 30, 45].map((m) => (
              <Chip key={m} label={`${pad(m)}분`} on={minute === m} onPress={() => setMinute(m)} />
            ))}
          </View>
          <Chip
            label={at(dayStart(day), hour, minute).getTime() > now ? '아직 오지 않은 시각이에요' : `${dayName(day)} ${pad(hour)}:${pad(minute)}로 정하기`}
            disabled={at(dayStart(day), hour, minute).getTime() > now}
            onPress={() => chooseExact(hour, minute)}
          />
        </View>
      )}
      {value && <Text style={styles.picked}>고른 때: {value.label}</Text>}
    </View>
  );
}

// 증상이 시작된 때 — 방금 / 1~3시간 전 / 오늘 아침·점심·저녁 / 어제 / 그 이전 / 정확한 시각 / 기억나지 않아요
export function OnsetPicker({ value, onChange }: { value: WhenValue | null; onChange: (v: WhenValue) => void }) {
  const [exact, setExact] = useState(false);
  const opts = useMemo(() => {
    const now = new Date();
    const today = dayStart(0);
    const yest = dayStart(1);
    const iso = (d: Date) => d.toISOString();
    const clip = (d: Date) => new Date(Math.min(d.getTime(), now.getTime()));
    const range = (label: string, a: Date, b: Date): WhenValue & { disabled: boolean } => ({
      precision: 'RANGE', earliest: iso(a), latest: iso(clip(b)), label, disabled: a.getTime() > now.getTime(),
    });
    return [
      { precision: 'NOW' as const, label: '방금', disabled: false },
      range('1~3시간 전', new Date(now.getTime() - 3 * 3600e3), new Date(now.getTime() - 3600e3)),
      range('오늘 아침', at(today, 5), at(today, 11)),
      range('오늘 점심', at(today, 11), at(today, 15)),
      range('오늘 저녁', at(today, 17), at(today, 22)),
      range('어제', yest, at(yest, 24)),
      range('그 이전', dayStart(10), yest),
    ];
  }, []);
  return (
    <View style={{ gap: space.sm }}>
      <View style={styles.row} accessibilityRole="radiogroup" accessibilityLabel="증상이 시작된 때">
        {opts.map((o) => (
          <Chip key={o.label} label={o.label} disabled={o.disabled} on={value?.label === o.label} onPress={() => { setExact(false); const { disabled: _d, ...v } = o; onChange(v as WhenValue); }} />
        ))}
        <Chip label="정확한 시각" on={exact} onPress={() => setExact(!exact)} />
        <Chip label="기억나지 않아요" on={value?.precision === 'UNKNOWN'} onPress={() => { setExact(false); onChange({ precision: 'UNKNOWN', label: '기억나지 않아요' }); }} />
      </View>
      {exact && <MealWhenPicker value={value?.precision === 'EXACT' ? value : null} onChange={onChange} allowNow={false} />}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  chip: { ...pillBase, minHeight: 44, justifyContent: 'center' },
  chipText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  off: { opacity: 0.45 },
  exact: { gap: space.sm, padding: space.sm, borderRadius: radius.sm, backgroundColor: colors.soft },
  stepper: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  step: { width: 48, height: 44, borderRadius: radius.sm, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.card, ...ink },
  stepText: { fontSize: font.lg, fontWeight: '800', color: colors.text },
  hour: { fontSize: font.lg, fontWeight: '800', color: colors.text, minWidth: 64, textAlign: 'center' },
  picked: { fontSize: font.sm, color: colors.sub },
});

// API 로 보낼 모양: When(백엔드 m13) / 식사 입력(m12 MealInput) / 질문 답 times·ranges
export function toWhen(v: WhenValue | null): Record<string, string> {
  if (!v) return { precision: 'NOW' };
  if (v.precision === 'EXACT') return { precision: 'EXACT', at: v.at };
  if (v.precision === 'RANGE') return { precision: 'RANGE', earliest: v.earliest, latest: v.latest };
  if (v.precision === 'DATE') return { precision: 'DATE', date: v.date };
  return { precision: v.precision };
}
