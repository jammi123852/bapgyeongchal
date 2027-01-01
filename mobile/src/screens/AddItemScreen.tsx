// 음식 등록. 필수는 이름 하나, 소비기한은 버튼 한 번으로. 나머지는 '더 입력하기' 안에 접는다.
// 이름을 치면 자동완성(내 기록 → 레시피 재료 이름). 내가 전에 등록한 음식이면 '지난번처럼 N일 뒤' 를 제안한다.
// 일반적인 '보통 소비기한' 은 채우지 않는다 (라벨보다 길 수 있음 — app/services/food_names.py).
import * as ImagePicker from 'expo-image-picker';
import { useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Image,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import { ApiError, FoodKind, FoodNameSuggestion, OcrResult, PhotoInput, SpokenFood, StorageGuide, StorageType, api } from '../api';
import { DATE_PROBLEM_TEXT, dateInputProblem, daysFromToday, formatMonthDay, isValidIsoDate } from '../dates';
import { listenOnce, speechSupported } from '../speech';
import { colors, pillBase, pop, radius, space, stroke } from '../theme';
import { WIDTH, frame, useLayout } from '../layout';

interface Props {
  token: string;
  demo?: boolean; // FINAL-1 데모: 직접 그린 예시 라벨 사진으로 실제 OCR 서버 호출을 체험
  onDone: () => void;
  onCancel: () => void;
}

const EXPIRY_PRESETS: { label: string; offset: number }[] = [
  { label: '오늘', offset: 0 },
  { label: '내일', offset: 1 },
  { label: '3일 뒤', offset: 3 },
  { label: '7일 뒤', offset: 7 },
];

// '엄마 반찬'처럼 이름만으로 무엇인지 모르는 음식 → 종류·주재료를 고르게 한다 (요리 추천·배 아파요 판단에 씀)
const VAGUE_NAME = /반찬|엄마|남은|음식|요리|도시락|집밥|배달|포장/;
const KIND_OPTIONS: { label: string; value: FoodKind }[] = [
  { label: '김치·절임', value: 'KIMCHI' },
  { label: '나물·무침', value: 'NAMUL' },
  { label: '볶음', value: 'STIR_FRY' },
  { label: '조림', value: 'BRAISED' },
  { label: '국·찌개', value: 'SOUP' },
  { label: '전·튀김', value: 'FRIED' },
  { label: '기타', value: 'OTHER' },
];
const STORAGE_LABEL: Record<StorageType, string> = { FRIDGE: '냉장', FREEZER: '냉동', PANTRY: '실온' };

const STORAGE_OPTIONS: { label: string; value: StorageType }[] = [
  { label: '냉장', value: 'FRIDGE' },
  { label: '냉동', value: 'FREEZER' },
  { label: '실온', value: 'PANTRY' },
];

export function AddItemScreen({ token, onDone, onCancel, demo }: Props) {
  const { wide, tablet } = useLayout(); // PC 웹 폭 단계 (FINAL-1)
  const [name, setName] = useState('');
  const [expiry, setExpiry] = useState<string | null>(null);
  const [expiryText, setExpiryText] = useState('');
  const [showMore, setShowMore] = useState(false);
  // M1.5/M4 선택 입력: 처음 수량·단위(여러 요리에 나눠 쓰는 재료), 제조사·바코드·제조번호(회수 정보 대조)
  const [qty, setQty] = useState('');
  const [unit, setUnit] = useState<string>('개');
  const [maker, setMaker] = useState('');
  const [barcode, setBarcode] = useState('');
  const [lot, setLot] = useState('');
  const [openedToday, setOpenedToday] = useState(false);
  const [storage, setStorage] = useState<StorageType | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // 사진에서 읽은 날짜. 사용자가 날짜를 바꾸면 null 로 돌아가 손입력(MANUAL)으로 저장된다.
  const [ocrDate, setOcrDate] = useState<string | null>(null);
  const [ocrNote, setOcrNote] = useState<string | null>(null);
  const [reading, setReading] = useState(false);
  const [alternatives, setAlternatives] = useState<string[]>([]);
  // QA-01: 사진에서 읽은 날짜는 '후보'일 뿐 — 사용자가 고르거나 직접 입력해야 소비기한으로 확정(ocrPending 동안 저장 차단)
  const [ocrPending, setOcrPending] = useState(false);
  const [ocrCands, setOcrCands] = useState<{ date: string; hint: string }[]>([]);
  const [mfgDates, setMfgDates] = useState<string[]>([]);
  const ocrSeq = useRef(0); // 늦게 도착한 이전 사진 결과가 새 입력을 덮지 않게
  const [suggestions, setSuggestions] = useState<FoodNameSuggestion[]>([]);
  const [picked, setPicked] = useState<FoodNameSuggestion | null>(null);
  // 늦게 온 자동완성 응답이 최신 입력의 결과를 덮지 않게 요청 번호로 거른다
  const suggestSeq = useRef(0);
  // 말로 입력 / 사진으로 이름 / 종류·주재료
  const [listening, setListening] = useState(false);
  const [spoken, setSpoken] = useState<SpokenFood[]>([]);
  const [nameChoices, setNameChoices] = useState<string[]>([]);
  const [nameNote, setNameNote] = useState<string | null>(null);
  const [readingName, setReadingName] = useState(false);
  const [showKind, setShowKind] = useState(false);
  const [kind, setKind] = useState<FoodKind | null>(null);
  const [ingredientsText, setIngredientsText] = useState('');
  const nameInput = useRef<TextInput>(null);
  const [confirmClose, setConfirmClose] = useState(false);
  // QA-03: 이름·종류·개봉을 바꾸면 공식 보관 방법 안내(추천 위치는 자동으로 고르지 않음 — 실제 위치는 사용자가 고른 것만 저장)
  const [guide, setGuide] = useState<StorageGuide | null>(null);
  const guideSeq = useRef(0);
  useEffect(() => {
    const q = name.trim();
    const seq = ++guideSeq.current;
    if (q.length < 1) { setGuide(null); return; }
    const t = setTimeout(() => {
      api.storageGuide(token, q, kind, openedToday).then((g) => { if (seq === guideSeq.current) setGuide(g); }).catch(() => { if (seq === guideSeq.current) setGuide(null); });
    }, 500);
    return () => clearTimeout(t);
  }, [name, kind, openedToday, token]);

  useEffect(() => {
    const q = name.trim();
    const seq = ++suggestSeq.current;
    if (!q || picked?.name === name) {
      setSuggestions([]);
      return;
    }
    const timer = setTimeout(() => {
      api
        .suggestFoods(token, q)
        .then((next) => {
          if (seq === suggestSeq.current) setSuggestions(next);
        })
        .catch(() => undefined);
    }, 200);
    return () => clearTimeout(timer);
  }, [name, token, picked]);

  function pickName(s: FoodNameSuggestion) {
    setPicked(s);
    setName(s.name);
    setSuggestions([]);
  }

  function pickPreset(offset: number) {
    const value = daysFromToday(offset);
    setExpiry(value);
    setExpiryText(value);
    setOcrDate(null);
    setOcrNote(null);
    setAlternatives([]);
    setOcrPending(false);
    setOcrCands([]);
    setMfgDates([]);
  }

  // QA-01: 새 사진을 읽기 시작하면 이전 확인 상태를 지운다
  function resetOcr() {
    setOcrDate(null);
    setAlternatives([]);
    setOcrPending(false);
    setOcrCands([]);
    setMfgDates([]);
  }

  const KIND_TEXT: Record<string, string> = { EXPIRY: '소비기한 문구 옆', SELL_BY: '유통기한 문구 옆', BEST_BEFORE: '품질유지기한 문구 옆' };
  function applyOcr(result: OcrResult) {
    // 사진에서 읽은 날짜를 입력칸에 미리 넣지 않는다. 후보를 보여 주고 사용자가 고르거나 직접 입력해야 확정
    const mfg = result.candidates.filter((c) => c.kind === 'MFG').map((c) => c.date);
    const exp = result.candidates.filter((c) => c.kind !== 'MFG');
    const seen = new Set<string>();
    const list: { date: string; hint: string }[] = [];
    const ordered = [...exp].sort((a, b) => b.date.localeCompare(a.date)); // 늦은 날짜 먼저(제조일은 소비기한보다 앞선다)
    for (const c of ordered) {
      const hint = c.kind ? KIND_TEXT[c.kind] ?? '' : '날짜 종류 표시를 못 읽음';
      if (!seen.has(c.date)) { seen.add(c.date); list.push({ date: c.date, hint: c.precision === 'month' ? `${hint} · 월까지만 적혀 그 달 마지막 날` : hint }); }
      for (const a of c.alternatives ?? []) if (!seen.has(a)) { seen.add(a); list.push({ date: a, hint: `같은 숫자(${c.raw})를 다른 순서로 읽은 경우` }); }
    }
    if (list.length > 1 && !exp.some((c) => c.kind)) {
      // 문구 없이 날짜가 여럿이면 이른 날짜는 제조일일 수 있다
      const last = list.length - 1;
      list[last] = { ...list[last], hint: `${list[last].hint} · 가장 이른 날짜라 제조일일 수도 있어요` };
    }
    setExpiry(null);
    setExpiryText('');
    setOcrDate(null);
    setAlternatives([]);
    setOcrCands(list);
    setMfgDates([...new Set(mfg)]);
    if (list.length === 0) {
      setOcrPending(false);
      setOcrNote(mfg.length
        ? '제조일은 읽었지만 소비기한은 확인하지 못했어요. 날짜를 직접 입력해 주세요.'
        : '사진에서 날짜를 찾지 못했어요. 직접 입력하거나 사진을 다시 읽어 주세요.');
      return;
    }
    setOcrPending(true);
    setOcrNote(list.length > 1 ? '여러 날짜로 읽혀요. 소비기한을 골라 주세요(고르기 전에는 저장되지 않아요).' : '읽은 날짜가 소비기한이 맞으면 눌러서 확인해 주세요.');
  }

  async function readFromPhoto(source: 'camera' | 'library') {
    setError(null);
    setOcrNote(null);
    resetOcr();
    const seq = ++ocrSeq.current;
    const permission =
      source === 'camera'
        ? await ImagePicker.requestCameraPermissionsAsync()
        : await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!permission.granted) {
      setError(source === 'camera' ? '카메라 권한이 필요해요.' : '사진 접근 권한이 필요해요.');
      return;
    }
    const options: ImagePicker.ImagePickerOptions = { mediaTypes: ['images'], quality: 0.8 };
    const picked =
      source === 'camera'
        ? await ImagePicker.launchCameraAsync(options)
        : await ImagePicker.launchImageLibraryAsync(options);
    if (picked.canceled || !picked.assets?.[0]) return;
    const asset = picked.assets[0];
    setReading(true);
    try {
      const r = await api.readExpiry(token, {
        uri: asset.uri,
        mimeType: asset.mimeType,
        fileName: asset.fileName,
        file: asset.file ?? null,
      });
      if (seq === ocrSeq.current) applyOcr(r);
    } catch (e) {
      if (seq === ocrSeq.current) setOcrNote(e instanceof ApiError ? e.message : '사진을 읽지 못했어요. 직접 입력해 주세요.');
    } finally {
      setReading(false);
    }
  }

  // FINAL-1 데모: 예시 사진(가상 라벨, 학습 이미지 아님)을 실제 OCR 서버로 읽는다. 결과를 미리 정해 두지 않는다
  const [sample, setSample] = useState<string | null>(null);
  async function readSample(kind: 'clear' | 'hard') {
    setError(null);
    setOcrNote(null);
    const uri = `demo/ocr_sample_${kind}.jpg`;
    setSample(uri);
    resetOcr();
    setExpiryText('');
    const seq = ++ocrSeq.current;
    setReading(true);
    try {
      const blob = await (await fetch(uri)).blob();
      const r = await api.readExpiry(token, { uri, mimeType: 'image/jpeg', fileName: `ocr_sample_${kind}.jpg`, file: blob });
      if (seq === ocrSeq.current) applyOcr(r);
    } catch (e) {
      if (seq === ocrSeq.current) setOcrNote(e instanceof ApiError ? e.message : '사진을 읽지 못했어요. 직접 입력해 주세요.');
    } finally {
      setReading(false);
    }
  }

  function applySpoken(f: SpokenFood) {
    setName(f.name);
    setPicked(null);
    if (f.expiry_date) {
      setExpiry(f.expiry_date);
      setExpiryText(f.expiry_date);
      setOcrDate(null);
    }
    if (f.storage_type) setStorage(f.storage_type);
  }

  async function speak() {
    setError(null);
    setNameNote(null);
    if (!speechSupported()) {
      // 폰 앱: 앱 안 음성 인식이 아직 없다(키보드 마이크 안내는 사용자 요청으로 뺌, §2-32)
      setNameNote('이 기기는 음성 입력이 안 돼요. “두부 내일까지”처럼 적어 주세요.');
      nameInput.current?.focus();
      return;
    }
    setListening(true);
    try {
      const text = await listenOnce();
      const foods = await api.parseSpeech(token, text);
      if (foods.length === 0) setNameNote(`“${text}”에서 음식 이름을 찾지 못했어요.`);
      else if (foods.length === 1) {
        applySpoken(foods[0]);
        setSpoken([]);
      } else setSpoken(foods);
    } catch (e) {
      setNameNote(e instanceof Error ? e.message : '잘 듣지 못했어요.');
    } finally {
      setListening(false);
    }
  }

  async function saveAllSpoken() {
    setBusy(true);
    setError(null);
    try {
      // 하나씩 저장하며 목록에서 뺀다: 중간에 실패해도 다시 누르면 남은 것만 저장된다 (중복 방지)
      let left = [...spoken];
      while (left.length > 0) {
        const f = left[0];
        await api.createItem(token, { custom_name: f.name, expiry_date: f.expiry_date, storage_type: f.storage_type });
        left = left.slice(1);
        setSpoken(left);
      }
      onDone();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '저장하지 못했어요.');
    } finally {
      setBusy(false);
    }
  }

  async function pickPhoto(source: 'camera' | 'library'): Promise<PhotoInput | null> {
    const permission =
      source === 'camera'
        ? await ImagePicker.requestCameraPermissionsAsync()
        : await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!permission.granted) {
      setError(source === 'camera' ? '카메라 권한이 필요해요.' : '사진 접근 권한이 필요해요.');
      return null;
    }
    const options: ImagePicker.ImagePickerOptions = { mediaTypes: ['images'], quality: 0.8 };
    const result =
      source === 'camera' ? await ImagePicker.launchCameraAsync(options) : await ImagePicker.launchImageLibraryAsync(options);
    if (result.canceled || !result.assets?.[0]) return null;
    const asset = result.assets[0];
    return { uri: asset.uri, mimeType: asset.mimeType, fileName: asset.fileName, file: asset.file ?? null };
  }

  async function readNameFromPhoto() {
    setError(null);
    setNameNote(null);
    // 웹은 사진 선택 창에서 카메라도 고를 수 있다. 폰은 카메라로 바로 찍는다
    const photo = await pickPhoto(Platform.OS === 'web' ? 'library' : 'camera');
    if (!photo) return;
    setReadingName(true);
    try {
      const result = await api.readName(token, photo);
      const choices = [...result.foods, ...result.candidates.filter((c) => !result.foods.includes(c))];
      setNameChoices(choices);
      setNameNote(choices.length ? '포장에서 읽은 글자예요. 맞는 이름을 눌러 주세요.' : '이름으로 보이는 글자를 찾지 못했어요. 직접 입력해 주세요.');
    } catch (e) {
      setNameNote(e instanceof ApiError ? e.message : '사진을 읽지 못했어요. 직접 입력해 주세요.');
    } finally {
      setReadingName(false);
    }
  }

  async function save() {
    setError(null);
    if (!name.trim()) {
      setError('이름을 입력해 주세요.');
      nameInput.current?.focus();
      return;
    }
    let expiryDate: string | null = expiry;
    if (ocrPending && !expiryText.trim()) {
      // QA-01: 사진 결과를 아직 확인하지 않았다 — 후보를 고르거나, 직접 입력하거나, '모름'(소비기한 없이 등록)을 골라야 한다
      setError('사진에서 읽은 날짜를 골라 주거나 직접 입력해 주세요. 소비기한 없이 넣으려면 "모름"을 눌러 주세요.');
      return;
    }
    if (expiryText.trim()) {
      const problem = dateInputProblem(expiryText.trim());
      if (problem) {
        setError(DATE_PROBLEM_TEXT[problem]);
        return;
      }
      expiryDate = expiryText.trim();
    } else {
      expiryDate = null;
    }
    setBusy(true);
    try {
      await api.createItem(token, {
        custom_name: name.trim(),
        expiry_date: expiryDate,
        // 사진에서 읽은 날짜를 그대로 저장할 때만 OCR, 한 글자라도 바꿨으면 손입력
        expiry_source: ocrDate !== null && expiryDate === ocrDate ? 'OCR' : 'MANUAL',
        opened_date: openedToday ? daysFromToday(0) : null,
        storage_type: storage,
        food_kind: kind,
        main_ingredients: ingredientsText
          .split(/[,，、\s]+/)
          .map((t) => t.trim())
          .filter(Boolean),
        ...(Number(qty) > 0 ? { quantity: Number(qty), quantity_unit: unit } : {}),
        ...(maker.trim() ? { manufacturer: maker.trim() } : {}),
        ...(barcode.trim() ? { barcode: barcode.replace(/\D/g, '') } : {}),
        ...(lot.trim() ? { lot_no: lot.trim() } : {}),
      });
      onDone();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '저장하지 못했어요.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <KeyboardAvoidingView
      style={styles.screen}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      <ScrollView contentContainerStyle={[styles.content, frame(WIDTH.reading, wide, tablet)]} keyboardShouldPersistTaps="handled">
        <View style={styles.header}>
          <Pressable
            accessibilityRole="button"
            onPress={() => (name.trim() || expiryText.trim() || spoken.length > 0) && !confirmClose ? setConfirmClose(true) : onCancel()}
            hitSlop={12}
            style={styles.cancelButton}
          >
            <Text style={styles.cancel}>닫기</Text>
          </Pressable>
          <Text style={styles.title}>음식 추가</Text>
          <View style={{ width: 40 }} />
        </View>

        {confirmClose && (
          <View style={styles.moreBox} accessibilityLiveRegion="polite">
            <Text style={styles.spokenRow}>입력한 내용이 저장되지 않아요. 닫을까요?</Text>
            <View style={styles.row}>
              <Option label="닫기" selected onPress={onCancel} />
              <Option label="계속 입력" selected={false} onPress={() => setConfirmClose(false)} />
            </View>
          </View>
        )}

        <Text style={styles.label}>이름</Text>
        <TextInput
          style={styles.input}
          ref={nameInput}
          placeholder="예: 두부, 우유, 엄마 반찬"
          accessibilityLabel="음식 이름"
          autoFocus
          value={name}
          onChangeText={(text) => {
            setName(text);
            if (picked && text !== picked.name) setPicked(null);
          }}
          maxLength={100}
        />

        {suggestions.length > 0 && (
          <View style={styles.row} accessibilityLabel="이름 추천">
            {suggestions.map((s) => (
              <Pressable
                key={`${s.source}-${s.name}`}
                accessibilityRole="button"
                onPress={() => pickName(s)}
                style={[styles.suggest, s.source === 'mine' && styles.suggestMine]}
              >
                <Text style={styles.suggestText}>{s.name}</Text>
                {s.source === 'mine' && <Text style={styles.suggestTag}>내 기록</Text>}
              </Pressable>
            ))}
          </View>
        )}

        <View style={styles.row}>
          <Option label={listening ? '듣는 중…' : '말로 입력'} selected={listening} onPress={speak} />
          <Option label="사진으로 이름" selected={false} onPress={readNameFromPhoto} />
          {!showKind && !VAGUE_NAME.test(name) && (
            <Option label="종류 정하기" selected={false} onPress={() => setShowKind(true)} />
          )}
          {readingName && <ActivityIndicator color={colors.primary} accessibilityLabel="사진 읽는 중" />}
        </View>
        {nameNote && (
          <Text style={styles.ocrNote} accessibilityLiveRegion="polite">
            {nameNote}
          </Text>
        )}
        {nameChoices.length > 0 && (
          <View style={styles.row} accessibilityRole="radiogroup" accessibilityLabel="사진에서 읽은 이름">
            {nameChoices.map((c) => (
              <Option
                key={c}
                choice
                label={c}
                selected={name === c}
                onPress={() => {
                  setName(c);
                  setPicked(null);
                }}
              />
            ))}
          </View>
        )}
        {spoken.length > 1 && (
          <View style={styles.moreBox}>
            <Text style={styles.label}>말한 음식 {spoken.length}개</Text>
            {spoken.map((f, i) => (
              <Text key={`${f.name}-${i}`} style={styles.spokenRow}>
                {f.name}
                {f.expiry_date ? `, ${formatMonthDay(f.expiry_date)}까지` : ', 기한 모름'}
                {f.storage_type ? `, ${STORAGE_LABEL[f.storage_type]}` : ''}
              </Text>
            ))}
            <View style={styles.row}>
              <Option label={`${spoken.length}개 모두 저장`} selected onPress={saveAllSpoken} />
              <Option label="하나씩 고치기" selected={false} onPress={() => { applySpoken(spoken[0]); setSpoken([]); }} />
            </View>
          </View>
        )}

        {(showKind || VAGUE_NAME.test(name)) && (
          <View style={styles.moreBox}>
            <Text style={styles.label}>어떤 음식인가요?</Text>
            <View style={styles.row} accessibilityRole="radiogroup" accessibilityLabel="음식 종류">
              {KIND_OPTIONS.map((o) => (
                <Option
                  key={o.value}
                  choice
                  label={o.label}
                  selected={kind === o.value}
                  onPress={() => setKind(kind === o.value ? null : o.value)}
                />
              ))}
            </View>
            <Text style={styles.label}>주재료 (쉼표로 구분)</Text>
            <TextInput
              style={styles.input}
              placeholder="예: 멸치, 고추"
              accessibilityLabel="주재료"
              value={ingredientsText}
              onChangeText={setIngredientsText}
              maxLength={100}
            />
          </View>
        )}

        <Text style={styles.label}>보관</Text>
        {guide && (
          <View style={styles.guideBox} accessibilityLabel="보관 방법 안내">
            <Text style={styles.guideHead}>{guide.text}</Text>
            {guide.periods.map((p) => (
              <Text key={p.cond} style={styles.guideLine}>• {p.label}: {p.range}{p.multi ? ' (식품군 범위)' : ''}</Text>
            ))}
            {(guide.tips ?? []).map((t) => (
              <Text key={t} style={styles.guideLine}>{t}</Text>
            ))}
            {guide.period_source ? <Text style={styles.guideMeta}>기간 출처: {guide.period_source}</Text> : null}
            <Text style={styles.guideMeta}>{guide.notice}</Text>
          </View>
        )}
        <View style={styles.row} accessibilityRole="radiogroup" accessibilityLabel="보관">
          {STORAGE_OPTIONS.map((o) => (
            <Option
              key={o.value}
              choice
              label={o.label}
              selected={storage === o.value}
              onPress={() => setStorage(storage === o.value ? null : o.value)}
            />
          ))}
        </View>

        <Text style={styles.label}>소비기한</Text>
        <View style={styles.row} accessibilityRole="radiogroup" accessibilityLabel="소비기한">
          {EXPIRY_PRESETS.map((p) => {
            const value = daysFromToday(p.offset);
            const selected = expiryText === value;
            return (
              <Option
                key={p.label}
                choice
                label={p.label}
                selected={selected}
                onPress={() => pickPreset(p.offset)}
              />
            );
          })}
          {picked?.last_days != null && (
            <Option
              choice
              label={`지난번처럼 ${picked.last_days}일 뒤`}
              selected={expiryText === daysFromToday(picked.last_days)}
              onPress={() => pickPreset(picked.last_days!)}
            />
          )}
          <Option
            choice
            label="모름"
            selected={expiryText === '' && expiry === null}
            onPress={() => {
              setExpiry(null);
              setExpiryText('');
              resetOcr();
              setOcrNote(null);
            }}
          />
        </View>
        <View style={styles.row}>
          <Option label="사진 찍어 읽기" selected={false} onPress={() => readFromPhoto('camera')} />
          <Option label="앨범에서 읽기" selected={false} onPress={() => readFromPhoto('library')} />
          {reading && <ActivityIndicator color={colors.primary} accessibilityLabel="사진 읽는 중" />}
        </View>
        {demo && Platform.OS === 'web' && (
          <View style={{ gap: space.xs }}>
            <Text style={styles.ocrNote}>데모용 가상 라벨 사진이에요. 실제 인식 서버로 읽어요.</Text>
            <View style={styles.row}>
              <Option label="예시 사진(선명)" selected={sample === 'demo/ocr_sample_clear.jpg'} onPress={() => readSample('clear')} />
              <Option label="예시 사진(흐리고 기울어짐)" selected={sample === 'demo/ocr_sample_hard.jpg'} onPress={() => readSample('hard')} />
            </View>
            {sample && <Image source={{ uri: sample }} style={{ width: 240, height: 160, borderRadius: 8 }} accessibilityLabel="읽은 예시 사진" resizeMode="contain" />}
          </View>
        )}
        {ocrNote && (
          <Text style={styles.ocrNote} accessibilityLiveRegion="polite">
            {ocrNote}
          </Text>
        )}
        {ocrCands.length > 0 && (
          <View style={{ gap: space.xs }} accessibilityRole="radiogroup" accessibilityLabel="사진에서 읽은 소비기한 후보">
            {ocrCands.map((c) => (
              <View key={c.date} style={styles.row}>
                <Option
                  choice
                  label={c.date}
                  selected={!ocrPending && ocrDate === c.date && expiryText === c.date}
                  onPress={() => {
                    // 사용자가 직접 고른 후보만 소비기한으로 확정(사진에서 읽은 값이라 OCR 로 기록)
                    setExpiryText(c.date);
                    setOcrDate(c.date);
                    setOcrPending(false);
                    setOcrNote(`소비기한 ${c.date} 로 확인했어요.`);
                  }}
                />
                {c.hint ? <Text style={styles.ocrNote}>{c.hint}</Text> : null}
              </View>
            ))}
          </View>
        )}
        {mfgDates.length > 0 && (
          <Text style={styles.ocrNote}>제조일로 보이는 날짜(소비기한 아님): {mfgDates.join(', ')}</Text>
        )}
        <TextInput
          style={styles.input}
          placeholder="직접 입력 (2026-10-01)"
          accessibilityLabel="소비기한 직접 입력"
          value={expiryText}
          onChangeText={(t) => {
            setExpiryText(t);
            setExpiry(null);
            if (t !== ocrDate) setOcrNote(null);
            if (t.trim()) setOcrPending(false); // 직접 입력한 날짜는 사용자가 확인한 값
          }}
          maxLength={10}
        />

        <Pressable accessibilityRole="button" onPress={() => setShowMore(!showMore)}>
          <Text style={styles.more}>{showMore ? '간단히 입력하기 ▲' : '더 입력하기 ▼'}</Text>
        </Pressable>

        {showMore && (
          <View style={styles.moreBox}>
            <Text style={styles.label}>개봉</Text>
            <View style={styles.row} accessibilityRole="radiogroup" accessibilityLabel="개봉">
              <Option choice label="안 뜯음" selected={!openedToday} onPress={() => setOpenedToday(false)} />
              <Option choice label="오늘 뜯음" selected={openedToday} onPress={() => setOpenedToday(true)} />
            </View>
            <Text style={styles.label}>처음 수량 (선택 · 여러 요리에 나눠 쓰면 남은 양을 계산해요)</Text>
            <View style={styles.row}>
              <TextInput value={qty} onChangeText={(t) => setQty(t.replace(/[^0-9.]/g, ''))} keyboardType="decimal-pad" placeholder="예: 10"
                accessibilityLabel="처음 수량" style={[styles.input, { minWidth: 90, flexGrow: 0 }]} />
              {['개', 'g', 'kg', 'ml', 'L'].map((u) => (
                <Option key={u} choice label={u} selected={unit === u} onPress={() => setUnit(u)} />
              ))}
            </View>
            <Text style={styles.label}>제품 정보 (선택 · 회수 정보와 비교해요)</Text>
            <TextInput value={maker} onChangeText={setMaker} placeholder="제조사" accessibilityLabel="제조사" style={styles.input} />
            <TextInput value={barcode} onChangeText={setBarcode} keyboardType="number-pad" placeholder="바코드 숫자" accessibilityLabel="바코드" style={styles.input} />
            <TextInput value={lot} onChangeText={setLot} placeholder="제조번호(있으면)" accessibilityLabel="제조번호" style={styles.input} />
          </View>
        )}

        {error && (
          <Text style={styles.error} accessibilityLiveRegion="assertive" accessibilityRole="alert">
            {error}
          </Text>
        )}

        <Pressable
          accessibilityRole="button"
          accessibilityLabel="저장"
          style={({ pressed }) => [styles.save, (pressed || busy) && { opacity: 0.7 }]}
          onPress={save}
          disabled={busy}
        >
          <Text style={styles.saveText}>저장</Text>
        </Pressable>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

// choice = 여러 값 중 하나를 고르는 칩(radio). 없으면 바로 실행되는 버튼.
function Option({
  label,
  selected,
  onPress,
  choice = false,
}: {
  label: string;
  selected: boolean;
  onPress: () => void;
  choice?: boolean;
}) {
  return (
    <Pressable
      accessibilityRole={choice ? 'radio' : 'button'}
      accessibilityState={choice ? { checked: selected } : { selected }}
      // react-native-web 0.21 은 accessibilityState 를 DOM 에 옮기지 않는다 → aria-* 를 직접 준다
      aria-checked={choice ? selected : undefined}
      aria-selected={choice ? undefined : selected}
      onPress={onPress}
      style={[styles.option, selected && styles.optionSelected]}
    >
      <Text style={[styles.optionText, selected && styles.optionTextSelected]}>{selected ? `✓ ${label}` : label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  spokenRow: { fontSize: 14, color: colors.text },
  screen: { flex: 1, backgroundColor: colors.bg },
  content: { padding: space.lg, paddingTop: space.xl + space.md, gap: space.sm, maxWidth: 560, width: '100%', alignSelf: 'center' },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: space.md,
  },
  cancel: { color: colors.text, fontSize: 14, fontWeight: '700' },
  cancelButton: { ...pillBase, minHeight: 38, paddingHorizontal: space.md },
  title: { fontSize: 20, fontWeight: '800', color: colors.text, letterSpacing: -0.3 },
  label: { fontSize: 14, fontWeight: '600', color: colors.sub, marginTop: space.md },
  input: {
    minHeight: 48,
    borderRadius: radius.sm,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    backgroundColor: colors.card,
    paddingHorizontal: space.md,
    fontSize: 16,
    color: colors.text,
  },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  option: {
    minHeight: 44,
    paddingHorizontal: space.md,
    justifyContent: 'center',
    borderRadius: radius.pill,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    backgroundColor: colors.card,
  },
  optionSelected: { backgroundColor: colors.primary, borderColor: colors.outline }, // QA-01: 요리하기 칩과 같은 선택 표시
  suggest: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.xs,
    minHeight: 44,
    paddingHorizontal: space.md,
    borderRadius: 999,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    backgroundColor: colors.card,
  },
  suggestMine: { borderColor: colors.primary },
  suggestText: { fontSize: 14, color: colors.text },
  suggestTag: { fontSize: 11, color: colors.primary, fontWeight: '700' },
  optionText: { fontSize: 14, color: colors.text },
  optionTextSelected: { color: colors.primaryText, fontWeight: '700' },
  more: { color: colors.primary, fontSize: 14, fontWeight: '600', paddingVertical: space.md },
  moreBox: { gap: space.sm },
  error: { color: colors.danger, fontSize: 14, marginTop: space.sm },
  guideBox: { backgroundColor: colors.soft, borderRadius: radius.sm, padding: space.md, gap: 4, marginBottom: space.sm },
  guideHead: { fontSize: 14, fontWeight: '700', color: colors.text },
  guideLine: { fontSize: 13, color: colors.text, lineHeight: 19 },
  guideMeta: { fontSize: 13, color: colors.sub, lineHeight: 19 },
  ocrNote: {
    fontSize: 13,
    color: colors.primary,
    backgroundColor: colors.soft,
    borderRadius: radius.sm,
    padding: space.md,
  },
  save: {
    minHeight: 52,
    borderRadius: radius.pill,
    backgroundColor: colors.primary,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    ...pop,
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: space.lg,
  },
  saveText: { color: colors.primaryText, fontSize: 17, fontWeight: '700' },
});
