// 함께 먹은 식사(M2): 배 아파요 상세의 '같이 드신 분이 있나요?' · 먹은 것 화면에서 쓴다. 원할 때만 연다.
// - 내 조리·식사 기록으로 공동 식사를 만들고 1회용 초대 코드를 보낸다. 상대는 자기 앱에서 코드로 참여해 직접 먹은 것을 표시한다.
// - 다른 사람의 건강정보를 대신 입력하지 않는다. 각자 '내 증상 기록 보여 주기'를 켠 경우에만 서로 보인다.
import { useCallback, useEffect, useState } from 'react';
import { Pressable, Share, StyleSheet, Text, TextInput, View } from 'react-native';

import { ApiError, MealRecordCheck, SharedMealDetail, SharedMealRow, api, newRequestKey } from '../api';
import { colors, font, ink, pillBase, pillOn, radius, space } from '../theme';

function Pill({ label, on, onPress, disabled }: { label: string; on?: boolean; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ selected: !!on, disabled: !!disabled }} disabled={disabled} onPress={onPress}
      style={[styles.pill, on && pillOn, disabled && { opacity: 0.5 }]}>
      <Text style={[styles.pillText, on && { color: colors.primaryText }]}>{label}</Text>
    </Pressable>
  );
}

const ST = [['EATEN', '먹었어요'], ['PARTIAL', '조금 먹었어요'], ['NOT_EATEN', '안 먹었어요'], ['UNKNOWN', '모르겠어요']] as const;
const ST_KO: Record<string, string> = { EATEN: '먹음', PARTIAL: '조금', NOT_EATEN: '안 먹음', UNKNOWN: '확인 안 함' };

function Detail({ token, id, onBack }: { token: string; id: string; onBack: () => void }) {
  const [d, setD] = useState<SharedMealDetail | null>(null);
  const [code, setCode] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const load = useCallback(() => { api.sharedMeal(token, id).then(setD).catch(() => setMsg('불러오지 못했어요.')); }, [token, id]);
  useEffect(load, [load]);
  if (!d) return msg ? <Text style={styles.meta}>{msg}</Text> : null;
  const me = d.people.find((p) => p.me)!;
  const mark = async (item_id: string, status: string) => {
    try { await api.sharedIntakes(token, id, [{ item_id, status }], newRequestKey()); load(); } catch (e) { setMsg(e instanceof ApiError ? e.message : '저장하지 못했어요.'); }
  };
  return (
    <View style={{ gap: space.sm }} accessibilityLabel="공동 식사 상세">
      <Text style={styles.sub}>{d.title}</Text>
      {d.items.map((it) => {
        const mine = me.intakes.find((x) => x.item === it.name)?.status ?? 'UNKNOWN';
        return (
          <View key={it.id} style={styles.item}>
            <Text style={styles.name}>{it.name}{it.made ? ` · ${it.made}` : ''}</Text>
            <Text style={styles.meta}>재료: {it.ingredients.map((g) => `${g.name}(${g.basis}${g.purchase ? '·구매분' : ''}${g.lot ? `·${g.lot}` : ''})`).join(', ') || '기록 없음'}</Text>
            <Text style={styles.meta}>나는: {ST_KO[mine]}</Text>
            <View style={styles.row}>{ST.map(([v, l]) => <Pill key={v} label={l} on={mine === v} onPress={() => mark(it.id, v)} />)}</View>
          </View>
        );
      })}
      <Text style={styles.sub}>함께 먹은 사람</Text>
      {d.people.map((p) => (
        <View key={p.label} style={styles.item}>
          <Text style={styles.name}>{p.label}{p.me ? ' (나)' : ''}</Text>
          <Text style={styles.meta}>{p.intakes.map((x) => `${x.item} ${ST_KO[x.status]}`).join(' · ')}</Text>
          {p.health.shared ? (
            <Text style={styles.body}>
              {p.health.symptoms && p.health.symptoms.length ? p.health.symptoms.map((s) => `${s.types.join(', ')} ${s.onset}`).join(' / ') : p.health.text}
              {p.health.checks && p.health.checks.length ? ` · 식후 상태: ${p.health.checks.map((c) => `${c.observed} ${c.state}`).join(', ')}` : ''}
            </Text>
          ) : <Text style={styles.meta}>{p.health.text}</Text>}
        </View>
      ))}
      <Pill label={d.my_health_share ? '내 증상 기록 공유 끄기' : '내 증상 기록을 함께 먹은 사람에게 보여 주기'} on={d.my_health_share}
        onPress={async () => { try { await api.sharedHealth(token, id, !d.my_health_share); load(); } catch (e) { setMsg(e instanceof ApiError ? e.message : '바꾸지 못했어요.'); } }} />
      <Text style={styles.sub}>같이 먹은 재료</Text>
      {d.common.length === 0 ? <Text style={styles.meta}>둘 이상이 먹었다고 확인한 공통 음식·재료가 아직 없어요.</Text>
        : d.common.map((c, i) => <Text key={i} style={styles.note}>{c.what}: {c.label} — {c.members.join(', ')} ({c.via.join(', ')})</Text>)}
      {d.unconfirmed.length > 0 && <Text style={styles.meta}>아직 먹은 것을 표시하지 않은 사람: {d.unconfirmed.join(', ')}</Text>}
      <Text style={styles.notice}>{d.notice}</Text>
      {d.my_role === 'OWNER' && (
        <Pill label="초대 코드 만들기" onPress={async () => { try { const r = await api.sharedInvite(token, id); setCode(r.code); } catch { setMsg('코드를 만들지 못했어요.'); } }} />
      )}
      {code && <Text style={styles.code} accessibilityLabel="초대 코드">{code}  (1회용 · 24시간)</Text>}
      {d.my_role === 'OWNER' && <GuestLink token={token} id={id} />}
      {d.my_role !== 'OWNER' && <Pill label="참여 취소" onPress={async () => { await api.leaveSharedMeal(token, id).catch(() => undefined); onBack(); }} />}
      {msg && <Text style={styles.warn}>{msg}</Text>}
      <Pill label="목록으로" onPress={onBack} />
    </View>
  );
}

