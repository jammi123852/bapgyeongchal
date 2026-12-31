// FINAL-2 배 아파요 종합 결과: 결론 먼저 → 음식별 결과 카드 → 지금 할 일 → (선택) 질문 하나 → 다른 음식 → 반복 기록.
// 서버 /symptoms/{id}/overview 가 기존 분석(M6.3 원인별 발생 조건 비교·섭취 시점 역추적·M5 반복 노출)을 음식별로 묶은 결과를 그대로 보여 준다.
// 확률·점수·진단 문구를 만들지 않는다. 디자인은 배 아파요 화면의 기존 기록지 카드·알약 버튼을 그대로 쓴다.
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';

import { ApiError, Overview, OverviewMeal, api } from '../api';
import { RecoveryGuide } from './RecoveryGuide';
import { colors, font, pillBase, radius, space, stroke } from '../theme';

const STATUS_TONE: Record<string, string> = { EVIDENCE: colors.warn, SIMILAR: colors.warn, NO_CLEAR: colors.sub, INSUFFICIENT: colors.sub };

function mealTitle(m: { name: string; nth_label?: string | null }) {
  return `${m.name}${m.nth_label ? ` · ${m.nth_label}` : ''}`;
}

function Lines({ title, items, max = 4 }: { title: string; items: string[]; max?: number }) {
  const [all, setAll] = useState(false);
  if (!items.length) return null;
  const shown = all ? items : items.slice(0, max);
  return (
    <View style={{ gap: 2 }}>
      <Text style={styles.sub}>{title}</Text>
      {shown.map((t) => (
        <Text key={t} style={styles.body}>• {t}</Text>
      ))}
      {items.length > max && (
        <Pressable accessibilityRole="button" onPress={() => setAll(!all)} hitSlop={6}>
          <Text style={styles.link}>{all ? '접기' : `${items.length - max}개 더 보기`}</Text>
        </Pressable>
      )}
    </View>
  );
}

function MealCard({ m, changed }: { m: OverviewMeal; changed?: string[] }) {
  return (
    <View style={styles.card} accessibilityLabel={`${mealTitle(m)} 결과`}>
      <View style={styles.headRow}>
        <Text style={styles.mealName}>{mealTitle(m)}</Text>
        <Text style={styles.meta}>{m.intake_label} · {m.kind}</Text>
      </View>
      {/* FINAL-3: 발생 조건이 기록과 맞는 원인과 일부 특징(잠복기·증상·식품군)만 겹치는 원인을 나눠 보여 준다 */}
      {(m.specific ?? []).length > 0 && (
        <View style={styles.kv}>
          <Text style={styles.k}>조건 일치</Text>
          <Text style={styles.v}>{(m.specific ?? []).join(' · ')}{m.hard_to_separate.length ? '  (기록으로는 구분 안 됨)' : ''}</Text>
        </View>
      )}
      {(m.general ?? []).length > 0 && (
        <View style={styles.kv}>
          <Text style={styles.k}>일부 특징</Text>
          <Text style={styles.vLight}>{(m.general ?? []).join(' · ')}{!(m.specific ?? []).length && m.hard_to_separate.length ? '  (기록으로는 구분 안 됨)' : ''}</Text>
        </View>
      )}
      {!m.candidates.length && <Text style={[styles.status, { color: STATUS_TONE[m.status] }]}>{m.status_label}</Text>}
      {(m.recall ?? []).map((r) => (
        <View key={r.product} style={styles.kv}>
          <Text style={styles.k}>회수 공고</Text>
          <Text style={styles.v}>{r.mock ? '[가상] ' : ''}{r.product}{r.reason ? ` — ${r.reason}` : ''}{r.scope_checked ? '' : ' (대상 기간 확인 필요)'}</Text>
        </View>
      ))}
      <Lines title="근거" items={m.confirmed} />
      {/* QA-03: 여러 원인이 함께 설명하는 근거(공통)와 일부 원인만 맞는 근거(차별)를 나눈다. 공통 근거는 어느 원인을 더 높이지 않음 */}
      {(m.shared_evidence ?? []).length > 0 && (
        <Text style={styles.meta}>여러 원인에 공통: {(m.shared_evidence ?? []).join(' · ')}</Text>
      )}
      {(m.distinguishing_evidence ?? []).map((d) => (
        <Text key={d.cause} style={styles.meta}>{d.cause}에 더 잘 맞는 기록: {d.axes.join(' · ')}</Text>
      ))}
      <Lines title="기록에서 확인한 조건" items={m.food_management} max={3} />
      <Lines title="맞지 않는 점" items={m.conflicts} max={2} />
      {m.unknown.length > 0 && <Text style={styles.meta}>모르는 것: {m.unknown.join(', ')}</Text>}
      {changed && changed.length > 0 && (
        <View style={styles.changed} accessibilityLiveRegion="polite">
          <Text style={styles.sub}>답변 후 달라진 점</Text>
          {changed.map((c) => (
            <Text key={c} style={styles.body}>• {c}</Text>
          ))}
        </View>
      )}
    </View>
  );
}

