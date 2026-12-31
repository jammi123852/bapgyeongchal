// 임박 재료 요리 카드: 냉장고에서 쓰는 재료(임박 표시) + 더 필요한 재료. 누르면 조리 순서 + 유튜브 영상 링크(조회수 순 검색)
// + '이 요리 했어요' (쓴 재료를 골라 한 번에 '다 먹음' 기록).
import { useEffect, useState } from 'react';
import { Image, Linking, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import type { ItemUseInput, RecipeEventType, RecipeSuggestion } from '../api';
import { colors, font, ink, paper, pillBase, pillOn, radius, space, stroke, keepAll } from '../theme';

// 유튜브 검색 결과를 '조회수 순 + 동영상만'(sp=CAMSAhAB)으로 연다. API 를 쓰지 않고 아무것도 저장하지 않는다.
// (2026-09-30 확인: 이 정렬로 '두부조림 레시피' 결과가 조회수 1621만 → 1279만 → 814만 … 내림차순)
export function youtubeSearchUrl(recipeName: string): string {
  return `https://www.youtube.com/results?search_query=${encodeURIComponent(`${recipeName} 레시피`)}&sp=CAMSAhAB`;
}

function won(n: number): string {
  return n.toLocaleString('ko-KR');
}

function priceRange(low: number, high: number): string {
  return low === high ? `${won(low)}원` : `${won(low)}~${won(high)}원`;
}

// 사는 값과 쓰는 만큼이 다를 때만 '쓰는 만큼' 을 따로 보여준다
function useDiffers(low: number | null, high: number | null, useLow: number | null, useHigh: number | null): boolean {
  return useLow !== null && useHigh !== null && (useLow !== low || useHigh !== high);
}

function dayText(days: number | null): string {
  if (days === null) return '';
  // 줄바꿈 없는 하이픈(U+2011)으로 'D-' 와 숫자가 다른 줄로 갈라지지 않게
  return days === 0 ? '오늘까지' : `D\u2011${days}`;
}

interface Props {
  recipe: RecipeSuggestion;
  busy?: boolean;
  onCooked: (recipe: RecipeSuggestion, itemIds: string[], uses?: ItemUseInput[]) => void;
  onEvent?: (recipe: RecipeSuggestion, eventType: RecipeEventType) => void; // 펼침·유튜브 기록
}

export function RecipeCard({ recipe, busy, onCooked, onEvent }: Props) {
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  // 기본은 카드의 냉장고 재료 전부. 조금만 쓴 재료는 빼고 기록할 수 있다.
  const [picked, setPicked] = useState<string[]>(recipe.uses.map((u) => u.item_id));
  // 같은 요리가 다시 와도(요리했어요 뒤 재조회) 냉장고 재료가 바뀌었으면 고른 재료를 새로 맞춘다
  const usesKey = recipe.uses.map((u) => u.item_id).join(',');
  useEffect(() => {
    setPicked(usesKey ? usesKey.split(',') : []);
    setConfirming(false);
    setHow({});
  }, [usesKey]);
  // M1.5: 수량을 아는 재료만 '얼마나 썼는지'를 고른다. 기본은 레시피 양 초안(화면에 보이는 값을 저장 버튼으로 확인).
  // 수량을 모르는 재료는 예전처럼 '다 씀'. 사용자가 고른 방식은 how 에 남는다.
  type How = { mode: 'RECIPE' | 'ALL' | 'AMOUNT' | 'UNKNOWN'; text?: string };
  const [how, setHow] = useState<Record<string, How>>({});
  const num = (v: unknown) => (v === null || v === undefined || v === '' ? null : Number(v));
  const tracked = recipe.uses.filter((u) => num(u.remaining) !== null && u.unit);
  // QA-01: 레시피 양을 환산할 수 없는 재료의 기본값을 '남은 것 다 썼어요'(구매분 전체 소진)로 두지 않는다 → '얼마나 썼는지 몰라요'(남은 양 그대로)
  const howOf = (u: (typeof recipe.uses)[number]): How => how[u.item_id] ?? { mode: num(u.draft_amount) ? 'RECIPE' : 'UNKNOWN' };
  const fmt = (v: unknown) => { const n = num(v); return n === null ? '모름' : `${Math.round(n * 1000) / 1000}`; };
  function buildUses(): ItemUseInput[] | null {
    if (!tracked.some((u) => picked.includes(u.item_id))) return null; // 수량 아는 재료가 없으면 예전 방식 그대로
    return recipe.uses.filter((u) => picked.includes(u.item_id)).map((u) => {
      const h = howOf(u);
      if (!tracked.includes(u) || h.mode === 'ALL') return { item_id: u.item_id, mode: 'ALL' as const };
      if (h.mode === 'UNKNOWN') return { item_id: u.item_id, mode: 'UNKNOWN' as const };
      if (h.mode === 'RECIPE') return { item_id: u.item_id, mode: 'AMOUNT' as const, amount: num(u.draft_amount)!, unit: u.unit!, from_recipe: true };
      return { item_id: u.item_id, mode: 'AMOUNT' as const, amount: Number(h.text), unit: u.unit! };
    });
  }
  const badAmount = tracked.some((u) => picked.includes(u.item_id) && howOf(u).mode === 'AMOUNT' && !(Number(howOf(u).text) > 0));
  const thumb =
    recipe.image_url ?? (recipe.video_id ? `https://i.ytimg.com/vi/${recipe.video_id}/hqdefault.jpg` : null);
  const uses = recipe.uses
    .map((u) => [u.name, u.amount, u.urgent ? `(${dayText(u.days_left)})` : ''].filter(Boolean).join('\u00a0'))
    .join(', ');
  // 빼도 되는 양념은 뒤로 보내고 표시한다 (2026-10-03 사용자: 계피가루 1g 같은 건 없어도 된다고)
  const needed = recipe.missing.filter((m) => !m.optional);
  const optional = recipe.missing.filter((m) => m.optional);
  const missing = [
    ...needed.map((m) => (m.amount ? `${m.name} ${m.amount}` : m.name)),
    ...optional.map((m) => `${m.name}(없어도 돼요)`),
  ].join(', ');
  const priced = recipe.missing.filter((m) => m.price);
  const month = priced[0]?.price?.survey_month;

  return (
    <View style={styles.card}>
      {/* 레시피 카드 윗단 색 띠 (장식) */}
      <View style={styles.band} accessible={false} />
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        onPress={() => {
          if (!open) onEvent?.(recipe, 'EXPANDED'); // 펼칠 때만 기록 (접기는 기록 안 함)
          setOpen(!open);
        }}
        style={styles.head}
      >
        {thumb && <Image source={{ uri: thumb }} style={styles.thumb} accessibilityIgnoresInvertColors />}
        <View style={styles.body}>
          <Text style={styles.name}>
            {recipe.name}
            {recipe.easy ? <Text style={styles.easy}> 쉬움</Text> : null}
          </Text>
          {/* QA-01: 카드를 누르면 펼쳐진다는 표시(접힘·펼침 구분) */}
          <Text style={styles.expand}>{open ? '▲ 접기' : '▼ 재료·만드는 법 보기'}</Text>
          <Text style={styles.line}>
            <Text style={styles.label}>가진 재료 </Text>
            {uses}
          </Text>
          <Text style={styles.line}>
            <Text style={styles.label}>{needed.length > 0 ? `더 필요 · 부족한 재료 ${needed.length}개 ` : '더 필요 '}</Text>
            {recipe.missing.length > 0 ? missing : '없어요 (기본 양념 제외)'}
          </Text>
          {recipe.missing_price_low !== null && recipe.missing_price_high !== null && (
            <Text style={styles.priceLine}>
              장보기 약 {priceRange(recipe.missing_price_low, recipe.missing_price_high)}
              {recipe.missing_unpriced > 0 ? ` + 가격 모르는 재료 ${recipe.missing_unpriced}개` : ''}
              {useDiffers(recipe.missing_price_low, recipe.missing_price_high, recipe.missing_use_low, recipe.missing_use_high)
                ? `\n이 요리에 쓰는 만큼은 약 ${priceRange(recipe.missing_use_low as number, recipe.missing_use_high as number)}`
                : ''}
            </Text>
          )}
        </View>
      </Pressable>

      {open && recipe.missing.length > 0 && (
        <View style={styles.shop}>
          <Text style={styles.shopTitle}>장보기</Text>
          {recipe.missing.map((m) => (
            <View key={m.name} style={styles.shopRow}>
              <Text style={styles.shopName}>
                {m.name}
                {m.amount ? <Text style={styles.shopAmount}> {m.amount} 필요</Text> : null}
                {m.buy_hint ? (
                  <Text style={styles.shopAmount}>{`\n${m.buy_hint.startsWith('약') ? `${m.buy_hint} 사기` : m.buy_hint}`}</Text>
                ) : null}
                {m.leftover_count > 0 ? (
                  <Text style={styles.shopLeftover}>
                    {`\n남으면 이것만 있어도 되는 요리 ${m.leftover_count}개: ${m.leftover_names.join(', ')}${
                      m.leftover_count > m.leftover_names.length ? ' 등' : ''
                    }`}
                  </Text>
                ) : null}
              </Text>
              <Text style={styles.shopPrice}>
                {m.price && m.cost_low !== null && m.cost_high !== null && /^\s*\d+(\.\d+)?\s*g\s*$/.test(m.price.unit)
                  ? `필요한 만큼 약 ${priceRange(m.cost_low, m.cost_high)}\n(${m.price.unit} ${priceRange(m.price.low, m.price.high)})`
                  : m.price
                  ? `${m.price.unit} ${priceRange(m.price.low, m.price.high)}${
                      useDiffers(m.cost_low, m.cost_high, m.use_low, m.use_high)
                        ? `\n쓰는 만큼 약 ${priceRange(m.use_low as number, m.use_high as number)}`
                        : ''
                    }`
                  : m.optional
                    ? '조금만 들어가요. 없으면 빼도 돼요'
                    : '가격 정보 없음'}
              </Text>
            </View>
          ))}
          {recipe.missing_price_low !== null && recipe.missing_price_high !== null && (
            <Text style={styles.shopTotal}>
              약 {priceRange(recipe.missing_price_low, recipe.missing_price_high)}
              {recipe.missing_unpriced > 0 ? ` + 가격 모르는 재료 ${recipe.missing_unpriced}개` : ''}
              {useDiffers(recipe.missing_price_low, recipe.missing_price_high, recipe.missing_use_low, recipe.missing_use_high)
                ? `\n이 요리에 쓰는 만큼은 약 ${priceRange(recipe.missing_use_low as number, recipe.missing_use_high as number)}`
                : ''}
            </Text>
          )}
          {month && (
            <Text style={styles.shopNote}>
              구매 단위 가격 · {month.slice(0, 4)}년 {Number(month.slice(5, 7))}월 참가격(한국소비자원) 전국 조사 · 상품에 따라 범위로 표시
            </Text>
          )}
        </View>
      )}

      {open && recipe.steps && (
        <View style={styles.steps}>
          {recipe.steps.map((step) => (
            <Text key={step} style={styles.step}>
              {step}
            </Text>
          ))}
        </View>
      )}
      {open && (
        <Pressable
          accessibilityRole="link"
          onPress={() => {
            onEvent?.(recipe, 'YOUTUBE_OPENED');
            Linking.openURL(recipe.url ?? youtubeSearchUrl(recipe.name));
          }}
          style={({ pressed }) => [styles.video, pressed && { opacity: 0.85 }]}
        >
          <Text style={styles.videoText}>{recipe.url ? '유튜브에서 보기' : '유튜브 영상 보기 (조회수 순)'}</Text>
        </Pressable>
      )}
      {open && !confirming && (
        <Pressable
          accessibilityRole="button"
          onPress={() => setConfirming(true)}
          style={({ pressed }) => [styles.cooked, pressed && { opacity: 0.85 }]}
        >
          <Text style={styles.cookedText}>이 요리 했어요</Text>
        </Pressable>
      )}
      {open && confirming && (
        <View style={styles.confirm}>
          <Text style={styles.confirmTitle}>다 쓴 재료를 골라 주세요</Text>
          {/* QA-01: 같은 이름 재료가 여러 구매분이면 어느 구매분인지 기한으로 확인. 다른 구매분을 썼다면 빼고 냉장고에서 그 구매분에 기록 */}
          <Text style={styles.line}>재료 옆 기한으로 어느 구매분인지 확인해 주세요. 다른 구매분을 썼다면 빼고 냉장고에서 그 구매분에 기록해 주세요.</Text>
          <View style={styles.chips}>
            {recipe.uses.map((u) => {
              const on = picked.includes(u.item_id);
              return (
                <Pressable
                  key={u.item_id}
                  accessibilityRole="checkbox"
                  accessibilityState={{ checked: on }}
                  onPress={() =>
                    setPicked(on ? picked.filter((id) => id !== u.item_id) : [...picked, u.item_id])
                  }
                  style={[styles.chip, on && styles.chipOn]}
                >
                  <Text style={[styles.chipText, on && styles.chipTextOn]}>
                    {u.name}{u.days_left !== null && u.days_left !== undefined ? ` · ${dayText(u.days_left)}` : ''}
                  </Text>
                </Pressable>
              );
            })}
          </View>
          {tracked.filter((u) => picked.includes(u.item_id)).map((u) => {
            const h = howOf(u);
            const opts: [How['mode'], string][] = [
              ...(num(u.draft_amount) ? [['RECIPE', `레시피 양 ${fmt(u.draft_amount)}${u.unit}`] as [How['mode'], string]] : []),
              ['ALL', '남은 것 다 썼어요'], ['AMOUNT', '쓴 양 적기'], ['UNKNOWN', '얼마나 썼는지 몰라요'],
            ];
            return (
              <View key={`q-${u.item_id}`} style={styles.qty} accessibilityLabel={`${u.name} 사용량`}>
                <Text style={styles.qtyTitle}>{u.name} · 남은 {fmt(u.remaining)}{u.unit}</Text>
                <View style={styles.chips}>
                  {opts.map(([m, label]) => (
                    <Pressable key={m} accessibilityRole="radio" accessibilityState={{ checked: h.mode === m }}
                      onPress={() => setHow({ ...how, [u.item_id]: { mode: m, text: h.text } })}
                      style={[styles.chip, h.mode === m && styles.chipOn]}>
                      <Text style={[styles.chipText, h.mode === m && styles.chipTextOn]}>{label}</Text>
                    </Pressable>
                  ))}
                </View>
                {h.mode === 'AMOUNT' && (
                  <TextInput value={h.text ?? ''} onChangeText={(t) => setHow({ ...how, [u.item_id]: { mode: 'AMOUNT', text: t.replace(/[^0-9.]/g, '') } })}
                    keyboardType="decimal-pad" placeholder={`쓴 양 (${u.unit})`} accessibilityLabel={`${u.name} 쓴 양`} style={styles.qtyInput} />
                )}
              </View>
            );
          })}
          {/* QA-01: 저장하면 재료마다 무엇이 바뀌는지 저장 전에 한눈에(다 써서 냉장고에서 빠지는 재료 포함) */}
          {picked.length > 0 && (
            <View style={styles.summary} accessibilityLabel="저장하면 바뀌는 것">
              <Text style={styles.qtyTitle}>저장하면</Text>
              {recipe.uses.filter((u) => picked.includes(u.item_id)).map((u) => {
                const tr = tracked.includes(u);
                const h = howOf(u);
                const rem = num(u.remaining);
                let t: string;
                if (!tr || h.mode === 'ALL') t = '다 씀 → 냉장고에서 빠져요';
                else if (h.mode === 'UNKNOWN') t = '쓴 양 모름 → 남은 양 그대로';
                else {
                  const used = h.mode === 'RECIPE' ? num(u.draft_amount) : Number(h.text);
                  const left = rem !== null && used !== null && used > 0 ? Math.round((rem - used) * 1000) / 1000 : null;
                  t = `${fmt(used)}${u.unit} 사용 → ${left === null ? '남은 양 확인 필요' : left <= 0 ? '모두 써서 냉장고에서 빠져요' : `${left}${u.unit} 남아요`}`;
                }
                return <Text key={`s-${u.item_id}`} style={styles.summaryLine}>• {u.name}: {t}</Text>;
              })}
            </View>
          )}
          <View style={styles.chips}>
            <Pressable
              accessibilityRole="button"
              disabled={busy || picked.length === 0 || badAmount}
              onPress={() => onCooked(recipe, picked, buildUses() ?? undefined)}
              style={[styles.video, (busy || picked.length === 0 || badAmount) && { opacity: 0.5 }]}
            >
              <Text style={styles.videoText}>{buildUses() ? '쓴 양으로 기록' : '다 먹음으로 기록'}</Text>
            </Pressable>
            <Pressable accessibilityRole="button" onPress={() => setConfirming(false)} style={styles.cancel}>
              <Text style={styles.cancelText}>취소</Text>
            </Pressable>
          </View>
        </View>
      )}
      {recipe.source !== 'FOODSAFETY' && recipe.source !== 'OWN' && (
        <Text style={styles.source}>
          출처: {recipe.attribution}
          {recipe.channel_title ? `, ${recipe.channel_title}` : ''}
        </Text>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  qty: { gap: space.xs, borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.xs },
  qtyTitle: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  qtyInput: { borderWidth: 1, borderColor: colors.line, borderRadius: radius.sm, padding: space.sm, minHeight: 44, fontSize: font.base, color: colors.text },
  // 레시피 카드: 종이 카드 + 왼쪽 위 접힌 색 띠
  card: {
    ...paper,
    padding: space.md,
    paddingTop: space.md + 4,
    gap: space.sm,
    overflow: 'hidden',
  },
  band: { position: 'absolute', top: 0, left: 0, right: 0, height: 6, backgroundColor: colors.lidCalm, borderBottomWidth: stroke.thin, borderBottomColor: colors.outline },
  head: { flexDirection: 'row', gap: space.md },
  thumb: { width: 72, height: 72, borderRadius: radius.md, backgroundColor: colors.soft, ...ink },
  body: { flex: 1, gap: space.xs },
  name: { fontSize: font.base + 1, fontWeight: '800', color: colors.text, letterSpacing: -0.2, ...keepAll },
  easy: { fontSize: font.xs, fontWeight: '800', color: colors.primary },
  priceLine: { fontSize: font.sm, fontWeight: '600', color: colors.primary, fontVariant: ['tabular-nums'] },
  line: { fontSize: font.sm, color: colors.text },
  label: { color: colors.sub, fontWeight: '600' },
  steps: { gap: space.xs, paddingTop: space.xs },
  step: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  video: { ...pillBase, ...pillOn, alignSelf: 'flex-start' },
  videoText: { color: colors.primaryText, fontSize: font.sm, fontWeight: '700' },
  source: { fontSize: font.sm, color: colors.text },
  shop: { gap: space.xs, borderTopWidth: stroke.thin, borderTopColor: colors.line, borderStyle: 'dashed', paddingTop: space.sm },
  shopTitle: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  shopRow: { flexDirection: 'row', justifyContent: 'space-between', gap: space.sm },
  shopName: { flex: 1, fontSize: font.sm, color: colors.text },
  shopAmount: { fontSize: font.xs, color: colors.sub },
  shopLeftover: { fontSize: font.xs, fontWeight: '600', color: colors.primary },
  shopPrice: { fontSize: font.sm, color: colors.text, fontVariant: ['tabular-nums'], textAlign: 'right' },
  shopTotal: { fontSize: font.sm, fontWeight: '700', color: colors.primary, textAlign: 'right' },
  shopNote: { fontSize: font.xs, color: colors.sub },
  cooked: { ...pillBase, alignSelf: 'flex-start' },
  expand: { fontSize: font.sm, fontWeight: '700', color: colors.primary },
  cookedText: { color: colors.primary, fontSize: font.sm, fontWeight: '700' },
  summary: { gap: 2, padding: space.sm, borderRadius: 10, backgroundColor: colors.soft },
  summaryLine: { fontSize: font.sm, color: colors.text },
  confirm: { gap: space.sm, backgroundColor: colors.memo, borderRadius: radius.md, padding: space.md, ...ink },
  confirmTitle: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  chip: { ...pillBase },
  chipOn: { ...pillOn },
  chipText: { fontSize: font.sm, color: colors.text, fontWeight: '600' },
  chipTextOn: { color: colors.primaryText, fontWeight: '700' },
  cancel: { paddingHorizontal: space.md, minHeight: 44, justifyContent: 'center' },
  cancelText: { fontSize: font.sm, color: colors.sub },
});
