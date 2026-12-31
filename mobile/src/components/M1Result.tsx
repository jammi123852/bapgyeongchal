// M1 결과: 증상 시작 시각 기준으로 공식 잠복기·증상·식품군과 따로 비교한 '확인해 볼 식사 기록' (진단 아님).
// - 위험 신호는 식사 분석과 상관없이 맨 위에 먼저 보여 준다.
// - 근거 상태는 색으로 위험도를 나타내지 않는다(모두 같은 중립 칩). 확률·점수·백분율 없음.
// - 자세한 근거·출처는 펼쳐서 본다. 공유는 사용자가 누를 때만.
import { useState } from 'react';
import { Linking, Pressable, Share, StyleSheet, Text, View } from 'react-native';

import type { M1Meal, M1Result as Result, M1Sources, SymptomType, TimelineItem } from '../api';
import { formatMonthDayTime } from '../dates';
import { colors, font, ink, pillBase, radius, space, stroke } from '../theme';
import { Basis } from '../components/Basis';

const SYMPTOM_KO: Record<string, string> = {
  STOMACH_PAIN: '복통', DIARRHEA: '설사', VOMITING: '구토', NAUSEA: '메스꺼움', FEVER: '발열',
  BLOODY_STOOL: '혈변', BLOATING: '복부팽만', RASH: '두드러기·가려움', HEARTBURN: '속쓰림', OTHER: '기타',
};
const GROUP_KO: Record<string, string> = {
  POULTRY: '가금류', EGG: '계란', MEAT: '육류', SEAFOOD: '어패류', RICE_GRAIN: '쌀·곡류',
  VEGETABLE_FRUIT: '채소·과일', DAIRY: '유제품', BEAN_TOFU: '두부', PREPARED_MIXED: '복합조리식품', WATER: '물',
};
const TIME_KO = { WITHIN: '알려진 잠복기 안', PARTIAL: '일부 시간만 겹침', OUTSIDE: '겹치지 않음', TIME_UNKNOWN: '시간 정보 부족' };
const SYM_KO = { MATCH: '기록한 증상과 맞음', PARTIAL: '일부 증상만 맞음', DIFFERENT: '기록한 증상과 다름', INSUFFICIENT: '비교할 증상 정보 부족' };
const FOOD_KO = { MATCH: '관련 식품군', NO_MATCH: '관련 식품군 아님', UNKNOWN: '식품군 미확인', NOT_SPECIFIED: '공식 자료에 식품군 없음' };
const KIND_KO = { fridge_eaten: '냉장고 재료(누른 시각)', fridge_recipe: '요리에 사용(조리 기록)', meal: '먹은 것 기록' };

const at = (iso: string) => formatMonthDayTime(iso);
const hours = (h: number | null) => (h === null ? '?' : h >= 48 ? `${Math.round(h / 24)}일` : `${Math.round(h)}시간`);
function elapsed(m: M1Meal): string {
  if (m.elapsed_lo_h === null || m.elapsed_hi_h === null) return '증상 시작 시각을 몰라 경과 시간 없음';
  if (Math.round(m.elapsed_lo_h) === Math.round(m.elapsed_hi_h)) return `증상 시작 ${hours(m.elapsed_lo_h)} 전`;
  return `증상 시작 ${hours(m.elapsed_lo_h)}~${hours(m.elapsed_hi_h)} 전`;
}

function MealRow({ meal }: { meal: M1Meal }) {
  const [open, setOpen] = useState(false);
  return (
    <View style={styles.meal}>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel={`${meal.name}, ${elapsed(meal)}, ${meal.state_label}. 근거 ${open ? '접기' : '펼치기'}`}
        onPress={() => setOpen(!open)}
        style={styles.mealHead}
      >
        <View style={{ flex: 1, gap: 2 }}>
          <Text style={styles.mealName}>{meal.name}</Text>
          <Text style={styles.meta}>
            {at(meal.at)} · {elapsed(meal)} · {KIND_KO[meal.kind]}
          </Text>
        </View>
        <Text style={styles.chevron}>{open ? '접기' : '근거'}</Text>
      </Pressable>
      <Text style={styles.state}>{meal.state_label}</Text>
      {open && (
        <View style={styles.detail}>
          {meal.causes.length === 0 ? (
            <Text style={styles.body}>시간이 겹치는 원인이 없어요.</Text>
          ) : (
            meal.causes.map((c) => (
              <View key={c.cause_id} style={styles.cause}>
                <Text style={styles.causeName}>{c.name}</Text>
                <Text style={styles.body}>
                  알려진 잠복기 {hours(c.range_min_h)}~{hours(c.range_max_h)} · {TIME_KO[c.time]}
                  {c.typical === true ? ' (흔한 범위와도 겹침)' : ''}
                </Text>
                <Text style={styles.body}>
                  {SYM_KO[c.symptom]}
                  {c.symptom_matched.length ? `: ${c.symptom_matched.map((s) => SYMPTOM_KO[s] ?? s).join('·')}` : ''}
                  {c.symptom_absent_main.length
                    ? ` · 없다고 기록한 주요 증상: ${c.symptom_absent_main.map((s) => SYMPTOM_KO[s] ?? s).join('·')}`
                    : ''}
                </Text>
                <Text style={styles.body}>
                  {FOOD_KO[c.food]}
                  {c.food_matched.length ? `: ${c.food_matched.map((g) => GROUP_KO[g] ?? g).join('·')}` : ''}
                </Text>
              </View>
            ))
          )}
          {meal.outside_count > 0 && <Text style={styles.body}>잠복기가 겹치지 않는 원인 {meal.outside_count}개는 생략했어요.</Text>}
          {meal.groups.length > 0 && (
            <Text style={styles.body}>이 기록의 식품군: {meal.groups.map((g) => GROUP_KO[g] ?? g).join('·')}</Text>
          )}
          {meal.repeat_eaten > 0 && (
            <Text style={styles.body}>
              이 음식을 전에 {meal.repeat_eaten}번 먹었고, 그 뒤 3일 안에 불편감을 기록한 적은 {meal.repeat_followed}번이에요.
            </Text>
          )}
          {meal.duplicates > 0 && <Text style={styles.body}>같은 기록 {meal.duplicates}건은 하나로 묶었어요.</Text>}
          {meal.unknowns.map((u) => (
            <Text key={u} style={styles.unknown}>
              확인 안 된 것: {u}
            </Text>
          ))}
        </View>
      )}
    </View>
  );
}