// 답변 전후 같은 식사의 결과 비교 (서버가 다시 계산한 값끼리)
function diff(prev: Overview, next: Overview, key: string): string[] {
  const a = prev.meals.find((m) => m.key === key);
  const b = next.meals.find((m) => m.key === key);
  if (!a || !b) return [];
  const out: string[] = [];
  const an = new Set(a.candidates.map((c) => c.name));
  const bn = new Set(b.candidates.map((c) => c.name));
  for (const n of bn) if (!an.has(n)) out.push(`후보 추가: ${n}`);
  for (const n of an) if (!bn.has(n)) out.push(`후보 제외: ${n}`);
  const as = new Set(a.specific ?? []);
  for (const n of b.specific ?? []) if (!as.has(n) && an.has(n)) out.push(`발생 조건까지 맞게 됨: ${n}`);
  const bs = new Set(b.specific ?? []);
  for (const n of a.specific ?? []) if (!bs.has(n) && bn.has(n)) out.push(`일부 특징만 남음: ${n}`);
  for (const l of b.confirmed) if (!a.confirmed.includes(l)) out.push(`새 근거: ${l}`);
  for (const l of b.conflicts) if (!a.conflicts.includes(l)) out.push(`맞지 않는 점: ${l}`);
  const gone = a.unknown.filter((u) => !b.unknown.includes(u));
  if (gone.length) out.push(`답으로 채운 것: ${gone.join(', ')}`);
  if (a.hard_to_separate.length > b.hard_to_separate.length) out.push('구분 안 되던 후보가 이제 구분돼요.');
  if (a.hard_to_separate.length < b.hard_to_separate.length) out.push('구분 안 되는 후보가 생겼어요.');
  if (!out.length) out.push('이 답으로는 달라진 게 없어요.');
  return out;
}