// M5: 앱이 없는 사람도 웹에서 직접 먹은 것을 확인하는 1회용 링크. 링크는 만든 직후 한 번만 보인다.
function GuestLink({ token, id }: { token: string; id: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [links, setLinks] = useState<{ id: string; created: string; state: string }[] | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const reload = useCallback(() => { api.guestLinks(token, id).then(setLinks).catch(() => setLinks(null)); }, [token, id]);
  useEffect(reload, [reload]);
  if (links === null && !url) return null; // 웹 참여 기능이 꺼져 있으면 보이지 않음
  const ST: Record<string, string> = { OPEN: '응답 대기', USED: '응답함', EXPIRED: '만료', REVOKED: '취소함' };
  return (
    <View style={{ gap: space.xs }} accessibilityLabel="웹 확인 링크">
      <Pill label="앱 없이 확인하는 링크 만들기" onPress={async () => {
        try { const r = await api.guestLink(token, id); setUrl(r.url); reload(); } catch (e) { setMsg(e instanceof ApiError ? e.message : '링크를 만들지 못했어요.'); }
      }} />
      {url && (
        <View style={{ gap: space.xs }}>
          <Text style={styles.body} selectable accessibilityLabel="확인 링크">{url}</Text>
          <Text style={styles.meta}>한 사람만 응답할 수 있고 48시간 뒤 사라져요. 다시 보여 주지 않아요.</Text>
          <Pill label="카카오톡 등으로 보내기" onPress={() => { Share.share({ message: `함께 먹은 음식 중 드신 것만 확인해 주세요(앱 설치 필요 없음): ${url}` }).catch(() => undefined); }} />
        </View>
      )}
      {links && links.map((l) => (
        <View key={l.id} style={styles.row}>
          <Text style={styles.meta}>링크 {l.created} · {ST[l.state] ?? l.state}</Text>
          {l.state === 'OPEN' && <Pill label="취소" onPress={async () => { await api.revokeGuestLink(token, id, l.id).catch(() => undefined); reload(); }} />}
        </View>
      ))}
      {msg && <Text style={styles.warn}>{msg}</Text>}
    </View>
  );
}

export function SharedMealPanel({ token, ask = true }: { token: string; ask?: boolean }) {
  const [answer, setAnswer] = useState<string | null>(ask ? null : 'WITH');
  const [rows, setRows] = useState<SharedMealRow[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [mode, setMode] = useState<'list' | 'create' | 'join'>('list');
  const [recs, setRecs] = useState<MealRecordCheck[]>([]);
  const [pick, setPick] = useState<string[]>([]);
  const [title, setTitle] = useState('함께 먹은 식사');
  const [code, setCode] = useState('');
  const [label, setLabel] = useState('');
  const [msg, setMsg] = useState<string | null>(null);
  const load = useCallback(() => { api.sharedMeals(token).then(setRows).catch(() => setRows([])); }, [token]);
  useEffect(() => { if (answer === 'WITH') load(); }, [answer, load]);

  if (ask && answer !== 'WITH') {
    return (
      <View style={styles.card} accessibilityLabel="같이 드신 분">
        <Text style={styles.title}>같이 드신 분이 있나요? (선택)</Text>
        <View style={styles.row}>
          {[['ALONE', '혼자 먹었어요'], ['WITH', '같이 먹었어요'], ['DK', '기억나지 않아요'], ['SKIP', '건너뛸게요']].map(([v, l]) => (
            <Pill key={v} label={l} on={answer === v} onPress={() => setAnswer(v)} />
          ))}
        </View>
        {answer && answer !== 'WITH' && <Text style={styles.meta}>알겠어요. 필요하면 언제든 '같이 먹었어요'를 눌러 기록할 수 있어요.</Text>}
      </View>
    );
  }
  if (open) return <View style={styles.card}><Detail token={token} id={open} onBack={() => { setOpen(null); load(); }} /></View>;
  return (
    <View style={styles.card} accessibilityLabel="함께 먹은 식사">
      <Text style={styles.title}>함께 먹은 식사</Text>
      {rows.map((r) => <Pill key={r.id} label={`${r.title} · ${r.created}${r.role === 'OWNER' ? ' (내가 만듦)' : ''}`} onPress={() => setOpen(r.id)} />)}
      <View style={styles.row}>
        <Pill label="내 기록으로 만들기" on={mode === 'create'} onPress={() => { setMode('create'); api.mealRecords(token).then((x) => setRecs(x.filter((r) => r.kind === 'cook' || r.kind === 'meal'))).catch(() => setRecs([])); }} />
        <Pill label="초대 코드로 참여" on={mode === 'join'} onPress={() => setMode('join')} />
      </View>
      {mode === 'create' && (
        <View style={{ gap: space.xs }}>
          <TextInput value={title} onChangeText={setTitle} accessibilityLabel="공동 식사 이름" style={styles.input} />
          <Text style={styles.meta}>같이 먹은 음식을 골라 주세요 (내 조리·식사 기록)</Text>
          <View style={styles.row}>
            {recs.slice(0, 12).map((r) => {
              const k = `${r.kind}:${r.ref}`;
              return <Pill key={k} label={r.name} on={pick.includes(k)} onPress={() => setPick(pick.includes(k) ? pick.filter((x) => x !== k) : [...pick, k])} />;
            })}
          </View>
          <Pill label="만들기" disabled={pick.length === 0} onPress={async () => {
            try {
              const r = await api.createSharedMeal(token, title.trim() || '함께 먹은 식사', pick.map((k) => ({ kind: k.split(':')[0], ref: k.split(':').slice(1).join(':') })), '나');
              setPick([]); setMode('list'); setOpen(r.id);
            } catch (e) { setMsg(e instanceof ApiError ? e.message : '만들지 못했어요.'); }
          }} />
        </View>
      )}
      {mode === 'join' && (
        <View style={{ gap: space.xs }}>
          <TextInput value={code} onChangeText={(t) => setCode(t.toUpperCase())} autoCapitalize="characters" placeholder="초대 코드 8자리" accessibilityLabel="초대 코드" style={styles.input} />
          <TextInput value={label} onChangeText={setLabel} placeholder="표시 이름(선택, 실명 아니어도 돼요)" accessibilityLabel="표시 이름" style={styles.input} />
          <Pill label="참여하기" disabled={code.trim().length < 6} onPress={async () => {
            try { const r = await api.joinSharedMeal(token, code.trim(), label.trim()); setCode(''); setMode('list'); setOpen(r.id); }
            catch (e) { setMsg(e instanceof ApiError ? e.message : '참여하지 못했어요.'); }
          }} />
        </View>
      )}
      {msg && <Text style={styles.warn}>{msg}</Text>}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: radius.md, padding: space.md, gap: space.sm, ...ink },
  title: { fontSize: font.base, fontWeight: '800', color: colors.text },
  sub: { fontSize: font.sm, fontWeight: '800', color: colors.text },
  name: { fontSize: font.base, fontWeight: '700', color: colors.text },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  body: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  note: { fontSize: font.sm, color: colors.text, backgroundColor: colors.soft, padding: space.xs, borderRadius: radius.sm },
  notice: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  warn: { fontSize: font.sm, color: colors.warn, fontWeight: '700' },
  code: { fontSize: font.lg, fontWeight: '800', color: colors.text, letterSpacing: 2 },
  item: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.xs, gap: 2 },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  pill: { ...pillBase, minHeight: 44, justifyContent: 'center' },
  pillText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  input: { borderWidth: 1, borderColor: colors.line, borderRadius: radius.sm, padding: space.sm, minHeight: 44, fontSize: font.base, color: colors.text, backgroundColor: colors.surface },
});
