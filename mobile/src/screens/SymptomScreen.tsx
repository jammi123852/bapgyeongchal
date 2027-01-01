// 배 아파요: 식후 불편감을 기록하면 그 전 3일 안에 먹은 음식 중 확인해 볼 만한 음식을 보여준다.
// 민감정보라 별도 동의가 있어야 쓰고, 끄면 기록을 전부 지운다. 결과는 진단이 아니다 (서버 고정 문구 표시).
// 2026-11-27 M1: 증상 시작 시각(정확/대략/모름)·없었던 증상·1~5단계 강도를 받고, 공식 잠복기 기준 최대 10일 식사 기록을
// 따로 비교한 결과(M1Result)를 기존 3일 결과 위에 보여 준다. 기존 3일 결과(M0)는 그대로 남긴다.
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';

import { ApiError, M12Result as M12Data, M11Result as M11Data, MealRecordCheck, M1Result as M1Data, M1Sources, ProfileItem, SymptomCheck, SymptomLog, SymptomType, TimelineItem, api } from '../api';
import { M11Panel } from '../components/M11Panel';
import { M12Panel } from '../components/M12Panel';
import { OnsetPicker, WhenValue } from '../components/WhenPicker';
import { M1Result } from '../components/M1Result';
import { SymptomOverview } from '../components/SymptomOverview';
import { formatMonthDayTime } from '../dates';
import { colors, pillBase, pop, radius, space, stroke } from '../theme';
import { WIDTH, frame, useLayout } from '../layout';
import { Basis } from '../components/Basis';

interface Props {
  token: string;
  onClose: () => void;
  onUnauthorized: () => void;
  onMeal: () => void; // 먹은 것 기록 화면
  refreshKey?: number; // QA-01: 먹은 것 화면에서 돌아올 때 1씩 늘어난다 → 결과만 다시 불러오고 입력 중인 내용은 그대로 둔다
}

const SYMPTOMS: { value: SymptomType; label: string }[] = [
  { value: 'STOMACH_PAIN', label: '복통' },
  { value: 'DIARRHEA', label: '설사' },
  { value: 'VOMITING', label: '구토' },
  { value: 'NAUSEA', label: '메스꺼움' },
  { value: 'RASH', label: '두드러기·가려움' },
  { value: 'HEARTBURN', label: '속쓰림' },
  { value: 'FEVER', label: '발열' },
  { value: 'BLOODY_STOOL', label: '혈변' },
  { value: 'BLOATING', label: '복부팽만' },
  { value: 'OTHER', label: '기타' },
];
const SYMPTOM_LABEL = Object.fromEntries(SYMPTOMS.map((s) => [s.value, s.label])) as Record<SymptomType, string>;

const WHEN: { hours: number; label: string }[] = [
  { hours: 0, label: '지금' },
  { hours: 3, label: '3시간 전' },
  { hours: 6, label: '6시간 전' },
  { hours: 12, label: '12시간 전' },
  { hours: 24, label: '어제' },
  { hours: 48, label: '2일 전' },
  { hours: 72, label: '3일 전' },
  { hours: 120, label: '5일 전' },
  { hours: 168, label: '7일 전' },
];

// M1: 1~5단계 강도 (기록·변화 확인용. 원인 가능성 가중치로 쓰지 않는다)
const SEVERITY5 = [
  { value: 1, label: '1 아주 약함' },
  { value: 2, label: '2 약함' },
  { value: 3, label: '3 보통' },
  { value: 4, label: '4 심함' },
  { value: 5, label: '5 아주 심함' },
];
const PRECISION = [
  { value: 'EXACT', label: '정확해요' },
  { value: 'APPROX', label: '대략이에요 (앞뒤 3시간)' },
  { value: 'UNKNOWN', label: '모르겠어요' },
] as const;
type Precision = (typeof PRECISION)[number]['value'];
type Mark = 'yes' | 'no';

const pad = (n: number) => String(n).padStart(2, '0');
function localText(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
function parseLocal(text: string): Date | null {
  const m = /^(\d{4})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{2})$/.exec(text.trim());
  if (!m) return null;
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]), Number(m[5]));
  return Number.isNaN(d.getTime()) || d.getMonth() !== Number(m[2]) - 1 ? null : d;
}