export function SymptomOverview({ token, symptomId, onAddMeal, refreshKey = 0 }: { token: string; symptomId: string; onAddMeal: () => void; refreshKey?: number }) {
  const [d, setD] = useState<Overview | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [skipped, setSkipped] = useState(false);
  const [changed, setChanged] = useState<{ key: string; lines: string[] } | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [moreQ, setMoreQ] = useState<Overview['question']>(null);
  // QA-03: 기본 결과에는 질문 0개. '추가 정보로 더 자세히 확인하기'를 누르면 음식마다 질문 하나씩, 원하는 것만 답한다
  const [moreQs, setMoreQs] = useState<NonNullable<Overview['questions']> | null>(null);
  const [skippedQ, setSkippedQ] = useState<string[]>([]);

  const load = useCallback(() => {
    setErr(null);
    api.overview(token, symptomId).then(setD).catch((e) => setErr(e instanceof ApiError ? e.message : '결과를 불러오지 못했어요.'));
  }, [token, symptomId]);
  useEffect(() => {
    setD(null);
    setChanged(null);
    setSkipped(false);
    setMoreQ(null);
    setMoreQs(null);
    setSkippedQ([]);
    load();
  }, [load]);
  // QA-01: 먹은 것 화면에서 돌아오면 같은 증상 사건 결과만 다시 계산해 받는다(답한 질문·'답변 후 달라진 점'·펼침 상태는 그대로)
  useEffect(() => {
    if (refreshKey) load();
  }, [refreshKey, load]);

  async function answer(q: NonNullable<Overview['question']>, value: string) {
    if (!d) return;
    setBusy(true);
    try {
      await api.mechanismAnswer(token, symptomId, q.id, value, q.target);
      const next = await api.overview(token, symptomId);
      setChanged({ key: q.target, lines: value === 'DK' ? ['모르겠어요로 남겼어요. 결과는 그대로예요.'] : diff(d, next, q.target) });
      setD(next);
      setMoreQ(null);
      if (moreQs) api.overview(token, symptomId, true).then((x) => setMoreQs(x.questions ?? [])).catch(() => undefined);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : '답을 저장하지 못했어요.');
    } finally {
      setBusy(false);
    }
  }

  if (err) return <Text style={styles.warn}>{err}</Text>;
  if (!d) return <ActivityIndicator color={colors.primary} accessibilityLabel="종합 결과 불러오는 중" />;

  const focus = d.meals.filter((m) => d.summary.focus_keys.includes(m.key));
  const others = d.meals.filter((m) => !d.summary.focus_keys.includes(m.key));
  const q = moreQ ?? (skipped ? null : d.question);
  const s = d.summary;

  return (
    <View style={{ gap: space.md }}>
      {d.demo && <Text style={styles.demo}>가상 기록이에요.</Text>}

      {d.red_flag_first && (
        <View style={[styles.card, styles.flag]} accessibilityRole="alert">
          <Text style={styles.title}>먼저 의료기관 상담이 필요해요</Text>
          {d.red_flags.map((f) => (
            <Text key={f} style={styles.body}>• {f}</Text>
          ))}
          <Text style={styles.body}>{d.seek_care}</Text>
          <Text style={styles.meta}>아래 음식 정리는 상담할 때 참고하세요.</Text>
        </View>
      )}

      {/* QA-03: 위험 신호 판단은 원인 비교와 따로. 기록 항목으로 알 수 없는 신호는 '없음'으로 보지 않고 항상 보여 준다(접지 않음) */}
      {!d.red_flag_first && (d.unverified_red_flags ?? []).length > 0 && (
        <View style={styles.card} accessibilityLabel="진료가 필요한 증상 확인">
          <Text style={styles.sub}>이런 증상이 있으면 아래 결과를 기다리지 말고 진료를 받으세요</Text>
          {(d.unverified_red_flags ?? []).map((f) => (
            <Text key={f} style={styles.body}>• {f}</Text>
          ))}
          <Text style={styles.meta}>기록 항목으로는 확인하지 못한 증상이에요.</Text>
        </View>
      )}

      <View style={styles.card} accessibilityLabel="기록으로 본 결과">
        <Text style={styles.label}>기록으로 본 결과</Text>
        {d.limit_text && s.state !== 'NO_MEALS' ? <Text style={styles.body}>{d.limit_text}</Text> : null}
        {(s.state === 'HAS_FOCUS' || s.state === 'GENERAL_ONLY') && s.top_meal ? (
          <>
            <View style={styles.headRow}>
              <Text style={styles.mealName}>{mealTitle(s.top_meal)}</Text>
              <Text style={styles.meta}>{s.top_meal.intake_label}</Text>
            </View>
            {s.causes.length > 0 && (
              <View style={styles.kv}>
                <Text style={styles.k}>{s.state === 'HAS_FOCUS' ? '조건 일치' : '일부 특징'}</Text>
                <Text style={s.state === 'HAS_FOCUS' ? styles.v : styles.vLight}>{s.causes.join(' · ')}{s.hard_to_separate.length ? '  (기록으로는 구분 안 됨)' : ''}</Text>
              </View>
            )}
            {(s.general ?? []).length > 0 && (
              <View style={styles.kv}>
                <Text style={styles.k}>일부 특징</Text>
                <Text style={styles.vLight}>{(s.general ?? []).join(' · ')}</Text>
              </View>
            )}
            {s.state === 'GENERAL_ONLY' && <Text style={styles.meta}>발생 조건까지 기록과 맞는 원인은 없어요.</Text>}
          </>
        ) : s.state === 'NO_MEALS' ? (
          <>
            <Text style={styles.body}>{d.no_meals_hint}</Text>
            <Pressable accessibilityRole="button" onPress={onAddMeal} style={styles.pill}>
              <Text style={styles.pillText}>기억나는 식사 추가</Text>
            </Pressable>
          </>
        ) : s.state === 'INSUFFICIENT' ? (
          <Text style={styles.body}>먹은 시각 기록이 부족해 비교하지 못했어요.</Text>
        ) : (
          <Text style={styles.body}>기록에서 뚜렷한 근거를 못 찾았어요.</Text>
        )}
      </View>

      {focus.map((m) => (
        <MealCard key={m.key} m={m} changed={changed?.key === m.key ? changed.lines : undefined} />
      ))}
      {changed && !focus.some((m) => m.key === changed.key) && (
        <View style={styles.changed}>
          {changed.lines.map((c) => (
            <Text key={c} style={styles.body}>• {c}</Text>
          ))}
        </View>
      )}

      {(d.actions.length > 0 || d.care.length > 0) && !d.red_flag_first && (
        <View style={styles.card} accessibilityLabel="지금 해야 할 일">
          <Text style={styles.title}>지금 해야 할 일</Text>
          {d.actions.map((a) => (
            <Text key={a.target + a.text} style={styles.body}>• {a.target}: {a.text}</Text>
          ))}
          {d.care.slice(0, 2).map((c) => (
            <Text key={c} style={styles.body}>• {c}</Text>
          ))}
        </View>
      )}

      {/* EXP-RECOVERY-02: 지금 몸 상태와 식사(경과 기록·상태별 식사 안내). 위험 신호가 있으면 이 영역 안에서도 식사보다 먼저 안내 */}
      <RecoveryGuide token={token} symptomId={symptomId} key={`rg-${refreshKey}`} />

      {q && (
        <View style={[styles.card, styles.qCard]} accessibilityLabel="선택 질문">
          <Text style={styles.sub}>선택 질문 · {q.target_name}</Text>
          <Text style={styles.qText}>{q.text}</Text>
          <Text style={styles.meta}>{q.why}</Text>
          <View style={styles.row}>
            {q.options.map(([v, label]) => (
              <Pressable key={v} accessibilityRole="button" disabled={busy} onPress={() => answer(q, v)} style={styles.pill}>
                <Text style={styles.pillText}>{label}</Text>
              </Pressable>
            ))}
            <Pressable accessibilityRole="button" onPress={() => { setSkipped(true); setMoreQ(null); }} style={styles.pill}>
              <Text style={styles.pillText}>건너뛰기</Text>
            </Pressable>
          </View>
        </View>
      )}

      {!q && !d.red_flag_first && moreQs && (
        <View style={{ gap: space.sm }} accessibilityLabel="추가 정보 질문 목록">
          <Text style={styles.sub}>답하고 싶은 질문만 골라 답해 주세요. 답하지 않아도 위 결과는 그대로예요.</Text>
          {moreQs.filter((x) => !skippedQ.includes(`${x.id}|${x.target}`)).length === 0 && (
            <Text style={styles.meta}>지금 기록으로 더 물어볼 질문이 없어요.</Text>
          )}
          {moreQs.filter((x) => !skippedQ.includes(`${x.id}|${x.target}`)).map((x) => (
            <View key={`${x.id}|${x.target}`} style={[styles.card, styles.qCard]} accessibilityLabel="선택 질문">
              <Text style={styles.sub}>선택 질문 · {x.target_name}</Text>
              <Text style={styles.qText}>{x.text}</Text>
              <Text style={styles.meta}>{x.why}</Text>
              <View style={styles.row}>
                {x.options.map(([v, label]) => (
                  <Pressable key={v} accessibilityRole="button" disabled={busy} onPress={() => answer(x, v)} style={styles.pill}>
                    <Text style={styles.pillText}>{label}</Text>
                  </Pressable>
                ))}
                <Pressable accessibilityRole="button" onPress={() => setSkippedQ([...skippedQ, `${x.id}|${x.target}`])} style={styles.pill}>
                  <Text style={styles.pillText}>건너뛰기</Text>
                </Pressable>
              </View>
            </View>
          ))}
        </View>
      )}

      {!q && !d.red_flag_first && !moreQs && d.more_questions_available && (
        <Pressable accessibilityRole="button" disabled={busy} onPress={() => api.overview(token, symptomId, true).then((x) => setMoreQs(x.questions ?? [])).catch(() => undefined)}
          style={styles.pillWide}>
          <Text style={styles.pillText}>추가 정보로 더 자세히 확인하기</Text>
        </Pressable>
      )}

      {others.length > 0 && (
        <View style={styles.card} accessibilityLabel="다른 확인 대상 음식">
          <View style={styles.headRow}>
            <Text style={styles.title}>다른 확인 대상 음식 {others.length}개</Text>
            <Pressable accessibilityRole="button" onPress={() => setShowAll(!showAll)} hitSlop={8}>
              <Text style={styles.link}>{showAll ? '간단히' : '전체 음식 보기'}</Text>
            </Pressable>
          </View>
          {showAll
            ? others.map((m) => <MealCard key={m.key} m={m} changed={changed?.key === m.key ? changed.lines : undefined} />)
            : others.map((m) => (
                <Text key={m.key} style={styles.body}>
                  {mealTitle(m)} · {m.intake_label} — {m.candidates.length ? m.candidates.map((c) => c.name).join(', ') : m.status_label}
                </Text>
              ))}
        </View>
      )}

      {d.repeat && (d.repeat.same_purchase_dishes.length > 0 || d.repeat.persistent || d.repeat.recurrence > 0 || (d.repeat.purchase_compare?.length ?? 0) > 0) && (
        <View style={styles.card} accessibilityLabel="반복 기록">
          <Text style={styles.title}>평소 섭취·반복 기록</Text>
          {d.repeat.same_purchase_dishes.map((t) => (
            <Text key={t} style={styles.body}>• {t}</Text>
          ))}
          {(d.repeat.purchase_compare ?? []).map((l) => (
            <Text key={`${l.name}|${l.dishes.join(',')}`} style={styles.body}>
              • {l.name} 구매분{l.dishes.length ? `(${l.dishes.slice(0, 3).join('·')})` : ''}: 먹은 기록 {l.exposures}번 · 이상 없음 {l.ok} · 불편 {l.uncomfortable} · 확인 안 함 {l.unknown}
            </Text>
          ))}
          {d.repeat.purchase_note ? <Text style={styles.meta}>{d.repeat.purchase_note}</Text> : null}
          {d.repeat.summary.map((t) => (
            <Text key={t} style={styles.meta}>{t}</Text>
          ))}
          <Text style={styles.meta}>{d.repeat.note}</Text>
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.noteBg, borderRadius: radius.md, padding: space.md, borderWidth: stroke.thin, borderColor: colors.outline, gap: space.sm },
  flag: { borderColor: colors.danger, backgroundColor: colors.dangerSoft },
  qCard: { borderColor: colors.primary },
  changed: { backgroundColor: colors.soft, borderRadius: radius.sm, padding: space.sm, gap: 2 },
  demo: { fontSize: font.sm, fontWeight: '700', color: colors.text, backgroundColor: colors.surface, borderRadius: radius.sm, padding: space.sm, borderWidth: 1, borderColor: colors.line },
  headRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline', gap: space.sm, flexWrap: 'wrap' },
  title: { fontSize: 15, fontWeight: '700', color: colors.text },
  label: { fontSize: font.sm, fontWeight: '700', color: colors.sub },
  kv: { flexDirection: 'row', gap: space.md },
  k: { width: 64, fontSize: font.sm, color: colors.sub },
  v: { flex: 1, fontSize: font.sm, color: colors.text, fontWeight: '700', lineHeight: 21 },
  vLight: { flex: 1, fontSize: font.sm, color: colors.text, lineHeight: 21 },
  mealName: { fontSize: font.base + 1, fontWeight: '800', color: colors.text },
  status: { fontSize: font.sm, fontWeight: '700' },
  sub: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  strong: { fontWeight: '800' },
  qText: { fontSize: font.base, fontWeight: '700', color: colors.text, lineHeight: 23 },
  body: { fontSize: font.sm, color: colors.text, lineHeight: 21 },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  link: { fontSize: font.sm, fontWeight: '700', color: colors.primary },
  warn: { fontSize: font.sm, color: colors.danger },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  pill: { ...pillBase, minHeight: 40 },
  pillWide: { ...pillBase, minHeight: 44 },
  pillText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
});
