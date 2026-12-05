// 정보: 알림 설정 + 데이터 출처·라이선스 표기 (ExpDate CC BY 4.0 표기 의무, 식약처 레시피 출처, 오픈소스).
import { useEffect, useState } from 'react';
import { Linking, Pressable, ScrollView, StyleSheet, Switch, Text, View } from 'react-native';

import {
  REMINDER_HOUR,
  disableReminders,
  enableReminders,
  remindersEnabled,
  remindersSupported,
} from '../reminders';
import { colors, radius, space } from '../theme';

interface Source {
  title: string;
  body: string;
  links: { label: string; url: string }[];
}

const SOURCES: Source[] = [
  {
    title: '소비기한 사진 인식 — ExpDate 데이터셋',
    body:
      '사진에서 소비기한을 읽는 모델은 ExpDate 데이터셋으로 학습했어요. ExpDate 는 한국과학기술연구원(KIST)에서 만들었고 ' +
      'CC BY 4.0 라이선스로 공개되어 있어요. 원본 데이터는 앱에 들어 있지 않아요.\n\n' +
      'Seker, A. C., & Ahn, S. C. (2022). A generalized framework for recognition of expiration dates on product ' +
      'packages using fully convolutional networks. Expert Systems with Applications, 203, 117310.',
    links: [
      { label: 'ExpDate', url: 'https://felizang.github.io/expdate/' },
      { label: 'CC BY 4.0', url: 'https://creativecommons.org/licenses/by/4.0/' },
    ],
  },
  {
    title: '요리 추천 — 식품안전나라 조리식품 레시피',
    body: '요리 이름, 재료, 조리 순서, 사진은 식품의약품안전처 식품안전나라의 "조리식품의 레시피 DB" 공공데이터를 사용해요.',
    links: [{ label: '식품안전나라 공공데이터', url: 'https://www.foodsafetykorea.go.kr/api/main.do' }],
  },
  {
    title: '재료 가격 — 참가격 생필품 가격 정보',
    body:
      '장보기 가격은 한국소비자원 참가격의 생필품 가격 정보(공공데이터포털, 이용 제한 없음)를 사용해요. ' +
      '재료마다 해당 상품들의 전국 매장 가격 중간값을 구해, 가장 싼 상품 ~ 비싼 상품 범위로 보여줘요. ' +
      '실제 가격은 매장과 시기에 따라 달라요.',
    links: [{ label: '공공데이터포털', url: 'https://www.data.go.kr/data/15083256/fileData.do' }],
  },
  {
    title: '유튜브 영상 보기',
    body: '요리 카드의 영상 버튼은 유튜브 검색 결과(조회수 순)를 열어요. 유튜브 데이터를 앱에 저장하지 않아요.',
    links: [],
  },
  {
    title: '오픈소스',
    body:
      '날짜 영역 찾기: YOLOX (Apache-2.0, Megvii)\n' +
      '글자 읽기: PaddleOCR (Apache-2.0, PaddlePaddle)\n' +
      '앱: Expo · React Native (MIT)',
    links: [
      { label: 'YOLOX', url: 'https://github.com/Megvii-BaseDetection/YOLOX' },
      { label: 'PaddleOCR', url: 'https://github.com/PaddlePaddle/PaddleOCR' },
    ],
  },
];

export function InfoScreen({ token, onClose }: { token: string; onClose: () => void }) {
  const [reminders, setReminders] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    remindersEnabled().then(setReminders).catch(() => undefined);
  }, []);

  async function toggle(next: boolean) {
    setNote(null);
    if (!next) {
      await disableReminders();
      setReminders(false);
      return;
    }
    const on = await enableReminders(token).catch(() => false);
    setReminders(on);
    if (!on) setNote('알림 권한이 없어서 켜지 못했어요. 폰 설정에서 알림을 허용해 주세요.');
  }

  return (
    <View style={styles.screen}>
      <View style={styles.topBar}>
        <Pressable accessibilityRole="button" onPress={onClose} hitSlop={12}>
          <Text style={styles.close}>닫기</Text>
        </Pressable>
        <Text style={styles.title}>정보</Text>
        <View style={{ width: 32 }} />
      </View>
      <ScrollView contentContainerStyle={styles.content}>
        <Text style={styles.heading}>알림</Text>
        <View style={styles.card}>
          <View style={styles.switchRow}>
            <View style={{ flex: 1 }}>
              <Text style={styles.cardTitle}>매일 아침 {REMINDER_HOUR}시 알림</Text>
              <Text style={styles.body}>그날·다음 날까지 먹어야 하는 음식이 있을 때만 하루 한 번 알려줘요.</Text>
            </View>
            <Switch
              accessibilityLabel="매일 아침 알림"
              value={reminders}
              disabled={!remindersSupported}
              onValueChange={toggle}
              trackColor={{ true: colors.primary, false: colors.line }}
            />
          </View>
          {!remindersSupported && <Text style={styles.note}>알림은 폰 앱에서만 쓸 수 있어요.</Text>}
          {note && <Text style={styles.note}>{note}</Text>}
        </View>

        <Text style={styles.heading}>데이터 출처와 라이선스</Text>
        {SOURCES.map((s) => (
          <View key={s.title} style={styles.card}>
            <Text style={styles.cardTitle}>{s.title}</Text>
            <Text style={styles.body}>{s.body}</Text>
            {s.links.length > 0 && (
              <View style={styles.links}>
                {s.links.map((l) => (
                  <Pressable key={l.url} accessibilityRole="link" onPress={() => Linking.openURL(l.url)}>
                    <Text style={styles.link}>{l.label}</Text>
                  </Pressable>
                ))}
              </View>
            )}
          </View>
        ))}
        <Text style={styles.version}>SoloSafe v0.1</Text>
      </ScrollView>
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
  close: { fontSize: 15, color: colors.sub },
  title: { fontSize: 18, fontWeight: '700', color: colors.text },
  content: { paddingHorizontal: space.lg, gap: space.md, paddingBottom: space.xl, maxWidth: 560, width: '100%', alignSelf: 'center' },
  heading: { fontSize: 17, fontWeight: '700', color: colors.text },
  card: {
    backgroundColor: colors.card,
    borderRadius: radius.md,
    padding: space.md,
    borderWidth: 1,
    borderColor: colors.line,
    gap: space.sm,
  },
  cardTitle: { fontSize: 15, fontWeight: '700', color: colors.text },
  body: { fontSize: 14, color: colors.text, lineHeight: 21 },
  links: { flexDirection: 'row', flexWrap: 'wrap', gap: space.md },
  link: { fontSize: 14, color: colors.primary, fontWeight: '600', textDecorationLine: 'underline' },
  switchRow: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  note: { fontSize: 13, color: colors.sub },
  version: { fontSize: 12, color: colors.sub, textAlign: 'center' },
});
