// 냉장고 성적표: 한 달 동안 다 먹음 / 버림 / 기한 지남, 다 먹은 비율(지난달 대비), 버린 음식 값(추정).
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { ApiError, MonthSummary, api } from '../api';
import { colors, ink, paper, pillBase, radius, space, stroke } from '../theme';
import { WIDTH, frame, useLayout } from '../layout';

interface Props {
  token: string;
  onClose: () => void;
  onUnauthorized: () => void;
}

function shiftMonth(month: string, delta: number): string {
  const [y, m] = month.split('-').map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
}

function monthLabel(month: string): string {
  return `${Number(month.slice(5, 7))}월`;
}

function won(n: number): string {
  return n.toLocaleString('ko-KR');
}

export function StatsScreen({ token, onClose, onUnauthorized }: Props) {
  const { wide, tablet } = useLayout(); // PC 웹 폭 단계 (FINAL-1)
  const [month, setMonth] = useState<string | null>(null); // null = 이번 달 (서버 기준)
  const [thisMonth, setThisMonth] = useState<string | null>(null);
  const [current, setCurrent] = useState<MonthSummary | null>(null);
  const [previous, setPrevious] = useState<MonthSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    (target: string | null) => {
      setError(null);
      api
        .monthStats(token, target)
        .then((res) => {
          setCurrent(res.current);
          setPrevious(res.previous);
          setThisMonth((m) => m ?? res.current.month);
        })
        .catch((e) => {
          if (e instanceof ApiError && e.status === 401) onUnauthorized();
          else setError(e instanceof ApiError ? e.message : '불러오지 못했어요.');
        });
    },
    [token, onUnauthorized],
  );

  useEffect(() => {
    load(month);
  }, [load, month]);

  const rate = current?.eat_rate;
  const prevRate = previous?.eat_rate;
  const diff = rate != null && prevRate != null ? Math.round((rate - prevRate) * 100) : null;

  return (
    <View style={styles.screen}>
      <View style={[styles.topBar, frame(WIDTH.reading, wide, tablet)]}>
        <Pressable accessibilityRole="button" onPress={onClose} hitSlop={12} style={styles.closeButton}>
          <Text style={styles.close}>닫기</Text>
        </Pressable>
        <Text style={styles.title}>냉장고 성적표</Text>
        <View style={{ width: 56 }} />
      </View>
      {!current ? (
        error ? <Text style={styles.error}>{error}</Text> : <ActivityIndicator style={{ marginTop: space.xl }} color={colors.primary} />
      ) : (
        <ScrollView contentContainerStyle={[styles.content, frame(WIDTH.reading, wide, tablet)]}>
          <View style={styles.monthRow}>
            <Pressable accessibilityRole="button" accessibilityLabel="지난달" onPress={() => setMonth(shiftMonth(current.month, -1))} hitSlop={12}>
              <Text style={styles.arrow}>‹</Text>
            </Pressable>
            <Text style={styles.month}>{current.month.slice(0, 4)}년 {monthLabel(current.month)}</Text>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="다음 달"
              disabled={current.month === thisMonth}
              onPress={() => setMonth(shiftMonth(current.month, 1))}
              hitSlop={12}
            >
              <Text style={[styles.arrow, current.month === thisMonth && { opacity: 0.25 }]}>›</Text>
            </Pressable>
          </View>

          <View style={[styles.card, styles.report]}>
            {/* 성적표 종이: 윗단 제목 줄 + 도장 */}
            <View style={styles.reportHead}>
              <Text style={styles.reportTitle}>{monthLabel(current.month)} 냉장고 성적</Text>
              <Text style={styles.cardLabel}>다 먹은 비율</Text>
            </View>
            {rate == null ? (
              <Text style={styles.empty}>
                {current.partial > 0
                  ? `아직 끝낸 기록(다 먹음·버림·기한 지남)이 없어 비율을 계산하지 않아요. 일부 먹음 ${current.partial}건은 아직 끝나지 않은 기록이에요.`
                  : '아직 기록이 없어요. 다 먹음·버림을 누르면 여기에 쌓여요.'}
              </Text>
            ) : (
              <>
                <View style={styles.stamp}>
                  <Text style={styles.big}>{Math.round(rate * 100)}%</Text>
                </View>
                {/* QA-01: 계산 기준을 화면에서 바로(식품 양이 아니라 기록 건수, 일부 먹음·되돌린 기록 제외) */}
                <Text style={styles.sub}>
                  끝낸 기록 중 다 먹은 비율: 다 먹음 {current.eaten}건 ÷ (다 먹음 {current.eaten} + 버림 {current.discarded} + 기한 지남 {current.expired})건.
                  {current.partial > 0 ? ` 일부 먹음 ${current.partial}건은 아직 끝나지 않은 기록이라 빼요.` : ''} 식품 양이 아니라 이번 달 기록 건수 기준이에요.
                </Text>
                {diff !== null && (
                  <Text style={styles.sub}>
                    {monthLabel(previous!.month)}보다 {diff === 0 ? '그대로예요' : `${Math.abs(diff)}%p ${diff > 0 ? '올랐어요' : '내려갔어요'}`}
                  </Text>
                )}
              </>
            )}
            <View style={styles.counts}>
              <Count label="다 먹음" n={current.eaten} />
              <Count label="버림" n={current.discarded} />
              <Count label="기한 지남" n={current.expired} />
              <Count label="일부 먹음" n={current.partial} />
            </View>
          </View>

          <View style={styles.card}>
            <Text style={styles.cardLabel}>앱 덕분에 먹은 음식</Text>
            <Text style={styles.line}>'오늘 먼저 먹을 것'에서 다 먹음 {current.via_eat_first}개</Text>
            <Text style={styles.line}>'이 요리 했어요'로 다 먹음 {current.via_recipe}개</Text>
          </View>

          {current.discarded + current.expired > 0 && (
            <View style={styles.card}>
              <Text style={styles.cardLabel}>버린 음식</Text>
              {current.waste_value_low !== null && current.waste_value_high !== null && (
                <Text style={styles.line}>
                  참가격 기준 추정 약 {current.waste_value_low === current.waste_value_high
                    ? `${won(current.waste_value_low)}원`
                    : `${won(current.waste_value_low)}~${won(current.waste_value_high)}원`}
                  {current.waste_unpriced > 0 ? ` + 가격 모르는 음식 ${current.waste_unpriced}개` : ''}
                </Text>
              )}
              <Text style={styles.line}>
                자주 버린 음식: {current.wasted_top.map((w) => `${w.name} ${w.count}번`).join(', ')}
              </Text>
            </View>
          )}
        </ScrollView>
      )}
    </View>
  );
}

