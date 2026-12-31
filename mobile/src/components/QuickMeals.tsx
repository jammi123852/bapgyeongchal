// '먹은 것' 화면 위쪽(M1.3): 보관 중인 남은 음식 · 한 문장으로 여러 식사 기록 · 최근 음식 다시 고르기.
// - 남은 음식을 먹어도 생재료는 다시 줄지 않는다(처음 요리할 때 한 번만).
// - 한 문장 기록은 규칙으로 만든 '초안'이다. 사용자가 확인·수정한 뒤에만 저장한다. 말하지 않은 음식·시각은 만들지 않는다.
import { useCallback, useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { ApiError, Leftover, MealDraft, MealInput, StorageReview, api, newRequestKey } from '../api';
import { formatMonthDayTime } from '../dates';
import { colors, font, ink, pillBase, pillOn, radius, space } from '../theme';
import { MealWhenPicker, WhenValue, toWhen } from './WhenPicker';
import { LeftoverStorage } from './StoragePanels';
import { Basis } from '../components/Basis';

function Pill({ label, on, onPress, disabled, danger }: { label: string; on?: boolean; onPress: () => void; disabled?: boolean; danger?: boolean }) {
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ selected: !!on, disabled: !!disabled }} disabled={disabled}
      onPress={onPress} style={[styles.pill, on && pillOn, danger && { borderColor: colors.danger, borderWidth: 2 }, disabled && { opacity: 0.5 }]}>
      <Text style={[styles.pillText, on && { color: colors.primaryText }, danger && { color: colors.danger }]}>{label}</Text>
    </Pressable>
  );
}

const STORE_LABEL: Record<string, string> = { FRIDGE: '냉장 보관했어요', FREEZER: '냉동 보관했어요', ROOM: '실온에 뒀어요' };
const REVIEW_TONE: Record<string, string> = { COMPARABLE: '비교 가능', OUTSIDE: '권고와 차이 있음', INSUFFICIENT: '정보 부족', UNKNOWN_STORAGE: '보관 상태 모름', NOT_APPLICABLE: '해당 없음' };

// M1.4: 보관 이력(시간순) + 공식 권고와 비교(안전·원인 판정 아님)
function ReviewView({ r }: { r: StorageReview }) {
  return (
    <View style={{ gap: space.xs }} accessibilityLabel="보관 이력">
      <Text style={styles.sub}>보관 이력 · {r.label}</Text>
      {r.timeline.map((t, i) => <Text key={i} style={styles.meta}>{t}</Text>)}
      {r.checks.map((c, i) => <Text key={`c${i}`} style={styles.note}>{c.text}</Text>)}
      {r.missing.length > 0 && <Text style={styles.meta}>모르는 것: {r.missing.join(', ')}</Text>}
      <Basis items={[r.notice]} />
      {[...new Map(r.sources.map((s) => [s.url, s])).values()].map((s) => (
        <Text key={s.url} style={styles.meta}>출처: {s.org} 「{s.title}」 {s.date}</Text>
      ))}
    </View>
  );
}

