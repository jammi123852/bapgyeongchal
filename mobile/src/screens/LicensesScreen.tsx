// 오픈소스 고지: 앱에 함께 들어가는 패키지(라이선스 전문), 서버에서 쓰는 패키지(이름·라이선스), 모델.
// 목록은 scripts/collect_licenses.py 로 만든 src/licenses.json (손으로 고치지 않는다).
import { useState } from 'react';
import { Linking, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import licenses from '../licenses.json';
import { colors, font, pillBase, radius, space, stroke } from '../theme';
import { WIDTH, frame, useLayout } from '../layout';

interface AppRow {
  name: string;
  version: string;
  license: string;
  text: string | null;
  repo: string | null;
}

interface ServerRow {
  name: string;
  version: string;
  license: string;
  where: string;
}

interface ModelRow {
  name: string;
  version: string;
  license: string;
  url: string;
}

const APP = licenses.app as AppRow[];
const SERVER = licenses.server as ServerRow[];
const MODELS = licenses.models as ModelRow[];
const TEXTS = licenses.texts as Record<string, string>;

// LICENSE 파일은 80자에서 강제로 줄을 바꿔 두어 좁은 화면에서 어색하게 끊긴다 → 문단 안 줄바꿈만 이어 붙인다
function reflow(text: string): string {
  return text
    .split(/\n\s*\n/)
    .map((p) => p.replace(/\s*\n\s*/g, ' ').trim())
    .join('\n\n');
}

// 'git+https://…/x.git' → 'https://…/x'
function repoUrl(repo: string): string {
  return repo.replace(/^git\+/, '').replace(/\.git$/, '');
}

interface Props {
  onClose: () => void;
}

export function LicensesScreen({ onClose }: Props) {
  const { wide, tablet } = useLayout(); // PC 웹 폭 단계 (FINAL-1)
  // 라이선스 전문은 길어서 누른 패키지만 펼친다
  const [open, setOpen] = useState<string | null>(null);

  return (
    <View style={styles.screen}>
      <View style={[styles.topBar, frame(WIDTH.reading, wide, tablet)]}>
        <Pressable accessibilityRole="button" onPress={onClose} hitSlop={12} style={styles.closeButton}>
          <Text style={styles.close}>닫기</Text>
        </Pressable>
        <Text style={styles.title}>오픈소스 고지</Text>
        <View style={{ width: 32 }} />
      </View>
      <ScrollView contentContainerStyle={[styles.content, frame(WIDTH.reading, wide, tablet)]}>
        <Text style={styles.note}>
          밥경찰은 아래 오픈소스를 사용해요. 각 저작권자와 라이선스 조건을 따릅니다. 목록 기준일 {licenses.generated}.
        </Text>

        <Text style={styles.heading}>앱에 들어 있는 오픈소스 {APP.length}개</Text>
        <View style={styles.card}>
          {APP.map((r, i) => {
            const key = `${r.name}@${r.version}`;
            const expanded = open === key;
            return (
              <View key={key} style={[styles.row, i > 0 && styles.rowLine]}>
                <Pressable
                  accessibilityRole="button"
                  accessibilityState={{ expanded }}
                  aria-expanded={expanded}
                  accessibilityLabel={`${r.name} ${r.version}, ${r.license}, 라이선스 전문 ${expanded ? '접기' : '보기'}`}
                  onPress={() => setOpen(expanded ? null : key)}
                  style={styles.rowHead}
                >
                  <Text style={styles.name} numberOfLines={1}>
                    {r.name} <Text style={styles.version}>{r.version}</Text>
                  </Text>
                  <Text style={styles.license}>{r.license}</Text>
                </Pressable>
                {expanded &&
                  (r.text ? (
                    <Text style={styles.fullText} selectable>
                      {reflow(TEXTS[r.text])}
                    </Text>
                  ) : r.repo ? (
                    <Pressable accessibilityRole="link" onPress={() => Linking.openURL(repoUrl(r.repo!))}>
                      <Text style={styles.link}>라이선스 전문: 저장소에서 보기</Text>
                    </Pressable>
                  ) : null)}
              </View>
            );
          })}
        </View>

        <Text style={styles.heading}>모델·데이터베이스</Text>
        <View style={styles.card}>
          {MODELS.map((m, i) => (
            <View key={m.name} style={[styles.row, i > 0 && styles.rowLine]}>
              <Text style={styles.name}>{m.name}</Text>
              <Text style={styles.license}>
                {m.license} · {m.version}
              </Text>
              <Pressable accessibilityRole="link" onPress={() => Linking.openURL(m.url)}>
                <Text style={styles.link}>{m.url.replace(/^https:\/\//, '')}</Text>
              </Pressable>
            </View>
          ))}
        </View>

        <Text style={styles.heading}>서버에서 쓰는 오픈소스 {SERVER.length}개</Text>
        <Text style={styles.note}>서버 안에서만 실행되고 앱에는 들어 있지 않아요. 수정하지 않고 사용해요.</Text>
        <View style={styles.card}>
          {SERVER.map((r, i) => (
            <View key={`${r.name}@${r.version}`} style={[styles.serverRow, i > 0 && styles.rowLine]}>
              <Text style={styles.serverName} numberOfLines={1}>
                {r.name} <Text style={styles.version}>{r.version}</Text>
              </Text>
              <Text style={styles.serverLicense} numberOfLines={2}>
                {r.license}
              </Text>
            </View>
          ))}
        </View>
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
  heading: { fontSize: 17, fontWeight: '700', color: colors.text },
  note: { fontSize: 14, color: colors.text, lineHeight: 21 },
  card: {
    backgroundColor: colors.card,
    borderRadius: radius.md,
    paddingHorizontal: space.md,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
  },
  row: { paddingVertical: space.sm, gap: space.xs },
  rowLine: { borderTopWidth: 1, borderTopColor: colors.line },
  rowHead: { minHeight: 44, justifyContent: 'center', gap: 2 },
  name: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  version: { fontSize: font.xs, fontWeight: '400', color: colors.sub, fontVariant: ['tabular-nums'] },
  license: { fontSize: font.xs, color: colors.sub },
  fullText: { fontSize: font.xs, color: colors.text, lineHeight: 18 },
  link: { fontSize: font.sm, color: colors.primary, fontWeight: '600', textDecorationLine: 'underline' },
  serverRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: space.md, paddingVertical: space.sm },
  serverName: { flex: 1, fontSize: font.sm, color: colors.text },
  serverLicense: { flexShrink: 1, maxWidth: '45%', fontSize: font.xs, color: colors.sub, textAlign: 'right' },
});
