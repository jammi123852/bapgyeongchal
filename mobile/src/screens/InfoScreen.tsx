// 정보: 알림 설정 + 기기 옮기기(복구 코드) + 데이터 출처·라이선스 표기 (ExpDate CC BY 4.0 표기 의무, 식약처 레시피 출처, 오픈소스).
import { useEffect, useState } from 'react';
import { Linking, Pressable, ScrollView, StyleSheet, Switch, Text, TextInput, View } from 'react-native';

import { ApiError, api } from '../api';
import { IS_DEMO, resetDemo } from '../demo/server';

import {
  REMINDER_HOUR,
  disableReminders,
  enableReminders,
  remindersEnabled,
  remindersSupported,
} from '../reminders';
import { formatFullDate } from '../dates';
import { colors, pillBase, pop, radius, space, stroke } from '../theme';
import { WIDTH, frame, useLayout } from '../layout';
import { newDeviceKey, saveDeviceKey, saveToken } from '../tokenStore';
import { GrowthResearch } from '../components/StoragePanels';

interface Source {
  title: string;
  body: string;
  links: { label: string; url: string }[];
}

const SOURCES: Source[] = [
  {
    title: '식품 보관 기간 — USDA FoodKeeper',
    body:
      '자료: 미국 농무부 FoodKeeper v128 (2018-09-06, CC0)\n' +
      '받은 곳: 인터넷 아카이브 2025-07-02 보관본 (공식 주소 접근 거부)\n' +
      '변경: 없음\n' +
      '미국 권고라 국내 기준과 다를 수 있어요. 냉동 기간은 품질 기준이에요. 포장 표시가 우선이에요.',
    links: [{ label: 'data.gov FoodKeeper', url: 'https://catalog.data.gov/dataset/fsis-foodkeeper-data' }],
  },
  {
    title: '식중독 원인별 특징 — 식약처 · CDC',
    body:
      '잠복기·증상·원인식품·예방요령: 식약처 「2026년 식중독 표준업무 지침」 5장, 식품안전나라 분류표 원문\n' +
      '보관·해동·의료 정보 일부: 미국 CDC 원문',
    links: [{ label: '식약처 지침', url: 'https://www.mfds.go.kr/brd/m_1059/view.do?seq=15309' }, { label: 'CDC', url: 'https://www.cdc.gov/food-safety/prevention/index.html' }],
  },
  {
    title: '연구용 성장 곡선 — CORA (CC0)',
    body:
      '자료: Vila-Brugalla M 외(2025, Int J Food Microbiol) 연어 리스테리아 냉장 성장 측정, doi:10.34810/data2760\n' +
      '쓰는 곳: 정보 화면의 연구용 그래프만 (내 식품 판단에 쓰지 않아요)',
    links: [{ label: 'CORA 데이터', url: 'https://doi.org/10.34810/data2760' }],
  },
  {
    title: '소비기한 사진 인식 — ExpDate 데이터셋',
    body:
      '자료: ExpDate, 한국과학기술연구원(KIST), CC BY 4.0\n' +
      '변경: 소비기한 영역 라벨만 골라 COCO 형식으로 바꿔 날짜 영역 찾기 모델(YOLOX) 학습에 사용, 학습 사진 15%를 검증용으로 분리\n' +
      '원본 사진·라벨은 앱에 없어요. KIST가 이 앱을 보증하지 않아요.\n\n' +
      'Seker, A. C., & Ahn, S. C. (2022). A generalized framework for recognition of expiration dates on product ' +
      'packages using fully convolutional networks. Expert Systems with Applications, 203, 117310.',
    links: [
      { label: 'ExpDate', url: 'https://felizang.github.io/expdate/' },
      { label: 'CC BY 4.0', url: 'https://creativecommons.org/licenses/by/4.0/' },
    ],
  },
  {
    title: '요리 추천 — 식품안전나라 레시피',
    body: '자료: 식약처 식품안전나라 「조리식품의 레시피 DB」 (요리 이름·재료·순서·사진)',
    links: [{ label: '식품안전나라 공공데이터', url: 'https://www.foodsafetykorea.go.kr/api/main.do' }],
  },
  {
    title: '재료 가격 — 참가격',
    body:
      '자료: 한국소비자원 참가격 생필품 가격 (공공데이터포털, 이용 제한 없음)\n' +
      '계산: 상품별 전국 매장 가격 중간값 → 가장 싼 상품 ~ 비싼 상품 범위',
    links: [{ label: '공공데이터포털', url: 'https://www.data.go.kr/data/15083256/fileData.do' }],
  },
  {
    title: '이웃 나눔 — 팀원 프로젝트 “이웃냉장고”',
    body: '팀원 minu2246 의 “이웃냉장고”를 밥경찰 서버·앱으로 다시 만들어 합쳤어요.',
    links: [],
  },
  {
    title: '유튜브 영상 보기',
    body: '영상 버튼은 유튜브 검색 결과(조회수 순)를 열어요. 유튜브 데이터는 저장하지 않아요.',
    links: [],
  },
  {
    title: '오픈소스',
    body:
      '날짜 영역 찾기: YOLOX (Apache-2.0, Megvii)\n' +
      '글자 읽기: PaddleOCR (Apache-2.0, PaddlePaddle)\n' +
      '앱: Expo · React Native (MIT)\n' +
      '글꼴(웹): Wanted Sans (SIL Open Font License 1.1, Wanted Lab)',
    links: [
      { label: 'YOLOX', url: 'https://github.com/Megvii-BaseDetection/YOLOX' },
      { label: 'Wanted Sans', url: 'https://github.com/wanteddev/wanted-sans' },
      { label: 'PaddleOCR', url: 'https://github.com/PaddlePaddle/PaddleOCR' },
    ],
  },
];