function LeftoverCard({ lo, token, onChanged }: { lo: Leftover; token: string; onChanged: (msg: string) => void }) {
  const [open, setOpen] = useState<null | 'EAT' | 'EAT_PARTIAL' | 'FRIDGE' | 'FREEZER' | 'ROOM' | 'RESTORE'>(null);
  const [review, setReview] = useState<StorageReview | null>(null);
  const [more, setMore] = useState(false); // QA-01: 자주 쓰는 행동만 먼저, 나머지(보관 옮김·기타·버림)는 펼쳐서
  const [reqKey, setReqKey] = useState<string>(newRequestKey());
  const [when, setWhen] = useState<WhenValue | null>({ precision: 'NOW', label: '방금' });
  const [reheated, setReheated] = useState<string | undefined>();
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function send(event: string, extra: Record<string, unknown> = {}) {
    if (busy) return;
    setBusy(true);
    setErr(null);
    try {
      await api.leftoverEvent(token, lo.id, { event, ...extra }, reqKey);
      const st = (extra.storage as string | undefined) ?? '';
      const msg = { EAT: '다 먹은 기록을 남겼어요', EAT_PARTIAL: '일부 먹은 기록을 남겼어요(보관 목록에 그대로 있어요)',
        STORE: st === 'FREEZER' ? '냉동 보관을 기록했어요' : st === 'ROOM' ? '실온에 둔 것을 기록했어요' : st === 'FRIDGE' ? '냉장 보관을 기록했어요' : '다시 보관했어요',
        DISCARD: '버렸다고 남겼어요', OTHERS_ATE: '다른 사람이 먹었다고 남겼어요' }[event] ?? '기록했어요';
      setOpen(null);
      setReqKey(newRequestKey()); // 성공한 뒤에만 새 키(실패 뒤 다시 누르면 같은 키 → 한 번만 저장)
      onChanged(`${lo.name}: ${msg}`);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : '저장하지 못했어요. 다시 눌러 주세요.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <View style={styles.lo}>
      <Text style={styles.loName}>남은 {lo.name}</Text>
      <Text style={styles.meta}>
        {formatMonthDayTime(lo.cooked_at)} 조리 · {lo.storage_label}{lo.amount_label ? ` · ${lo.amount_label}` : ''}
        {lo.eaten_count ? ` · 다시 먹은 기록 ${lo.eaten_count}번` : ''}
      </Text>
      {open && open !== 'EAT' && open !== 'EAT_PARTIAL' ? (
        <View style={{ gap: space.sm }}>
          <Text style={styles.sub}>{open === 'RESTORE' ? '다시 보관한' : STORE_LABEL[open].replace('했어요', '한').replace('뒀어요', '둔')} 때가 언제예요?</Text>
          <Text style={styles.meta}>지금 했다면 '방금' 그대로 두세요.</Text>
          <MealWhenPicker value={when} onChange={setWhen} />
          <View style={styles.row}>
            <Pill label={busy ? '저장 중…' : '저장'} disabled={busy}
              onPress={() => send('STORE', { storage: open === 'RESTORE' ? (lo.storage ?? 'UNKNOWN') : open, when: toWhen(when) })} />
            <Pill label="취소" onPress={() => setOpen(null)} />
          </View>
        </View>
      ) : open ? (
        <View style={{ gap: space.sm }}>
          <Text style={styles.sub}>언제 드셨어요?</Text>
          <MealWhenPicker value={when} onChange={setWhen} />
          <Text style={styles.sub}>데워 드셨어요? (선택)</Text>
          <View style={styles.row}>
            {[['YES', '데워 먹었어요'], ['NO', '데우지 않았어요'], ['DK', '모르겠어요']].map(([v, l]) => (
              <Pill key={v} label={l} on={reheated === v} onPress={() => setReheated(reheated === v ? undefined : v)} />
            ))}
          </View>
          <View style={styles.row}>
            <Pill label={busy ? '저장 중…' : '저장'} disabled={busy} onPress={() => send(open, { when: toWhen(when), ...(reheated ? { reheated } : {}) })} />
            <Pill label="취소" onPress={() => setOpen(null)} />
          </View>
        </View>
      ) : (
        <View style={{ gap: space.sm }}>
          {/* QA-01: 자주 쓰는 행동 먼저(다시 먹음·보관 상태 확인). 기능은 그대로, 나머지는 '보관 옮김·기타'를 펼쳐서 */}
          <View style={styles.row}>
            <Pill label="먹었어요" onPress={() => setOpen('EAT')} />
            <Pill label="일부 먹었어요" onPress={() => setOpen('EAT_PARTIAL')} />
            <Pill label={review ? '보관 상태 닫기' : '보관 상태 보기'} onPress={async () => {
              if (review) return setReview(null);
              try { setReview((await api.leftoverReview(token, lo.id)).overall); } catch { setErr('보관 이력을 불러오지 못했어요.'); }
            }} />
            <Pill label={more ? '보관 옮김·기타 ▲' : '보관 옮김·기타 ▼'} on={more} onPress={() => setMore(!more)} />
          </View>
          {more && (
            <View style={styles.row}>
              <Pill label="다시 보관했어요" onPress={() => { setWhen({ precision: 'NOW', label: '방금' }); setOpen('RESTORE'); }} />
              {(['FRIDGE', 'FREEZER', 'ROOM'] as const).filter((k) => k !== lo.storage).map((k) => (
                <Pill key={k} label={STORE_LABEL[k]} onPress={() => { setWhen({ precision: 'NOW', label: '방금' }); setOpen(k); }} />
              ))}
              <Pill label="다른 사람이 먹었어요" onPress={() => send('OTHERS_ATE')} />
              <Pill label="버렸어요" danger onPress={() => send('DISCARD')} />
            </View>
          )}
        </View>
      )}
      {review && <ReviewView r={review} />}
      {review && <LeftoverStorage token={token} leftoverId={lo.id} />}
      {err && <Text style={styles.err}>{err}</Text>}
    </View>
  );
}

type Row = MealDraft & { keep: boolean; link: string | null; when: WhenValue | null };

function draftWhen(d: MealDraft): WhenValue | null {
  const label = [d.day_label, d.slot].filter(Boolean).join(' ') || '시각 모름';
  if (d.precision === 'RANGE' && d.earliest && d.latest) return { precision: 'RANGE', earliest: d.earliest, latest: d.latest, label };
  if (d.precision === 'EXACT' && d.earliest) return { precision: 'EXACT', at: d.earliest, label };
  if (d.precision === 'DATE' && d.day) return { precision: 'DATE', date: d.day, label: `${d.day_label ?? d.day}(시각 모름)` };
  return { precision: 'UNKNOWN', label: '시각 모름' };
}

function toMeal(r: Row): MealInput {
  const w = r.when;
  const base = { name: r.name.trim(), origin: r.origin ?? undefined } as MealInput;
  if (!w || w.precision === 'UNKNOWN') return { ...base, precision: 'UNKNOWN' };
  if (w.precision === 'NOW') return { ...base, precision: 'EXACT', eaten_at: new Date().toISOString() };
  if (w.precision === 'EXACT') return { ...base, precision: 'EXACT', eaten_at: w.at };
  if (w.precision === 'RANGE') return { ...base, precision: 'RANGE', earliest: w.earliest, latest: w.latest };
  return { ...base, precision: 'DATE', date: w.date };
}

export function QuickMeals({ token, onSaved }: { token: string; onSaved: (msg: string) => void }) {
  const [leftovers, setLeftovers] = useState<Leftover[]>([]);
  const [recent, setRecent] = useState<string[]>([]);
  const [text, setText] = useState('');
  const [rows, setRows] = useState<Row[] | null>(null);
  const [unparsed, setUnparsed] = useState<string[]>([]);
  const [editing, setEditing] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [saveKey, setSaveKey] = useState<string>(newRequestKey());

  const load = useCallback(() => {
    api.leftovers(token).then(setLeftovers).catch(() => setLeftovers([]));
    api.recentFoods(token).then((r) => setRecent([...new Set([...r.frequent, ...r.recent])].slice(0, 8))).catch(() => setRecent([]));
  }, [token]);
  useEffect(load, [load]);

  async function parse() {
    if (!text.trim()) return setErr('먹은 음식을 한 문장으로 적어 주세요. 예: 어제 점심 돈까스, 저녁 치킨');
    setErr(null);
    setBusy(true);
    try {
      const r = await api.parseMeals(token, text.trim());
      // M1.4: '먹음'으로 이해한 초안만 기본 저장 대상. 안 먹음·먹을 예정·불확실은 보여 주되 저장에서 빼 둔다.
      setRows(r.drafts.map((d) => ({ ...d, keep: (d.status ?? 'EATEN') === 'EATEN', link: null, when: draftWhen(d) })));
      setUnparsed(r.held?.length ? r.held.map((h) => `${h.text} (${h.reason})`) : r.unparsed);
      setSaveKey(newRequestKey());
      if (r.drafts.length === 0) setErr('음식을 찾지 못했어요. 아래 직접 입력을 써 주세요.');
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : '해석하지 못했어요.');
    } finally {
      setBusy(false);
    }
  }

  async function saveAll() {
    if (!rows) return;
    const keep = rows.filter((r) => r.keep && r.name.trim());
    if (keep.length === 0) return setErr('저장할 식사를 하나 이상 남겨 주세요.');
    if (busy) return;
    setBusy(true);
    setErr(null);
    try {
      // M1.4: 저장 요청마다 같은 키(saveKey:n)를 쓴다 — 두 번 누르거나 네트워크 실패 뒤 다시 눌러도 한 번만 저장
      const plain = keep.filter((r) => !r.link);
      if (plain.length) await api.addMeals(token, plain.map(toMeal), false, 'GENERAL', `${saveKey}:meals`);
      for (const [i, r] of keep.filter((x) => x.link).entries()) {
        const [kind, id] = r.link!.split(':');
        const when = toWhen(r.when);
        if (kind === 'leftover') await api.leftoverEvent(token, id, { event: r.partial ? 'EAT_PARTIAL' : 'EAT', when }, `${saveKey}:l${i}`);
        else await api.cookOutcome(token, id, r.partial ? 'PARTIAL' : 'ALL', when, undefined, `${saveKey}:c${i}`);
      }
      setSaveKey(newRequestKey());
      setRows(null);
      setText('');
      load();
      onSaved(`식사 ${keep.length}개를 기록했어요`);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : '저장하지 못했어요. 입력한 내용은 그대로 있어요.');
    } finally {
      setBusy(false);
    }
  }

  const update = (i: number, patch: Partial<Row>) => setRows((rs) => rs && rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  return (
    <View style={{ gap: space.md }}>
      {leftovers.length > 0 && (
        <View style={styles.card}>
          <Text style={styles.title}>보관 중인 남은 음식</Text>
          {leftovers.map((lo) => (
            <LeftoverCard key={lo.id} lo={lo} token={token} onChanged={(m) => { load(); onSaved(m); }} />
          ))}
        </View>
      )}

      <View style={styles.card}>
        <Text style={styles.title}>한 문장으로 기록하기</Text>
        <Text style={styles.meta}>예: 어제 점심에 돈까스 먹고 저녁에는 치킨 먹었어.</Text>
        <TextInput value={text} onChangeText={setText} multiline placeholder="어제 점심에 … 먹었어" accessibilityLabel="한 문장 식사 기록"
          style={[styles.input, { minHeight: 72, textAlignVertical: 'top' }]} />
        <Pill label={busy ? '확인 중…' : '초안 만들기'} disabled={busy} onPress={parse} />
        {recent.length > 0 && !rows && (
          <>
            <Text style={styles.sub}>최근 음식 다시 고르기</Text>
            <View style={styles.row}>
              {recent.map((n) => (
                <Pill key={n} label={n} onPress={() => setRows([{ name: n, day: null, day_label: null, slot: null, precision: 'UNKNOWN', earliest: null, latest: null,
                  origin: null, partial: false, notes: ['이름만 다시 썼어요. 재료·구매분은 이전과 같다고 보지 않아요'], source_text: '', link_candidates: [], keep: true, link: null,
                  when: { precision: 'NOW', label: '방금' } }])} />
              ))}
            </View>
          </>
        )}
        {rows && (
          <View style={{ gap: space.sm }} accessibilityLabel="저장 전 확인">
            <Text style={styles.sub}>저장 전에 확인해 주세요 ({rows.filter((r) => r.keep).length}개)</Text>
            {rows.map((r, i) => (
              <View key={i} style={[styles.draft, !r.keep && { opacity: 0.6 }]}>
                {(r.status ?? 'EATEN') !== 'EATEN' && (
                  <View style={[styles.flag, styles.flagWarn]}>
                    <Text style={styles.flagText}>{r.name} — {r.status === 'UNCERTAIN' ? '먹었는지 확인 필요' : r.status_label}</Text>
                    <Pill label="실제로 먹었어요" onPress={() => update(i, { status: 'EATEN', keep: true })} />
                  </View>
                )}
                {(r.status ?? 'EATEN') === 'EATEN' && (r.needs ?? []).length > 0 && (
                  <View style={styles.flag}>
                    <Text style={styles.flagText}>
                      {(r.needs ?? []).map((n) => ({ YEAR: `${r.day_label ?? '날짜'} — 연도 확인 필요`, DAY: '날짜 확인 필요', AMPM: '오전·오후 확인 필요', TIME: '시각 확인 필요' }[n] ?? n)).join(' · ')}
                    </Text>
                  </View>
                )}
                {(r.status ?? 'EATEN') === 'EATEN' && (r.needs ?? []).length === 0 && r.precision !== 'UNKNOWN' && (
                  <Text style={styles.ok}>확인된 표현 · {[r.day_label, r.slot].filter(Boolean).join(' ')}</Text>
                )}
                <TextInput value={r.name} onChangeText={(t) => update(i, { name: t })} accessibilityLabel={`${i + 1}번째 음식 이름`} style={styles.input} />
                <Text style={styles.meta}>{r.when?.label ?? '시각 모름'}{r.partial ? ' · 일부 먹음' : ''}{r.origin ? ` · ${{ EAT_OUT: '외식', DELIVERY: '배달', SNACK: '간식', LEFTOVER: '남은 음식', HOME: '직접 만든 음식', OTHER: '기타' }[r.origin]}` : ''}</Text>
                {r.notes.map((n) => <Text key={n} style={styles.note}>{n}</Text>)}
                {r.link_candidates.length > 0 && (
                  <View style={styles.row}>
                    {r.link_candidates.map((c) => (
                      <Pill key={c.id} label={`연결: ${c.label}`} on={r.link === `${c.kind}:${c.id}`} onPress={() => update(i, { link: r.link === `${c.kind}:${c.id}` ? null : `${c.kind}:${c.id}` })} />
                    ))}
                    <Pill label="연결하지 않음(새 식사)" on={!r.link} onPress={() => update(i, { link: null })} />
                  </View>
                )}
                <View style={styles.row}>
                  <Pill label={editing === i ? '날짜·때 닫기' : '날짜·때 고치기'} onPress={() => setEditing(editing === i ? null : i)} />
                  <Pill label={r.keep ? '이 초안 빼기' : '다시 넣기'} disabled={!r.keep && (r.status ?? 'EATEN') !== 'EATEN'} onPress={() => update(i, { keep: !r.keep })} />
                </View>
                {editing === i && <MealWhenPicker value={r.when} onChange={(w) => update(i, { when: w })} />}
              </View>
            ))}
            {unparsed.length > 0 && <Text style={styles.note}>해석하지 못한 부분: {unparsed.join(' / ')} — 필요하면 음식을 추가하거나 아래에서 직접 입력해 주세요</Text>}
            <Pill label="+ 식사 추가" onPress={() => setRows((rs) => [...(rs ?? []), { name: '', day: null, day_label: null, slot: null, precision: 'UNKNOWN',
              earliest: null, latest: null, origin: null, partial: false, notes: [], source_text: '', link_candidates: [], keep: true, link: null,
              status: 'EATEN', when: { precision: 'NOW', label: '방금' } }])} />
            <Text style={styles.meta}>같은 이름이어도 자동으로 합치지 않아요.</Text>
            <View style={styles.row}>
              <Pill label={busy ? '저장 중…' : `확인한 ${rows.filter((r) => r.keep && r.name.trim()).length}개 저장`} disabled={busy} onPress={saveAll} />
              <Pill label="전체 취소" onPress={() => setRows(null)} />
            </View>
          </View>
        )}
        {err && <Text style={styles.err}>{err}</Text>}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: radius.md, padding: space.md, gap: space.sm, ...ink },
  title: { fontSize: font.base, fontWeight: '800', color: colors.text },
  sub: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  note: { fontSize: font.sm, color: colors.text, backgroundColor: colors.soft, padding: space.xs, borderRadius: radius.sm },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  pill: { ...pillBase, minHeight: 44, justifyContent: 'center' },
  pillText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  input: { borderWidth: 1, borderColor: colors.line, borderRadius: radius.sm, padding: space.sm, fontSize: font.base, color: colors.text, backgroundColor: colors.surface, minHeight: 44 },
  lo: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.sm, gap: space.xs },
  loName: { fontSize: font.base, fontWeight: '700', color: colors.text },
  draft: { gap: space.xs, borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.sm },
  err: { fontSize: font.sm, color: colors.warn, fontWeight: '700' },
  flag: { backgroundColor: colors.soft, borderRadius: radius.sm, padding: space.xs, gap: space.xs },
  flagWarn: { borderWidth: 1, borderColor: colors.warn },
  flagText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  ok: { fontSize: font.sm, color: colors.sub, fontWeight: '700' },
});