interface Props {
  result: Result;
  timeline: TimelineItem[];
  sources: M1Sources | null;
  onLoadSources: () => void;
  hideRedFlags?: boolean; // M1.1 패널이 위에서 이미 보여 줄 때
}

export function M1Result({ result, timeline, sources, onLoadSources, hideRedFlags }: Props) {
  const [showTimeline, setShowTimeline] = useState(false);
  const [showLimits, setShowLimits] = useState(false);
  const onset =
    result.onset_earliest && result.onset_latest
      ? result.onset_earliest === result.onset_latest
        ? at(result.onset_latest)
        : `${at(result.onset_earliest)}~${at(result.onset_latest)}`
      : '모름';

  async function share() {
    const lines = [
      `증상 시작: ${onset}`,
      `증상: ${result.symptom.symptoms.map((s: SymptomType) => SYMPTOM_KO[s] ?? s).join(', ')} (강도 ${result.symptom.severity}/${result.symptom.severity_scale ?? 3})`,
      ...(result.symptom.absent_symptoms?.length
        ? [`없었던 증상: ${result.symptom.absent_symptoms.map((s) => SYMPTOM_KO[s] ?? s).join(', ')}`]
        : []),
      '최근 식사 기록:',
      ...result.meals.map((m) => `- ${at(m.at)} ${m.name} (${elapsed(m)}, ${KIND_KO[m.kind]})`),
      '이 요약은 본인 식사·증상 기록 정리이며 진단이 아닙니다.',
    ];
    await Share.share({ message: lines.join('\n') });
  }

  return (
    <View style={{ gap: space.md }}>
      {!hideRedFlags && result.red_flags.length > 0 && (
        <View style={styles.flag} accessibilityRole="alert">
          <Text style={styles.flagTitle}>진료가 필요한 신호를 기록했어요</Text>
          {result.red_flags.map((f) => (
            <Text key={f} style={styles.flagText}>
              • {f}
            </Text>
          ))}
          <Text style={styles.flagText}>식사 기록 확인보다 의료기관 상담을 먼저 받아 보세요.</Text>
        </View>
      )}

      <View style={styles.card}>
        <Text style={styles.title}>확인해 볼 식사 기록</Text>
        <Text style={styles.body}>증상 시작 {onset} 기준 {Math.round(result.window_hours / 24)}일 전까지 비교</Text>
        <Basis items={['순서는 근거 종류로 정리한 것이고 확률이 아니에요.']} />
        {result.meals.length === 0 ? (
          <Text style={styles.body}>기록한 식사가 없어요. 밖에서 먹은 건 '먹은 것'에 적어 주세요.</Text>
        ) : (
          result.meals.map((m) => <MealRow key={m.record_id} meal={m} />)
        )}
        {result.after_onset.length > 0 && (
          <Text style={styles.body}>
            증상이 시작된 뒤에 먹은 기록은 비교에서 뺐어요: {result.after_onset.map((a) => a.name).join(', ')}
          </Text>
        )}
        {result.out_of_window > 0 && (
          <Text style={styles.body}>
            {Math.round(result.window_hours / 24)}일보다 전의 식사 기록 {result.out_of_window}건은 보지 않았어요.
          </Text>
        )}
        {result.non_food_notes.map((n) => (
          <Text key={n} style={styles.note}>
            {n}
          </Text>
        ))}
      </View>

      <View style={styles.card}>
        <Pressable
          accessibilityRole="button"
          accessibilityState={{ expanded: showTimeline }}
          onPress={() => setShowTimeline(!showTimeline)}
          style={styles.toggle}
        >
          <Text style={styles.title}>식사·증상 타임라인</Text>
          <Text style={styles.chevron}>{showTimeline ? '접기' : '펼치기'}</Text>
        </Pressable>
        {showTimeline &&
          timeline.map((t, i) => (
            <View key={`${t.at}-${i}`} style={styles.tlRow}>
              <Text style={styles.tlTime}>{at(t.at)}</Text>
              <View style={[styles.tlDot, t.kind === 'symptom' && styles.tlDotSymptom]} />
              <Text style={[styles.body, { flex: 1 }]}>
                {t.kind === 'symptom' ? '증상 ' : ''}
                {t.label} · {t.detail}
              </Text>
            </View>
          ))}
      </View>

      <View style={styles.care}>
        <Text style={styles.causeName}>이럴 땐 식사 기록과 상관없이 바로 진료를 받아 보세요</Text>
        {result.seek_care.map((s) => (
          <Text key={s} style={styles.body}>
            • {s}
          </Text>
        ))}
        <Text style={styles.body}>출처: {result.seek_care_source}</Text>
      </View>

      <View style={styles.card}>
        <Pressable
          accessibilityRole="button"
          accessibilityState={{ expanded: showLimits }}
          onPress={() => {
            if (!showLimits && !sources) onLoadSources();
            setShowLimits(!showLimits);
          }}
          style={styles.toggle}
        >
          <Text style={styles.title}>분석의 한계와 공식 출처</Text>
          <Text style={styles.chevron}>{showLimits ? '접기' : '펼치기'}</Text>
        </Pressable>
        {showLimits && (
          <View style={{ gap: space.sm }}>
            {result.limits.map((l) => (
              <Text key={l} style={styles.body}>
                • {l}
              </Text>
            ))}
            {sources && (
              <>
                <Text style={styles.body}>{sources.rule_note}</Text>
                {sources.sources.map((s) => (
                  <Pressable key={s.id} accessibilityRole="link" onPress={() => Linking.openURL(s.url)}>
                    <Text style={styles.link}>
                      {s.publisher} — {s.title}
                      {s.published ? ` (${s.published})` : ''}
                    </Text>
                  </Pressable>
                ))}
                <Text style={styles.causeName}>분석에 넣지 않은 원인</Text>
                {sources.out_of_scope.map((o) => (
                  <Text key={o} style={styles.body}>
                    • {o}
                  </Text>
                ))}
              </>
            )}
          </View>
        )}
      </View>

      <Pressable accessibilityRole="button" onPress={share} style={styles.share}>
        <Text style={styles.shareText}>내 식사·증상 기록 요약 공유</Text>
      </Pressable>
      <Basis items={[result.notice]} />
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: radius.md, padding: space.md, gap: space.sm, ...ink },
  title: { fontSize: font.base, fontWeight: '800', color: colors.text },
  body: { fontSize: font.sm, color: colors.text, lineHeight: 21 },
  note: { fontSize: font.sm, color: colors.text, lineHeight: 21, backgroundColor: colors.soft, padding: space.sm, borderRadius: radius.sm },
  meal: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.sm, gap: space.xs },
  mealHead: { flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 44 },
  mealName: { fontSize: font.base, fontWeight: '700', color: colors.text },
  meta: { fontSize: font.sm, color: colors.sub },
  chevron: { fontSize: font.sm, fontWeight: '700', color: colors.primary },
  state: {
    alignSelf: 'flex-start',
    fontSize: font.sm,
    fontWeight: '600',
    color: colors.text,
    backgroundColor: colors.interior,
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: radius.pill,
    paddingHorizontal: space.sm,
    paddingVertical: 2,
    overflow: 'hidden',
  },
  detail: { gap: space.sm, paddingTop: space.xs },
  cause: { gap: 2, paddingLeft: space.sm, borderLeftWidth: stroke.thin, borderLeftColor: colors.line },
  causeName: { fontSize: font.sm, fontWeight: '800', color: colors.text },
  unknown: { fontSize: font.sm, color: colors.text, lineHeight: 21 },
  flag: { backgroundColor: colors.warnSoft, borderRadius: radius.md, padding: space.md, gap: space.xs, borderWidth: stroke.thin, borderColor: colors.warn },
  flagTitle: { fontSize: font.base, fontWeight: '800', color: colors.warn },
  flagText: { fontSize: font.sm, color: colors.warn, lineHeight: 21, fontWeight: '600' },
  care: { backgroundColor: colors.surface, borderRadius: radius.md, padding: space.md, gap: space.xs, ...ink },
  toggle: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', minHeight: 44 },
  tlRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  tlTime: { width: 96, fontSize: font.sm, color: colors.sub, fontVariant: ['tabular-nums'] },
  tlDot: { width: 10, height: 10, borderRadius: 5, backgroundColor: colors.line },
  tlDotSymptom: { backgroundColor: colors.text },
  link: { fontSize: font.sm, color: colors.primary, textDecorationLine: 'underline', lineHeight: 21 },
  share: { ...pillBase, alignSelf: 'stretch' },
  shareText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
});
