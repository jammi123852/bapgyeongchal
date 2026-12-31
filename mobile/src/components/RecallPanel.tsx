// 회수 정보 확인(M4): 냉장고 '회수 확인' 버튼 · 배 아파요 상세 · 재료 시트에서 쓴다.
// - 공식 정보를 못 가져왔으면 '회수 없음'이 아니라 '확인하지 못함'과 마지막 성공 시각을 보여 준다.
// - 일치 수준(A 범위 일치 / B 범위 확인 필요 / C 이름만 비슷)과 확인할 제조일·소비기한, 공식 공고 링크를 보여 준다.
// - 모의 공고는 '시연용 모의 공고(실제 회수 공고 아님)'로 표시된다(시연 계정에만 있음).
import { useCallback, useEffect, useState } from 'react';
import { Linking, Pressable, StyleSheet, Text, View } from 'react-native';

import { ApiError, RecallPayload, api } from '../api';
import { colors, font, ink, pillBase, radius, space, keepAll } from '../theme';

const at = (iso: string | null) => (iso ? new Date(iso).toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '없음');

export function RecallPanel({ token, symptomId, itemId, compact }: { token: string; symptomId?: string; itemId?: string; compact?: boolean }) {
  const [d, setD] = useState<RecallPayload | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showMore, setShowMore] = useState(false);
  const [recent, setRecent] = useState<{ product_name: string; maker: string | null; reason: string | null; mock: boolean }[] | null>(null);
  const toggleMore = () => {
    if (!showMore && recent === null) api.recallRecent(token).then((r) => setRecent(r.notices.slice(0, 10))).catch(() => setRecent([]));
    setShowMore(!showMore);
  };
  const load = useCallback(() => {
    (symptomId ? api.symptomRecalls(token, symptomId) : api.recallMatches(token)).then(setD).catch((e) => setErr(e instanceof ApiError ? e.message : '불러오지 못했어요.'));
  }, [token, symptomId]);
  useEffect(() => {
    // 최신이 아니면 공식 정보를 한 번 다시 가져와 본다(서버가 10분에 한 번으로 제한). 실패해도 그 상태를 그대로 보여 준다
    // QA-01: 인증키가 없는 곳(체험판)에서는 다시 가져오기를 시도하지 않는다(어차피 조회할 수 없음)
    api.recallStatus(token).then((s) => (s.fresh || s.key_configured === false ? undefined : api.recallRefresh(token))).catch(() => undefined).finally(load);
  }, [token, load]);
  if (err) return <Text style={styles.warn}>{err}</Text>;
  if (!d) return null;
  const matches = itemId ? d.matches.filter((m) => m.item_id === itemId) : d.matches;
  const hits = matches.filter((m) => m.level === 'A' || m.level === 'B');
  const st = d.status;
  return (
    <View style={[styles.card, compact && styles.compact]} accessibilityLabel="회수 정보 확인">
      {!compact && <Text style={styles.title}>회수·판매중지</Text>}
      {st.key_configured === false ? (
        // QA-01: 체험판(인증키 없음) — 조회할 수 없다는 사실을 '회수 없음'처럼 보이지 않게 알리고, 가상 공고 체험은 그대로
        <Text style={styles.warn}>
          이 체험판은 식품안전나라 공식 회수 정보를 조회하지 않아요.{st.last_success ? ` 저장된 공식 정보 확인 시각: ${at(st.last_success)}(최신 아님).` : ''} 아래 '[데모 가상 공고]'로 회수 확인 기능을 체험할 수 있어요.
        </Text>
      ) : (
        <Text style={st.fresh ? styles.meta : styles.warn}>
          {st.fresh ? `공식 정보 확인: ${at(st.last_success)}` : `${st.last_message} 마지막 성공: ${at(st.last_success)}`}
        </Text>
      )}
      {!compact && st.key_configured !== false && (
        <Pressable accessibilityRole="button" disabled={busy} style={styles.pill} onPress={async () => {
          setBusy(true);
          try { await api.recallRefresh(token); load(); } catch { setErr('다시 확인하지 못했어요.'); } finally { setBusy(false); }
        }}>
          <Text style={styles.pillText}>{busy ? '확인 중…' : '공식 정보 다시 확인'}</Text>
        </Pressable>
      )}
      {/* FINAL-2: 제품이 일치한 공고(A·B)만 바로 보여 준다. 이름만 비슷한 공고·최근 공고는 눌렀을 때만 */}
      {hits.length === 0 ? (
        <Text style={styles.meta}>{st.fresh ? '일치하는 회수·판매중지 공고가 없어요.' : st.key_configured === false ? '가상 공고와 일치하는 식품이 없어요. 공식 회수 정보는 확인하지 않았어요.' : '최신 공식 정보를 아직 못 받았어요.'}</Text>
      ) : hits.map((m, i) => (
        <View key={`${m.item_id}-${i}`} style={[styles.match, m.level === 'A' && styles.matchA]}>
          <Text style={styles.name}>{m.item} — {m.level === 'A' ? '회수 대상 제품과 일치' : '같은 제품 · 제조일·기한 확인 필요'}</Text>
          <Text style={styles.body}>{m.notice.mock ? '[데모 가상 공고] ' : ''}{m.notice.product_name}{m.notice.maker ? ` · ${m.notice.maker}` : ''}</Text>
          {m.notice.reason ? <Text style={styles.body}>사유: {m.notice.reason}</Text> : null}
          {m.to_check.map((t) => <Text key={t} style={styles.note}>{t}</Text>)}
          {m.order_uncertain && m.order_note ? <Text style={styles.note}>{m.order_note}</Text> : null}
          {(m.history.cooks.length > 0 || m.history.ate_directly.length > 0) && (
            <Text style={styles.meta}>
              {[m.history.cooks.length ? `쓴 요리: ${m.history.cooks.map((c) => c.recipe).join(', ')}` : '', m.history.ate_directly.length ? `바로 먹음 ${m.history.ate_directly.length}번` : ''].filter(Boolean).join(' · ')}
            </Text>
          )}
          {m.notice.url && (
            <Pressable accessibilityRole="link" onPress={() => Linking.openURL(m.notice.url!)}>
              <Text style={styles.link}>공고 원문</Text>
            </Pressable>
          )}
        </View>
      ))}
      {!itemId && (
        <Pressable accessibilityRole="button" accessibilityState={{ expanded: showMore }} onPress={toggleMore} style={styles.moreBtn}>
          <Text style={styles.moreText}>{showMore ? '접기' : '최근 공고 보기'}</Text>
        </Pressable>
      )}
      {showMore && (
        <View style={{ gap: 2 }}>
          {recent === null ? <Text style={styles.meta}>불러오는 중…</Text> : recent.length === 0 ? <Text style={styles.meta}>받아 둔 공고가 없어요.</Text> : recent.map((n, i) => (
            <Text key={`r-${i}`} style={styles.meta}>{n.mock ? '[가상] ' : ''}{n.product_name}{n.maker ? ` · ${n.maker}` : ''}{n.reason ? ` — ${n.reason}` : ''}</Text>
          ))}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: radius.md, padding: space.md, gap: space.sm, ...ink },
  compact: { padding: 0, backgroundColor: 'transparent', borderWidth: 0 },
  title: { fontSize: font.base, fontWeight: '800', color: colors.text },
  name: { fontSize: font.base, fontWeight: '700', color: colors.text, ...keepAll },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  body: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  warn: { fontSize: font.sm, color: colors.warn, fontWeight: '700', lineHeight: 20 },
  note: { fontSize: font.sm, color: colors.text, backgroundColor: colors.soft, padding: space.xs, borderRadius: radius.sm },
  notice: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  match: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.xs, gap: 2 },
  matchA: { borderTopColor: colors.warn, borderTopWidth: 2 },
  link: { fontSize: font.sm, color: colors.primary, fontWeight: '700', minHeight: 44, textAlignVertical: 'center', paddingTop: 12 },
  moreBtn: { minHeight: 36, justifyContent: 'center', alignSelf: 'flex-start' },
  moreText: { fontSize: font.sm, fontWeight: '700', color: colors.primary },
  pill: { ...pillBase, minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' },
  pillText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
});