function Count({ label, n }: { label: string; n: number }) {
  return (
    <View style={styles.count}>
      <Text style={styles.countN}>{n}</Text>
      <Text style={styles.countLabel}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  topBar: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingHorizontal: space.lg,
    paddingTop: space.xl + space.md,
    paddingBottom: space.md,
  },
  closeButton: { ...pillBase, minHeight: 38, paddingHorizontal: space.md },
  close: { fontSize: 14, fontWeight: '700', color: colors.text },
  title: { fontSize: 20, fontWeight: '800', color: colors.text, letterSpacing: -0.3 },
  content: { paddingHorizontal: space.lg, gap: space.md, paddingBottom: space.xl, maxWidth: 560, width: '100%', alignSelf: 'center' },
  monthRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: space.lg },
  arrow: { fontSize: 24, lineHeight: 26, color: colors.text, width: 40, height: 40, textAlign: 'center', textAlignVertical: 'center', paddingTop: 5, borderRadius: 20, overflow: 'hidden', backgroundColor: colors.surface, ...ink },
  month: { fontSize: 19, fontWeight: '800', color: colors.text, fontVariant: ['tabular-nums'] },
  card: { ...paper, padding: space.lg, gap: space.sm },
  report: { paddingTop: 0, overflow: 'hidden', backgroundColor: colors.diaryBg },
  reportHead: {
    marginHorizontal: -space.lg,
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
    marginBottom: space.sm,
    backgroundColor: colors.soft,
    borderBottomWidth: stroke.thin,
    borderBottomColor: colors.outline,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  reportTitle: { fontSize: 15, fontWeight: '800', color: colors.text },
  // 도장: 빨간 인주가 아니라 숲녹색 둥근 도장 (점수는 칭찬도 꾸중도 아닌 기록)
  stamp: {
    alignSelf: 'center',
    width: 128,
    height: 128,
    borderRadius: 64,
    borderWidth: 4,
    borderColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
    transform: [{ rotate: '-8deg' }],
    marginVertical: space.sm,
  },
  cardLabel: { fontSize: 14, fontWeight: '700', color: colors.sub },
  big: { fontSize: 34, fontWeight: '800', color: colors.primary, fontVariant: ['tabular-nums'] },
  sub: { fontSize: 14, color: colors.text },
  empty: { fontSize: 14, color: colors.sub, lineHeight: 20 },
  counts: { flexDirection: 'row', justifyContent: 'space-between', marginTop: space.sm, borderRadius: radius.md, overflow: 'hidden', ...ink },
  count: { alignItems: 'center', flex: 1, paddingVertical: space.sm, borderRightWidth: 1, borderRightColor: colors.line, backgroundColor: colors.surface },
  countN: { fontSize: 20, fontWeight: '700', color: colors.text, fontVariant: ['tabular-nums'] },
  countLabel: { fontSize: 12, color: colors.sub },
  line: { fontSize: 14, color: colors.text, lineHeight: 20 },
  note: { fontSize: 12, color: colors.sub },
  error: { color: colors.danger, fontSize: 14, padding: space.lg },
});
