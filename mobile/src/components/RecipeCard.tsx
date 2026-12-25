// 임박 재료 요리 카드: 냉장고에서 쓰는 재료(임박 표시) + 더 필요한 재료. 누르면 조리 순서 + 유튜브 영상 링크(조회수 순 검색)
// + '이 요리 했어요' (쓴 재료를 골라 한 번에 '다 먹음' 기록).
import { useEffect, useState } from 'react';
import { Image, Linking, Pressable, StyleSheet, Text, View } from 'react-native';

import type { RecipeEventType, RecipeSuggestion } from '../api';
import { colors, font, radius, space } from '../theme';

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
  onCooked: (recipe: RecipeSuggestion, itemIds: string[]) => void;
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
  }, [usesKey]);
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
          <Text style={styles.line}>
            <Text style={styles.label}>가진 재료 </Text>
            {uses}
          </Text>
          <Text style={styles.line}>
            <Text style={styles.label}>더 필요 </Text>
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
                  <Text style={[styles.chipText, on && styles.chipTextOn]}>{u.name}</Text>
                </Pressable>
              );
            })}
          </View>
          <View style={styles.chips}>
            <Pressable
              accessibilityRole="button"
              disabled={busy || picked.length === 0}
              onPress={() => onCooked(recipe, picked)}
              style={[styles.video, (busy || picked.length === 0) && { opacity: 0.5 }]}
            >
              <Text style={styles.videoText}>다 먹음으로 기록</Text>
            </Pressable>
            <Pressable accessibilityRole="button" onPress={() => setConfirming(false)} style={styles.cancel}>
              <Text style={styles.cancelText}>취소</Text>
            </Pressable>
          </View>
        </View>
      )}
      {recipe.source !== 'FOODSAFETY' && (
        <Text style={styles.source}>
          출처: {recipe.attribution}
          {recipe.channel_title ? `, ${recipe.channel_title}` : ''}
        </Text>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.card,
    borderRadius: radius.md,
    padding: space.md,
    borderWidth: 1,
    borderColor: colors.line,
    gap: space.sm,
  },
  head: { flexDirection: 'row', gap: space.md },
  thumb: { width: 72, height: 72, borderRadius: radius.sm, backgroundColor: colors.soft },
  body: { flex: 1, gap: space.xs },
  name: { fontSize: font.base, fontWeight: '700', color: colors.text },
  easy: { fontSize: font.xs, fontWeight: '700', color: colors.primary },
  priceLine: { fontSize: font.sm, fontWeight: '600', color: colors.primary, fontVariant: ['tabular-nums'] },
  line: { fontSize: font.sm, color: colors.text },
  label: { color: colors.sub, fontWeight: '600' },
  steps: { gap: space.xs, paddingTop: space.xs },
  step: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  video: {
    alignSelf: 'flex-start',
    minHeight: 44,
    justifyContent: 'center',
    backgroundColor: colors.primary,
    borderRadius: radius.sm,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
  },
  videoText: { color: colors.primaryText, fontSize: font.sm, fontWeight: '700' },
  source: { fontSize: font.xs, color: colors.sub },
  shop: { gap: space.xs, borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.sm },
  shopTitle: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  shopRow: { flexDirection: 'row', justifyContent: 'space-between', gap: space.sm },
  shopName: { flex: 1, fontSize: font.sm, color: colors.text },
  shopAmount: { fontSize: font.xs, color: colors.sub },
  shopLeftover: { fontSize: font.xs, fontWeight: '600', color: colors.primary },
  shopPrice: { fontSize: font.sm, color: colors.text, fontVariant: ['tabular-nums'], textAlign: 'right' },
  shopTotal: { fontSize: font.sm, fontWeight: '700', color: colors.primary, textAlign: 'right' },
  shopNote: { fontSize: font.xs, color: colors.sub },
  cooked: {
    alignSelf: 'flex-start',
    minHeight: 44,
    justifyContent: 'center',
    borderWidth: 1,
    borderColor: colors.primary,
    borderRadius: radius.sm,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
  },
  cookedText: { color: colors.primary, fontSize: font.sm, fontWeight: '700' },
  confirm: { gap: space.sm, backgroundColor: colors.soft, borderRadius: radius.sm, padding: space.md },
  confirmTitle: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  chip: {
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.card,
    borderRadius: radius.sm,
    paddingHorizontal: space.md,
    minHeight: 44,
    justifyContent: 'center',
  },
  chipOn: { borderColor: colors.primary, backgroundColor: colors.soft },
  chipText: { fontSize: font.sm, color: colors.sub },
  chipTextOn: { color: colors.primary, fontWeight: '700' },
  cancel: { paddingHorizontal: space.md, minHeight: 44, justifyContent: 'center' },
  cancelText: { fontSize: font.sm, color: colors.sub },
});