const SEVERITY = [
  { value: 1, label: '약함' },
  { value: 2, label: '보통' },
  { value: 3, label: '심함' },
];

const LEVEL_STYLE = {
  높음: { bg: colors.warnSoft, fg: colors.warn },
  보통: { bg: colors.soft, fg: colors.primary },
  낮음: { bg: colors.bg, fg: colors.sub },
} as const;

function when(iso: string): string {
  return formatMonthDayTime(iso);
}

// 여럿 고르는 칩은 checkbox, 하나만 고르는 칩은 radio (스크린리더가 선택 방식을 읽도록)
function Chip({ label, on, onPress, multi = false }: { label: string; on: boolean; onPress: () => void; multi?: boolean }) {
  return (
    <Pressable
      accessibilityRole={multi ? 'checkbox' : 'radio'}
      accessibilityState={{ checked: on }}
      aria-checked={on}
      onPress={onPress}
      style={[styles.chip, on && styles.chipOn]}
    >
      <Text style={[styles.chipText, on && styles.chipTextOn]}>{on ? `✓ ${label}` : label}</Text>
    </Pressable>
  );
}

export function SymptomScreen({ token, onClose, onUnauthorized, onMeal, refreshKey = 0 }: Props) {
  const { wide, tablet } = useLayout();
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [picked, setPicked] = useState<SymptomType[]>([]);
  const [marks, setMarks] = useState<Partial<Record<SymptomType, Mark>>>({}); // 미입력 / 있음 / 없음
  // M1.3: 증상 시작 때는 버튼으로(방금·1~3시간 전·오늘 아침…·기억나지 않아요). 시간대는 구간 그대로 저장
  const [onset, setOnset] = useState<WhenValue | null>({ precision: 'NOW', label: '방금' });
  const [m12Mode, setM12Mode] = useState<'simple' | 'detail'>('simple');
  const [showLegacy, setShowLegacy] = useState(false);
  const [showDetail, setShowDetail] = useState(false); // FINAL-2 기존 분석 펼치기
  const scrollRef = useRef<ScrollView>(null); // FINAL-2: 폰에서 결과를 열면 결과(위쪽)가 보이게 맨 위로
  const [severity5, setSeverity5] = useState(3);
  const [showMore, setShowMore] = useState(false);
  const [contact, setContact] = useState<'YES' | 'NO' | 'UNKNOWN' | null>(null);
  const [ongoing, setOngoing] = useState<boolean | null>(null);
  const [giHours, setGiHours] = useState('');
  const [m1, setM1] = useState<M1Data | null>(null);
  const [m11, setM11] = useState<M11Data | null>(null);
  const [m12, setM12] = useState<M12Data | null>(null);
  const [mealChecks, setMealChecks] = useState<MealRecordCheck[]>([]);
  const [m11Id, setM11Id] = useState<string | null>(null);
  const [timeline, setTimeline] = useState<TimelineItem[]>([]);
  const [sources, setSources] = useState<M1Sources | null>(null);
  const [hoursAgo, setHoursAgo] = useState(0);
  const [severity, setSeverity] = useState(2);
  const [result, setResult] = useState<SymptomCheck | null>(null);
  const [history, setHistory] = useState<SymptomLog[]>([]);
  // 내 기록에서 반복된 특징 / 알레르기 설정
  const [profileItems, setProfileItems] = useState<ProfileItem[]>([]);
  const [allergenOptions, setAllergenOptions] = useState<{ code: string; label: string }[]>([]);
  const [allergens, setAllergens] = useState<string[]>([]);
  const [showAllergy, setShowAllergy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirmOff, setConfirmOff] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fail = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) onUnauthorized();
      else setError(e instanceof ApiError ? e.message : '잠시 후 다시 시도해 주세요.');
    },
    [onUnauthorized],
  );

  const loadHistory = useCallback(() => {
    api.listSymptoms(token).then(setHistory).catch(() => setHistory([]));
    api.symptomProfile(token).then(setProfileItems).catch(() => setProfileItems([]));
  }, [token]);

  // QA-01: 냉장고 밖 음식 기록을 마치고 돌아오면 같은 증상 사건의 상세 분석도 다시 계산한다(종합 결과는 key 로 다시 불러옴)
  useEffect(() => {
    if (!refreshKey || !m11Id || !m12) return;
    api.symptomM12(token, m11Id, 'detail').then(setM12).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshKey]);
  useEffect(() => {
    api.allergenOptions().then(setAllergenOptions).catch(() => undefined);
    api.myAllergens(token).then((a) => setAllergens(a.allergens)).catch(() => undefined);
  }, [token]);

  async function toggleAllergen(code: string) {
    const next = allergens.includes(code) ? allergens.filter((c) => c !== code) : [...allergens, code];
    setAllergens(next);
    try {
      setAllergens((await api.setAllergens(token, next)).allergens);
    } catch (e) {
      fail(e);
    }
  }

  useEffect(() => {
    api
      .symptomConsent(token)
      .then((c) => {
        setEnabled(c.enabled);
        if (c.enabled) loadHistory();
      })
      .catch(fail);
  }, [token, loadHistory, fail]);

  async function agree() {
    setError(null);
    try {
      await api.giveSymptomConsent(token);
      setEnabled(true);
      loadHistory();
    } catch (e) {
      fail(e);
    }
  }

  async function turnOff() {
    setError(null);
    try {
      await api.withdrawSymptomConsent(token);
      setEnabled(false);
      setResult(null);
      setM11(null);
      setM12(null);
      setHistory([]);
      setConfirmOff(false);
    } catch (e) {
      fail(e);
    }
  }

  function loadM1(id: string) {
    // M1 은 추가 정보다. 실패해도(예: 체험판) 기존 3일 결과는 그대로 보여 준다
    Promise.all([api.symptomM1(token, id), api.symptomTimeline(token, id)])
      .then(([r, t]) => {
        setM1(r);
        setTimeline(t);
      })
      .catch(() => {
        setM1(null);
        setTimeline([]);
      });
    // M1.1 도 추가 정보다. 실패해도(체험판 등) 기존 결과는 그대로 보여 준다
    setM11Id(id);
    // M1.2 를 먼저 쓰고, 안 되면(옛 서버·체험판) M1.1 로 보여 준다
    Promise.all([api.symptomM12(token, id, 'simple'), api.mealRecords(token)])
      .then(([r, recs]) => {
        setM12(r);
        setM11(null);
        setMealChecks(recs);
      })
      .catch(() => {
        setM12(null);
        Promise.all([api.symptomM11(token, id), api.mealRecords(token)])
          .then(([r, recs]) => {
            setM11(r);
            setMealChecks(recs);
          })
          .catch(() => {
            setM11(null);
            setMealChecks([]);
          });
      });
  }

  async function submit() {
    setError(null);
    const present = (Object.keys(marks) as SymptomType[]).filter((k) => marks[k] === 'yes');
    const absent = (Object.keys(marks) as SymptomType[]).filter((k) => marks[k] === 'no');
    const nowIso = new Date().toISOString();
    const onsetBody =
      !onset || onset.precision === 'NOW'
        ? { onset_at: nowIso, onset_precision: 'EXACT' as const }
        : onset.precision === 'EXACT'
          ? { onset_at: onset.at, onset_precision: 'EXACT' as const }
          : onset.precision === 'RANGE'
            ? { onset_at: null, onset_precision: 'APPROX' as const, onset_from: onset.earliest, onset_to: onset.latest }
            : { onset_at: null, onset_precision: 'UNKNOWN' as const };
    if (present.length === 0) {
      setError('있었던 증상을 하나 이상 골라 주세요.');
      return;
    }
    const gi = giHours.trim() === '' ? null : Number(giHours);
    if (gi !== null && (!Number.isInteger(gi) || gi < 0 || gi > 720)) {
      setError('구토·설사가 이어진 시간은 0~720 사이 숫자(시간)로 적어 주세요.');
      return;
    }
    setBusy(true);
    try {
      const res = await api.reportSymptomM1(token, {
        symptoms: present, absent_symptoms: absent, severity: severity5, severity_scale: 5,
        ...onsetBody, onset_window_hours: 0,
        contact_with_sick: contact, ongoing, gi_duration_hours: gi,
      });
      setResult(res);
      loadM1(res.symptom.id);
      scrollRef.current?.scrollTo({ y: 0, animated: true });
      setPicked([]);
      setMarks({});
      setOnset({ precision: 'NOW', label: '방금' });
      setM12Mode('simple');
      loadHistory();
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  }

  // PC: 들어오면 가장 최근 기록의 분석을 오른쪽에 바로 보여 준다 (클릭 수 줄이기, FINAL-1)
  const [autoOpened, setAutoOpened] = useState(false);
  useEffect(() => {
    if (wide && !autoOpened && history.length > 0 && !result && !m11Id) {
      setAutoOpened(true);
      open(history[0]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wide, history, autoOpened]);

  async function open(log: SymptomLog) {
    setError(null);
    try {
      setResult(await api.checkSymptom(token, log.id));
      loadM1(log.id);
      scrollRef.current?.scrollTo({ y: 0, animated: true });
    } catch (e) {
      fail(e);
    }
  }

  async function remove(log: SymptomLog) {
    setError(null);
    try {
      await api.deleteSymptom(token, log.id);
      if (result?.symptom.id === log.id) setResult(null);
      loadHistory();
    } catch (e) {
      fail(e);
    }
  }

  function toggle(value: SymptomType) {
    setPicked((p) => (p.includes(value) ? p.filter((v) => v !== value) : [...p, value]));
  }

  let body;
  if (enabled === null) {
    body = <ActivityIndicator style={{ marginTop: space.xl }} color={colors.primary} />;
  } else if (!enabled) {
    body = (
      <View style={styles.card}>
        <Text style={styles.cardTitle}>불편감 기록 사용 동의</Text>
        <Text style={styles.body}>
          배가 아프거나 탈이 났을 때 기록하면, 그 전 3일 안에 냉장고 앱에서 먹은 음식 중 확인해 볼 만한 음식을 보여줘요.
        </Text>
        <Text style={styles.body}>
          • 저장하는 것: 증상 종류, 정도, 시작 시각만 (메모는 받지 않아요){'\n'}
          • 건강 관련 정보라 이 동의가 있을 때만 저장해요{'\n'}
          • 언제든 끌 수 있고, 끄면 기록이 모두 지워져요{'\n'}
          • 의학적 진단이 아니에요
        </Text>
        <Pressable accessibilityRole="button" onPress={agree} style={styles.primary}>
          <Text style={styles.primaryText}>동의하고 사용하기</Text>
        </Pressable>
      </View>
    );
  } else {
    const analysis = (
      <>
        {/* FINAL-2: 종합 결과를 먼저. 기존 분석(식사 이력·C8·원인별 비교·타임라인)은 아래 '상세 분석'에 그대로 */}
        {m11Id && <SymptomOverview key={m11Id} token={token} symptomId={m11Id} onAddMeal={onMeal} refreshKey={refreshKey} />}
        {m11Id && (
          <Pressable accessibilityRole="button" accessibilityState={{ expanded: showDetail }} onPress={() => setShowDetail(!showDetail)} style={styles.secondary}>
            <Text style={styles.secondaryText}>{showDetail ? '상세 분석 접기' : '상세 분석 보기 (식사 이력·원인별 비교표·질문·타임라인)'}</Text>
          </Pressable>
        )}
        {(showDetail || !m11Id) && (<>
        {m12 && m11Id && (
          <M12Panel
            token={token}
            symptomId={m11Id}
            result={m12}
            records={mealChecks}
            mode={m12Mode}
            onDetail={() => {
              setM12Mode('detail');
              api.symptomM12(token, m11Id, 'detail').then(setM12).catch(() => undefined);
            }}
            onChange={(r, recs) => {
              setM12(r);
              if (recs) setMealChecks(recs);
              api.symptomTimeline(token, m11Id).then(setTimeline).catch(() => undefined);
            }}
          />
        )}
        {!m12 && m11 && m11Id && (
          <M11Panel
            token={token}
            symptomId={m11Id}
            result={m11}
            records={mealChecks}
            onChange={(r, recs) => {
              setM11(r);
              if (recs) setMealChecks(recs);
              api.symptomTimeline(token, m11Id).then(setTimeline).catch(() => undefined);
            }}
          />
        )}
        {(m1 || result) && (m12 || m11) && (
          <Pressable accessibilityRole="button" accessibilityState={{ expanded: showLegacy }} onPress={() => setShowLegacy(!showLegacy)} style={styles.secondary}>
            <Text style={styles.secondaryText}>{showLegacy ? '타임라인·요약·이전 분석 접기' : '식사·증상 타임라인 · 기록 요약 공유 · 이전 분석 화면 보기'}</Text>
          </Pressable>
        )}
        {m1 && (showLegacy || !(m12 || m11)) && (
          <M1Result
            hideRedFlags={!!m11 || !!m12}
            result={m1}
            timeline={timeline}
            sources={sources}
            onLoadSources={() => api.m1Sources().then(setSources).catch(() => undefined)}
          />
        )}
        {result && (showLegacy || !(m12 || m11)) && (
          <View style={styles.card}>
            <Text style={styles.cardTitle}>{m1 ? '기존 확인 (최근 3일, 보관·특징 규칙)' : '원인 후보'}</Text>
            <Text style={styles.note}>
              {when(result.window_start)} ~ {when(result.symptom.occurred_at)} 먹은 음식
            </Text>
            {result.suspects.length === 0 ? (
              <Text style={styles.body}>기록한 음식이 없어요. 밖에서 먹은 건 '먹은 것'에 적어 주세요.</Text>
            ) : (
              result.suspects.map((s) => (
                <View key={s.item_id} style={styles.suspect}>
                  <View style={styles.suspectHead}>
                    {s.rank <= 3 && <Text style={styles.rank}>{s.rank}</Text>}
                    <Text style={styles.suspectName}>{s.name}</Text>
                    <View style={[styles.badge, { backgroundColor: LEVEL_STYLE[s.level].bg }]}>
                      <Text style={[styles.badgeText, { color: LEVEL_STYLE[s.level].fg }]}>확인 {s.level}</Text>
                    </View>
                  </View>
                  <Text style={styles.note}>
                    {s.hours_before === 0 ? '1시간 안에 먹음' : `${s.hours_before}시간 전에 먹음`}
                    {s.times_eaten > 1 ? `, ${s.times_eaten}번 먹음` : ''}
                    {s.source === 'meal' ? (s.dining_type === 'DINING_OUT' ? ', 외식·배달' : ', 먹은 것 기록') : ', 냉장고 재료'}
                  </Text>
                  {s.reasons.map((r) => (
                    <Text key={r.code} style={styles.reason}>
                      • {r.text}
                    </Text>
                  ))}
                  {s.advice && <Text style={styles.advice}>{s.advice}</Text>}
                  {s.rank <= 3 &&
                    s.notes.map((n) => (
                      <Text key={n} style={styles.noteLine}>
                        알아두기: {n}
                      </Text>
                    ))}
                </View>
              ))
            )}
            <View style={styles.plan}>
              <Text style={styles.cardTitle}>증상 {result.care_day}일째 할 일</Text>
              {result.care.map((c) => (
                <Text key={c} style={styles.reason}>
                  • {c}
                </Text>
              ))}
            </View>
            <View style={[styles.care, ((result.symptom.severity_scale ?? 3) === 5 ? result.symptom.severity >= 4 : result.symptom.severity === 3) && styles.careStrong]}>
              <Text style={styles.careText}>{result.seek_care}</Text>
            </View>
            <Basis items={[result.notice]} />
          </View>
        )}

        </>)}
      </>
    );
    const inputs = (
      <>
        <View style={[styles.card, styles.flagCard]} accessibilityLabel="먼저 확인해 주세요">
          <Text style={styles.cardTitle}>먼저 확인해 주세요</Text>
          <Text style={styles.body}>아래에 해당하면 식사 기록 정리보다 의료기관 상담이 먼저예요.</Text>
          <View style={styles.chips}>
            <Chip multi label="피가 섞인 변이 나와요" on={marks.BLOODY_STOOL === 'yes'}
              onPress={() => setMarks((m) => ({ ...m, BLOODY_STOOL: m.BLOODY_STOOL === 'yes' ? undefined : 'yes' }))} />
            <Chip multi label="설사가 3일 넘게 계속돼요" on={giHours !== '' && Number(giHours) > 72}
              onPress={() => {
                if (giHours !== '' && Number(giHours) > 72) setGiHours('');
                else { setGiHours('73'); setMarks((m) => ({ ...m, DIARRHEA: 'yes' })); }
              }} />
          </View>
        </View>

        <View style={styles.card}>
          <Text style={styles.cardTitle}>어떤 증상이 있나요? (여러 개 선택)</Text>
          <Text style={styles.body}>고르지 않은 증상은 '모름'으로 둬요(없다는 뜻 아님).</Text>
          <View style={styles.chips}>
            {SYMPTOMS.filter((s) => s.value !== 'BLOODY_STOOL').map((s) => {
              const on = marks[s.value] === 'yes';
              return (
                <Chip key={s.value} multi label={s.label} on={on}
                  onPress={() => setMarks((m) => ({ ...m, [s.value]: on ? undefined : 'yes' }))} />
              );
            })}
          </View>
          <Text style={styles.label}>언제부터 아팠나요?</Text>
          <OnsetPicker value={onset} onChange={setOnset} />
          <Pressable accessibilityRole="button" accessibilityState={{ expanded: showMore }} onPress={() => setShowMore(!showMore)} style={styles.allergyHead}>
            <Text style={styles.label}>더 기록하기 (선택)</Text>
            <Text style={styles.secondaryText}>{showMore ? '접기' : '펼치기'}</Text>
          </Pressable>
          {showMore && (
            <>
              <Text style={styles.label}>강도 (1~5, 기본 3)</Text>
              <View style={styles.chips} accessibilityRole="radiogroup" accessibilityLabel="강도">
                {SEVERITY5.map((sv) => (
                  <Chip key={sv.value} label={sv.label} on={severity5 === sv.value} onPress={() => setSeverity5(sv.value)} />
                ))}
              </View>
              <Text style={styles.label}>없었던 증상 (확실히 없었던 것만)</Text>
              <View style={styles.chips}>
                {SYMPTOMS.filter((sv) => marks[sv.value] !== 'yes').map((sv) => (
                  <Chip key={sv.value} multi label={`${sv.label} 없었음`} on={marks[sv.value] === 'no'}
                    onPress={() => setMarks((m) => ({ ...m, [sv.value]: m[sv.value] === 'no' ? undefined : 'no' }))} />
                ))}
              </View>
              <Text style={styles.label}>최근 비슷한 증상이 있는 사람과 지냈나요?</Text>
              <View style={styles.chips} accessibilityRole="radiogroup" accessibilityLabel="접촉 여부">
                {(['YES', 'NO', 'UNKNOWN'] as const).map((v) => (
                  <Chip key={v} label={{ YES: '예', NO: '아니오', UNKNOWN: '모름' }[v]} on={contact === v} onPress={() => setContact(contact === v ? null : v)} />
                ))}
              </View>
              <Text style={styles.label}>지금도 증상이 계속되나요?</Text>
              <View style={styles.chips} accessibilityRole="radiogroup" accessibilityLabel="지속 여부">
                <Chip label="계속돼요" on={ongoing === true} onPress={() => setOngoing(ongoing === true ? null : true)} />
                <Chip label="멈췄어요" on={ongoing === false} onPress={() => setOngoing(ongoing === false ? null : false)} />
              </View>
              <Text style={styles.label}>구토·설사가 이어진 시간 (시간)</Text>
              <TextInput
                value={giHours}
                onChangeText={setGiHours}
                keyboardType="number-pad"
                accessibilityLabel="구토·설사가 이어진 시간"
                placeholder="예: 6"
                style={styles.input}
                maxLength={3}
              />
            </>
          )}
          <Pressable
            accessibilityRole="button"
            disabled={!Object.values(marks).includes('yes') || busy}
            onPress={submit}
            style={[styles.primary, (!Object.values(marks).includes('yes') || busy) && { opacity: 0.4 }]}
          >
            <Text style={styles.primaryText}>{busy ? '확인하는 중…' : '먹은 음식 기록 확인'}</Text>
          </Pressable>
        </View>

        <Pressable accessibilityRole="button" onPress={onMeal} style={styles.mealLink}>
          <Text style={styles.secondaryText}>냉장고 밖에서 먹은 음식 기록하기</Text>
        </Pressable>

        {profileItems.some((p) => p.count >= 2) && (
          <View style={styles.card}>
            <Text style={styles.cardTitle}>내 기록에서 반복된 특징</Text>
            {profileItems
              .filter((p) => p.count >= 2)
              .map((p) => (
                <Text key={p.label} style={styles.reason}>
                  • {p.label}: 배탈 {p.total}번 중 {p.count}번 후보
                </Text>
              ))}
            <Text style={styles.note}>진단은 아니에요.</Text>
          </View>
        )}

        <View style={styles.card}>
          <Pressable accessibilityRole="button" onPress={() => setShowAllergy(!showAllergy)} style={styles.allergyHead}>
            <Text style={styles.cardTitle}>알레르기 재료</Text>
            <Text style={styles.note}>{allergens.length ? `${allergens.length}개 선택` : '고르지 않음'}</Text>
          </Pressable>
          {showAllergy && (
            <>
              <View style={styles.chips}>
                {allergenOptions.map((o) => (
                  <Chip key={o.code} label={o.label} on={allergens.includes(o.code)} onPress={() => toggleAllergen(o.code)} multi />
                ))}
              </View>
            </>
          )}
        </View>

        {history.length > 0 && (
          <View style={styles.card}>
            <Text style={styles.cardTitle}>지난 기록</Text>
            {history.map((h) => (
              <View key={h.id} style={[styles.historyRow, m11Id === h.id && styles.historyOn]}>
                <Pressable accessibilityRole="button" accessibilityState={{ selected: m11Id === h.id }} onPress={() => open(h)} style={{ flex: 1 }}>
                  <Text style={styles.body}>
                    {when(h.occurred_at)} · {h.symptoms.map((s) => SYMPTOM_LABEL[s]).join(', ')} ·{' '}
                    {(h.severity_scale ?? 3) === 5 ? `강도 ${h.severity}/5` : SEVERITY[h.severity - 1]?.label}
                  </Text>
                </Pressable>
                <Pressable accessibilityRole="button" accessibilityLabel="기록 지우기" onPress={() => remove(h)} hitSlop={8}>
                  <Text style={styles.cancel}>지우기</Text>
                </Pressable>
              </View>
            ))}
          </View>
        )}

        {!confirmOff ? (
          <Pressable accessibilityRole="button" onPress={() => setConfirmOff(true)} style={styles.offLink}>
            <Text style={styles.cancel}>불편감 기록 끄기</Text>
          </Pressable>
        ) : (
          <View style={styles.card}>
            <Text style={styles.body}>끄면 지금까지의 불편감 기록이 모두 지워져요.</Text>
            <View style={styles.row}>
              <Pressable accessibilityRole="button" onPress={turnOff} style={styles.danger}>
                <Text style={styles.primaryText}>끄고 모두 지우기</Text>
              </Pressable>
              <Pressable accessibilityRole="button" onPress={() => setConfirmOff(false)} hitSlop={8}>
                <Text style={styles.cancel}>취소</Text>
              </Pressable>
            </View>
          </View>
        )}
      </>
    );
    const hasAnalysis = !!(m12 || m11 || m1 || result);
    body = wide ? (
      // PC: 왼쪽 = 위험 신호·증상 입력·지난 기록, 오른쪽 = 고른 기록의 분석 (화면 이동 없이 함께 본다)
      <View style={styles.wideRow}>
        <View style={styles.wideLeft}>{inputs}</View>
        <View style={styles.wideRight}>
          {hasAnalysis ? analysis : (
            <View style={styles.card}>
              <Text style={styles.cardTitle}>분석 보기</Text>
              <Text style={styles.body}>증상을 기록하거나 지난 기록을 고르면 결과가 여기에 나와요.</Text>
            </View>
          )}
        </View>
      </View>
    ) : (
      <>
        {analysis}
        {inputs}
      </>
    );
  }

  return (
    <View style={styles.screen}>
      <View style={[styles.topBar, frame(WIDTH.wide, wide, tablet)]}>
        <Pressable accessibilityRole="button" onPress={onClose} hitSlop={12} style={styles.closeButton}>
          <Text style={styles.close}>닫기</Text>
        </Pressable>
        <Text style={styles.title}>배 아파요</Text>
        <View style={{ width: 32 }} />
      </View>
      <ScrollView ref={scrollRef} contentContainerStyle={[styles.content, frame(WIDTH.wide, wide, tablet)]}>
        {error && <Text style={styles.error}>{error}</Text>}
        {body}
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  flagCard: { borderColor: colors.warn },
  wideRow: { flexDirection: 'row', alignItems: 'flex-start', gap: space.lg },
  wideLeft: { width: 460, gap: space.md },
  wideRight: { flex: 1, minWidth: 0, gap: space.md },
  secondary: { minHeight: 44, justifyContent: 'center', alignItems: 'center' },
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
  card: {
    backgroundColor: colors.noteBg, // 보건실 기록지 (차분하게, 장식 없음)
    borderRadius: radius.md,
    padding: space.md,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    gap: space.sm,
  },
  cardTitle: { fontSize: 15, fontWeight: '700', color: colors.text },
  body: { fontSize: 14, color: colors.text, lineHeight: 21 },
  note: { fontSize: 14, color: colors.text, lineHeight: 21 },
  label: { fontSize: 14, fontWeight: '700', color: colors.text, marginTop: space.xs },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  chip: {
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    borderRadius: radius.lg,
    paddingHorizontal: space.md,
    paddingVertical: space.xs + 2,
    backgroundColor: colors.card,
  },
  chipOn: { borderColor: colors.outline, backgroundColor: colors.primary }, // QA-01: 다른 화면과 같은 선택 표시
  chipText: { fontSize: 14, color: colors.text },
  chipTextOn: { color: colors.primaryText, fontWeight: '700' },
  chipNo: { borderColor: colors.line, backgroundColor: colors.interior, borderStyle: 'dashed' },
  chipTextNo: { color: colors.sub },
  input: {
    minHeight: 44,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    borderRadius: radius.md,
    paddingHorizontal: space.md,
    fontSize: 16,
    color: colors.text,
    backgroundColor: colors.surface,
    fontVariant: ['tabular-nums'],
  },
  primary: {
    alignSelf: 'flex-start',
    backgroundColor: colors.primary,
    borderRadius: radius.pill,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    ...pop,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    marginTop: space.xs,
  },
  primaryText: { color: colors.primaryText, fontSize: 14, fontWeight: '600' },
  danger: { backgroundColor: colors.danger, borderRadius: radius.pill, borderWidth: stroke.thin, borderColor: colors.outline, paddingHorizontal: space.md, paddingVertical: space.sm },
  suspect: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.sm, gap: 2 },
  suspectHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: space.sm },
  suspectName: { fontSize: 15, fontWeight: '700', color: colors.text, flex: 1 },
  badge: { borderRadius: radius.sm, paddingHorizontal: space.sm, paddingVertical: 2 },
  badgeText: { fontSize: 12, fontWeight: '700' },
  reason: { fontSize: 14, color: colors.text, lineHeight: 20 },
  care: { backgroundColor: colors.bg, borderRadius: radius.sm, padding: space.sm, marginTop: space.xs },
  careStrong: { backgroundColor: colors.warnSoft },
  rank: {
    width: 24,
    height: 24,
    borderRadius: 12,
    backgroundColor: colors.primary,
    color: colors.primaryText,
    fontSize: 12,
    fontWeight: '700',
    textAlign: 'center',
    lineHeight: 24,
    overflow: 'hidden',
  },
  advice: { fontSize: 14, color: colors.text, backgroundColor: colors.soft, borderRadius: radius.sm, padding: space.sm, marginTop: space.xs },
  noteLine: { fontSize: 14, color: colors.text, lineHeight: 21 },
  secondaryText: { color: colors.primary, fontSize: 14, fontWeight: '700' },
  plan: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.md, gap: space.xs },
  mealLink: {
    minHeight: 48,
    borderRadius: radius.md,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    backgroundColor: colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
  },
  allergyHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', minHeight: 44 },
  careText: { fontSize: 13, color: colors.text, lineHeight: 19 },
  historyRow: { flexDirection: 'row', alignItems: 'center', gap: space.md, borderRadius: radius.sm, paddingHorizontal: space.xs },
  historyOn: { backgroundColor: colors.soft },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  cancel: { fontSize: 14, color: colors.sub },
  offLink: { alignSelf: 'center', padding: space.sm },
  error: { fontSize: 13, color: colors.danger },
});
