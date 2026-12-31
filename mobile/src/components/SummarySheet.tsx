// 통합 식사·증상 기록 요약(M4): 기본 항목만 골라진 상태로 시작, 공유할 항목을 직접 고른다. 복사·공유·인쇄(웹).
// 다른 사람 정보는 그 사람이 공유한 범위만 서버가 넣는다. 진단서·원인 판정서가 아니다.
import { useEffect, useState } from 'react';
import { Platform, Pressable, Share, StyleSheet, Text, View } from 'react-native';

import { SummaryView, api } from '../api';
import { colors, font, ink, pillBase, pillOn, radius, space } from '../theme';

export function SummarySheet({ token, symptomId }: { token: string; symptomId: string }) {
  const [d, setD] = useState<SummaryView | null>(null);
  const [sel, setSel] = useState<string[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api.summary(token, symptomId, sel ?? undefined).then((v) => { setD(v); if (!sel) setSel(v.selected); }).catch(() => setErr('요약을 불러오지 못했어요.'));
  }, [token, symptomId, sel]);
  if (err) return <Text style={styles.meta}>{err}</Text>;
  if (!d || !sel) return null;
  const toggle = (k: string) => setSel(sel.includes(k) ? sel.filter((x) => x !== k) : [...sel, k]);
  function print() {
    if (Platform.OS !== 'web' || typeof window === 'undefined') return;
    const w = window.open('', '_blank');
    if (!w) return;
    const esc = (t: string) => t.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]!));
    w.document.write(`<!doctype html><meta charset="utf-8"><title>식사·증상 기록 요약</title><body style="font-family:sans-serif;line-height:1.6;max-width:720px;margin:24px auto;padding:0 16px"><pre style="white-space:pre-wrap;font:inherit">${esc(d!.text)}</pre></body>`);
    w.document.close();
    w.print();
  }
  return (
    <View style={styles.card} accessibilityLabel="식사·증상 기록 요약">
      <Text style={styles.title}>식사·증상 기록 요약 (진단서 아님)</Text>
      <Text style={styles.meta}>{d.notice}</Text>
      <View style={styles.row}>
        {d.sections.map((s) => (
          <Pressable key={s.key} accessibilityRole="checkbox" accessibilityState={{ checked: sel.includes(s.key) }} onPress={() => toggle(s.key)}
            style={[styles.pill, sel.includes(s.key) && pillOn]}>
            <Text style={[styles.pillText, sel.includes(s.key) && { color: colors.primaryText }]}>{s.title}{s.others ? ' · 다른 사람' : s.health ? ' · 건강' : ''}</Text>
          </Pressable>
        ))}
      </View>
      <Text style={styles.preview} accessibilityLabel="요약 미리보기">{d.text}</Text>
      <View style={styles.row}>
        <Pressable accessibilityRole="button" style={styles.pill} onPress={() => Share.share({ message: d.text })}><Text style={styles.pillText}>복사·공유</Text></Pressable>
        {Platform.OS === 'web' && <Pressable accessibilityRole="button" style={styles.pill} onPress={print}><Text style={styles.pillText}>인쇄·PDF로 저장</Text></Pressable>}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: radius.md, padding: space.md, gap: space.sm, ...ink },
  title: { fontSize: font.base, fontWeight: '800', color: colors.text },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  preview: { fontSize: font.sm, color: colors.text, lineHeight: 20, backgroundColor: colors.soft, padding: space.sm, borderRadius: radius.sm },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  pill: { ...pillBase, minHeight: 44, justifyContent: 'center' },
  pillText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
});