function dateText(iso: string): string {
  return formatFullDate(iso);
}

interface Props {
  token: string;
  onClose: () => void;
  onRecovered: (token: string) => void; // 복구 코드로 다른 계정을 이 기기로 옮겨 왔을 때
  onLicenses: () => void; // 오픈소스 고지 전체 화면
}

export function InfoScreen({ token, onClose, onRecovered, onLicenses }: Props) {
  const { wide, tablet } = useLayout(); // PC 웹 폭 단계 (FINAL-1)
  const [reminders, setReminders] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  // 복구 코드: 원문은 만든 직후에만 보인다 (서버는 해시만 저장)
  const [codeMadeAt, setCodeMadeAt] = useState<string | null>(null);
  const [newCode, setNewCode] = useState<string | null>(null);
  const [confirmRemake, setConfirmRemake] = useState(false);
  const [input, setInput] = useState('');
  const [confirmMove, setConfirmMove] = useState(false);
  const [moveBusy, setMoveBusy] = useState(false);
  const [codeNote, setCodeNote] = useState<string | null>(null);

  useEffect(() => {
    remindersEnabled().then(setReminders).catch(() => undefined);
    api
      .recoveryCodeStatus(token)
      .then((s) => setCodeMadeAt(s.exists ? s.created_at : null))
      .catch(() => undefined);
  }, [token]);

  async function makeCode() {
    setCodeNote(null);
    setConfirmRemake(false);
    try {
      const made = await api.createRecoveryCode(token);
      setNewCode(made.recovery_code);
      setCodeMadeAt(made.created_at);
    } catch (e) {
      setCodeNote(e instanceof ApiError ? e.message : '복구 코드를 만들지 못했어요.');
    }
  }

  async function moveHere() {
    setCodeNote(null);
    setMoveBusy(true);
    try {
      // 지금 키는 이 기기의 빈 자동 계정에 묶여 있으므로 새 키를 만들어 옮겨 온 계정에 연결한다
      const key = newDeviceKey();
      const { access_token } = await api.recover(input, key);
      await saveDeviceKey(key);
      await saveToken(access_token);
      onRecovered(access_token);
    } catch (e) {
      setCodeNote(e instanceof ApiError ? e.message : '옮기지 못했어요. 잠시 후 다시 시도해 주세요.');
      setConfirmMove(false);
    } finally {
      setMoveBusy(false);
    }
  }

  async function toggle(next: boolean) {
    setNote(null);
    if (!next) {
      await disableReminders();
      setReminders(false);
      return;
    }
    const on = await enableReminders(token).catch(() => false);
    setReminders(on);
    if (!on) setNote('알림 권한이 필요해요. 폰 설정에서 허용해 주세요.');
  }

  return (
    <View style={styles.screen}>
      <View style={[styles.topBar, frame(WIDTH.reading, wide, tablet)]}>
        <Pressable accessibilityRole="button" onPress={onClose} hitSlop={12} style={styles.closeButton}>
          <Text style={styles.close}>닫기</Text>
        </Pressable>
        <Text style={styles.title}>정보</Text>
        <View style={{ width: 32 }} />
      </View>
      <ScrollView contentContainerStyle={[styles.content, frame(WIDTH.reading, wide, tablet)]}>
        {IS_DEMO && (
          <>
            <Text style={styles.heading}>공개 체험판</Text>
            <View style={styles.card}>
              <Text style={styles.body}>
                서버 없이 이 브라우저 안에서만 돌아가는 체험판이에요. 넣은 내용은 이 브라우저에만 저장되고, 레시피는 밥경찰 자체
                레시피 40개만 들어 있어요. 이웃 나눔의 이웃은 체험용 가상 인물이에요. 사진 읽기·알림·기기 옮기기는 실제 앱에서만 돼요.
              </Text>
              <Pressable
                accessibilityRole="button"
                onPress={() => {
                  resetDemo();
                  if (typeof window !== 'undefined') window.location.reload();
                }}
                style={styles.demoReset}
              >
                <Text style={styles.demoResetText}>체험판 처음으로 되돌리기</Text>
              </Pressable>
            </View>
          </>
        )}
        <Text style={styles.heading}>알림</Text>
        <View style={styles.card}>
          <View style={styles.switchRow}>
            <View style={{ flex: 1 }}>
              <Text style={styles.cardTitle}>매일 아침 {REMINDER_HOUR}시 알림</Text>
              <Text style={styles.body}>기한이 오늘·내일인 음식이 있을 때만 알려요.</Text>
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

        <Text style={styles.heading}>기기 옮기기</Text>
        <View style={styles.card}>
          <Text style={styles.cardTitle}>복구 코드</Text>
          <Text style={styles.body}>
            로그인 없이 이 기기에 냉장고가 저장돼요. 앱을 지우거나 폰을 바꿀 때 복구 코드를 입력하면 같은 냉장고를 이어서 써요.
            다른 사람에게 알려주지 마세요.
          </Text>
          {newCode ? (
            <View style={styles.codeBox}>
              <Text selectable style={styles.code} accessibilityLabel={`복구 코드 ${newCode}`}>
                {newCode}
              </Text>
              <Text style={styles.note}>지금만 보여요. 사진을 찍거나 적어 두세요.</Text>
            </View>
          ) : codeMadeAt ? (
            <Text style={styles.note}>{dateText(codeMadeAt)}에 만든 코드가 있어요. 잊었다면 새로 만드세요.</Text>
          ) : null}
          {codeMadeAt && !confirmRemake ? (
            <Pressable accessibilityRole="button" onPress={() => setConfirmRemake(true)} style={styles.secondary}>
              <Text style={styles.secondaryText}>새 복구 코드 만들기</Text>
            </Pressable>
          ) : codeMadeAt ? (
            <View style={styles.confirmRow}>
              <Text style={[styles.note, { flex: 1 }]}>새로 만들면 예전 코드는 쓸 수 없어요.</Text>
              <Pressable accessibilityRole="button" onPress={makeCode} style={styles.primary}>
                <Text style={styles.primaryText}>새로 만들기</Text>
              </Pressable>
              <Pressable accessibilityRole="button" onPress={() => setConfirmRemake(false)} hitSlop={8}>
                <Text style={styles.cancel}>취소</Text>
              </Pressable>
            </View>
          ) : (
            <Pressable accessibilityRole="button" onPress={makeCode} style={styles.primary}>
              <Text style={styles.primaryText}>복구 코드 만들기</Text>
            </Pressable>
          )}
        </View>
        <View style={styles.card}>
          <Text style={styles.cardTitle}>다른 기기의 냉장고 가져오기</Text>
          <TextInput
            value={input}
            onChangeText={(t) => {
              setInput(t);
              setConfirmMove(false);
              setCodeNote(null);
            }}
            placeholder="XXXX-XXXX-XXXX-XXXX"
            autoCapitalize="characters"
            autoCorrect={false}
            accessibilityLabel="복구 코드 입력"
            style={styles.input}
          />
          {!confirmMove ? (
            <Pressable
              accessibilityRole="button"
              disabled={input.replace(/[\s-]/g, '').length < 16}
              onPress={() => setConfirmMove(true)}
              style={[styles.secondary, input.replace(/[\s-]/g, '').length < 16 && { opacity: 0.4 }]}
            >
              <Text style={styles.secondaryText}>이 기기로 가져오기</Text>
            </Pressable>
          ) : (
            <View style={styles.confirmCol}>
              <Text style={styles.note}>
                이 기기의 지금 냉장고는 안 보이게 되고, 예전 기기에서는 가져온 냉장고가 안 보여요.
              </Text>
              <View style={styles.confirmRow}>
                <Pressable accessibilityRole="button" disabled={moveBusy} onPress={moveHere} style={styles.primary}>
                  <Text style={styles.primaryText}>{moveBusy ? '가져오는 중…' : '가져오기'}</Text>
                </Pressable>
                <Pressable accessibilityRole="button" onPress={() => setConfirmMove(false)} hitSlop={8}>
                  <Text style={styles.cancel}>취소</Text>
                </Pressable>
              </View>
            </View>
          )}
          {codeNote && <Text style={styles.error}>{codeNote}</Text>}
        </View>

        <Text style={styles.heading}>연구용 자료</Text>
        <GrowthResearch />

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
        <Pressable accessibilityRole="button" onPress={onLicenses} style={styles.secondary}>
          <Text style={styles.secondaryText}>오픈소스 고지 전체 보기</Text>
        </Pressable>
        <Text style={styles.version}>밥경찰 v0.1</Text>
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
  close: { fontSize: 14, fontWeight: '700', color: colors.text },
  closeButton: { ...pillBase, minHeight: 38, paddingHorizontal: space.md },
  title: { fontSize: 20, fontWeight: '800', color: colors.text, letterSpacing: -0.3 },
  content: { paddingHorizontal: space.lg, gap: space.md, paddingBottom: space.xl, maxWidth: 560, width: '100%', alignSelf: 'center' },
  heading: { fontSize: 17, fontWeight: '800', color: colors.text, alignSelf: 'flex-start', backgroundColor: colors.memo, paddingHorizontal: space.sm, borderRadius: radius.sm, overflow: 'hidden' },
  demoReset: {
    minHeight: 44,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.danger,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.md,
  },
  demoResetText: { fontSize: 14, fontWeight: '700', color: colors.danger },
  card: {
    backgroundColor: colors.card,
    borderRadius: radius.md,
    padding: space.md,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    ...pop,
    gap: space.sm,
  },
  cardTitle: { fontSize: 15, fontWeight: '700', color: colors.text },
  body: { fontSize: 14, color: colors.text, lineHeight: 21 },
  links: { flexDirection: 'row', flexWrap: 'wrap', gap: space.md },
  link: { fontSize: 14, color: colors.primary, fontWeight: '600', textDecorationLine: 'underline' },
  switchRow: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  note: { fontSize: 14, color: colors.text, lineHeight: 21 },
  version: { fontSize: 12, color: colors.sub, textAlign: 'center' },
  codeBox: { backgroundColor: colors.soft, borderRadius: radius.sm, padding: space.md, gap: space.xs },
  code: { fontSize: 20, fontWeight: '700', letterSpacing: 1, color: colors.text, fontFamily: 'monospace' },
  primary: {
    alignSelf: 'flex-start',
    backgroundColor: colors.primary,
    borderRadius: radius.pill,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    ...pop,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
  },
  primaryText: { color: colors.primaryText, fontSize: 14, fontWeight: '600' },
  secondary: {
    alignSelf: 'flex-start',
    borderWidth: 1,
    borderColor: colors.outline,
    borderRadius: radius.pill,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
  },
  secondaryText: { color: colors.primary, fontSize: 14, fontWeight: '600' },
  confirmRow: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  confirmCol: { gap: space.sm },
  cancel: { fontSize: 14, color: colors.sub },
  error: { fontSize: 13, color: colors.danger },
  input: {
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    borderRadius: radius.sm,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    fontSize: 16,
    letterSpacing: 1,
    color: colors.text,
    backgroundColor: colors.bg,
  },
});
