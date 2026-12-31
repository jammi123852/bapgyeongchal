// SoloSafe 백엔드 API 클라이언트.
// 실제 폰에서 테스트할 때는 EXPO_PUBLIC_API_URL 을 PC 의 LAN 주소로 지정한다.
// 예: EXPO_PUBLIC_API_URL=http://<PC-IP>:8000 npx expo start

import { IS_DEMO, demoRequest, isDemoError } from './demo/server';

export const API_URL = process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000';

export type ActionType = 'CONSUMED' | 'PARTIALLY_CONSUMED' | 'DISCARDED' | 'MARKED_EXPIRED';
export type StorageType = 'FRIDGE' | 'FREEZER' | 'PANTRY';

export interface InventoryItem {
  id: string;
  custom_name: string;
  expiry_date: string | null;
  purchase_date: string | null;
  opened_date: string | null;
  storage_type: StorageType | null;
  food_kind: FoodKind | null;
  main_ingredients: string[] | null;
  remaining_ratio: string | null;
  status: string;
  quantity?: string | null;
  quantity_unit?: string | null;
  quantity_remaining?: string | null; // M1.5: null = 남은 양 모름
  barcode?: string | null;
  manufacturer?: string | null;
  lot_no?: string | null;
}

// '엄마 반찬'처럼 이름이 애매한 음식의 종류 (서버 FoodKind)
export type FoodKind = 'KIMCHI' | 'NAMUL' | 'STIR_FRY' | 'BRAISED' | 'SOUP' | 'FRIED' | 'OTHER';

// 말로 한 등록 문장 해석 결과 (저장 전 후보)
export interface SpokenFood {
  name: string;
  expiry_date: string | null;
  storage_type: StorageType | null;
}

// 포장 사진 → 이름 후보: foods = 글자 안에 든 아는 재료 이름, candidates = 큰 글자 순 글자
export interface NameResult {
  foods: string[];
  candidates: string[];
  seconds: number;
}

export interface Reason {
  code: string;
  n: number | null;
  text: string;
}

export interface EatFirstEntry {
  recommendation_id: string;
  rank: number;
  reasons: Reason[];
  item: InventoryItem;
}

export interface EatFirstBatch {
  batch_id: string;
  algorithm_version: string;
  entries: EatFirstEntry[];
}

export interface OcrCandidate {
  date: string;
  precision: 'day' | 'month';
  raw: string;
  near_keyword: boolean;
  ambiguous: boolean;
  alternatives: string[]; // 같은 표기를 다르게 읽은 날짜들 (예: 일/월/연 vs 연/월/일)
  kind?: 'EXPIRY' | 'SELL_BY' | 'BEST_BEFORE' | 'MFG' | null; // QA-01: 날짜 옆 문구 종류(없으면 확인 불가)
}

export interface OcrResult {
  status?: 'NONE' | 'MFG_ONLY' | 'MULTIPLE' | 'SINGLE' | 'SINGLE_TYPE_UNKNOWN'; // QA-01
  best: OcrCandidate | null;
  candidates: OcrCandidate[];
  lines: string[];
  seconds: number;
}

export interface RecipeUse {
  item_id: string;
  name: string;
  days_left: number | null;
  urgent: boolean;
  amount: string; // 이 요리에 쓰는 양 (레시피 표기, 없으면 '')
  // M1.5: 남은 수량(모르면 null)·단위·레시피 양 초안(확인해야 저장)
  remaining?: string | number | null;
  unit?: string | null;
  draft_amount?: string | number | null;
}
export interface ItemUseInput { item_id: string; mode: 'ALL' | 'AMOUNT' | 'UNKNOWN'; amount?: number; unit?: string; from_recipe?: boolean }
export interface UseResult { item_id: string; name: string; mode: string; amount: string | null; unit: string | null; remaining: string | null; status: string;
  cost_low: number | null; cost_high: number | null }

export interface Reminder {
  date: string; // YYYY-MM-DD (현지)
  title: string;
  body: string;
  today_count: number;
  tomorrow_count: number;
}

export interface MonthSummary {
  month: string; // YYYY-MM
  eaten: number;
  discarded: number;
  expired: number;
  partial: number;
  eat_rate: number | null; // 다 먹음 / (다 먹음 + 버림 + 기한 지남), 기록 없으면 null
  via_eat_first: number;
  via_recipe: number;
  waste_value_low: number | null; // 버린 음식 구매 단위 가격 합 (추정)
  waste_value_high: number | null;
  waste_unpriced: number;
  wasted_top: { name: string; count: number }[];
}

export interface FoodNameSuggestion {
  name: string;
  source: 'mine' | 'common'; // mine: 내가 전에 등록 / common: 레시피 재료 이름
  last_days: number | null; // 지난번 등록 때 등록일 → 소비기한 일수 (mine 만)
}

export interface PriceInfo {
  unit: string; // 구매 단위 (예: 1모(300~380g))
  low: number; // 원
  high: number;
  survey_month: string; // YYYY-MM
}

export interface MissingIngredient {
  name: string;
  amount: string; // 레시피에 쓰는 양
  price: PriceInfo | null; // 구매 단위 가격 (참가격), 모르면 null
  optional: boolean; // 조금만 쓰는 양념·고명 (없으면 빼도 되는 재료)
  buy_hint: string | null; // 사는 개수 추정 (예: '약 3개 (1개 약 70g)'), 모르면 null
  cost_low: number | null; // 필요한 만큼 살 때 예상 금액 (무게당 가격이면 필요한 g 에 비례)
  cost_high: number | null;
  use_low: number | null; // 사는 값 중 이 요리에 쓰는 양만큼 (묶음 단위도 비율로 나눈 근사치), 모르면 cost 와 같음
  use_high: number | null;
  leftover_count: number; // 사면 남는 재료일 때: 이 재료 하나만 더 있으면 되는 다른 요리 수 (없으면 0)
  leftover_names: string[]; // 그 요리 이름 (최대 3개)
}

export interface StyleCount {
  style: string; // 국·탕·찌개, 조림, 볶음 …
  count: number; // 지금 냉장고로 만들 수 있는 요리 수
}

export interface RecipeSuggestion {
  recipe_id: string;
  source: 'FOODSAFETY' | 'YOUTUBE' | 'OWN'; // OWN: 밥경찰 자체 레시피
  name: string;
  category: string | null;
  image_url: string | null;
  url: string | null; // 유튜브 영상 주소
  video_id: string | null;
  channel_title: string | null;
  steps: string[] | null; // 식약처 레시피만
  uses: RecipeUse[];
  missing: MissingIngredient[]; // 더 필요한 재료 (기본 양념 제외)
  missing_price_low: number | null; // 가격 아는 재료만 더한 범위 (원)
  missing_price_high: number | null;
  missing_use_low: number | null; // 위 금액 중 이 요리에 쓰는 만큼
  missing_use_high: number | null;
  missing_unpriced: number; // 가격 모르는 '더 필요' 재료 수 (빼도 되는 양념 제외)
  easy: boolean; // 재료 8개 이하 (쉬운 요리)
  tags: string[];
  attribution: string;
  recommendation_id: string | null; // 이 카드의 노출 기록 id (펼침·유튜브·요리했어요에 같이 보낸다)
}

// POST /recipes/suggest 응답. 화면에 그린 뒤 markRecipesShown 을 불러야 노출로 집계된다.
export interface RecipeBatch {
  batch_id: string;
  algorithm_version: string;
  suggestions: RecipeSuggestion[];
}

export type RecipeEventType = 'EXPANDED' | 'YOUTUBE_OPENED';

// 요리 화면 모드: 임박 재료로 / 냉장고 재료로 / 재료 조금 부족(예전 이름 '조금만 사면'). shop 정렬: 적게 사는 순 / 싸게 사는 순
export type RecipeMode = 'urgent' | 'fridge' | 'shop';
export type ShopSort = 'count' | 'price';

// 식후 불편감 (민감정보, 별도 동의)
export type SymptomType =
  | 'STOMACH_PAIN'
  | 'DIARRHEA'
  | 'VOMITING'
  | 'NAUSEA'
  | 'RASH'
  | 'HEARTBURN'
  | 'FEVER'
  | 'BLOODY_STOOL'
  | 'BLOATING'
  | 'OTHER';

export interface SymptomLog {
  id: string;
  occurred_at: string;
  symptoms: SymptomType[];
  severity: number; // 옛 기록 1 약함 · 2 보통 · 3 심함 / 새 기록 1~5
  severity_scale?: number; // 3 = 옛 기록, 5 = M1 이후
  onset_precision?: 'EXACT' | 'APPROX' | 'UNKNOWN' | null;
  absent_symptoms?: SymptomType[];
  contact_with_sick?: 'YES' | 'NO' | 'UNKNOWN' | null;
  ongoing?: boolean | null;
  gi_duration_hours?: number | null;
}

// M1: 증상 시작 시각 기준 공식 잠복기·증상·식품군 비교 (진단 아님, 확률 없음)
export interface SymptomReport {
  symptoms: SymptomType[];
  absent_symptoms: SymptomType[];
  severity: number;
  severity_scale: 5;
  onset_at: string | null;
  onset_precision: 'EXACT' | 'APPROX' | 'UNKNOWN';
  onset_window_hours: number;
  onset_from?: string; // M1.3 간편 입력 시간대
  onset_to?: string;
  contact_with_sick: 'YES' | 'NO' | 'UNKNOWN' | null;
  ongoing: boolean | null;
  gi_duration_hours: number | null;
}

export interface M1CauseCheck {
  cause_id: string;
  name: string;
  time: 'WITHIN' | 'PARTIAL' | 'OUTSIDE' | 'TIME_UNKNOWN';
  range_min_h: number;
  range_max_h: number;
  typical: boolean | null;
  symptom: 'MATCH' | 'PARTIAL' | 'DIFFERENT' | 'INSUFFICIENT';
  symptom_matched: string[];
  symptom_absent_main: string[];
  food: 'MATCH' | 'NO_MATCH' | 'UNKNOWN' | 'NOT_SPECIFIED';
  food_matched: string[];
}

export interface M1Meal {
  record_id: string;
  kind: 'fridge_eaten' | 'fridge_recipe' | 'meal';
  name: string;
  at: string;
  time_basis: 'recorded' | 'eaten';
  eaten_confirmed: boolean;
  elapsed_lo_h: number | null;
  elapsed_hi_h: number | null;
  state: 'TSF' | 'TS' | 'T' | 'UNKNOWN' | 'NONE';
  state_label: string;
  rank: number;
  groups: string[];
  causes: M1CauseCheck[];
  outside_count: number;
  unknowns: string[];
  duplicates: number;
  repeat_eaten: number;
  repeat_followed: number;
}

export interface M1Result {
  variant: string;
  symptom: SymptomLog;
  onset_precision: string;
  onset_earliest: string | null;
  onset_latest: string | null;
  window_hours: number;
  meals: M1Meal[];
  after_onset: { record_id: string; name: string; at: string }[];
  out_of_window: number;
  red_flags: string[];
  seek_care: string[];
  seek_care_source: string;
  non_food_notes: string[];
  limits: string[];
  states: Record<string, string>;
  kb_version: string;
  notice: string;
}

export interface TimelineItem {
  kind: 'meal' | 'symptom';
  at: string;
  label: string;
  detail: string;
}

export interface M1Sources {
  kb_version: string;
  rule_note: string;
  sources: { id: string; title: string; publisher: string; published: string | null; accessed: string; url: string; note: string }[];
  causes: { cause_id: string; name: string; range_min_h: number; range_max_h: number; ranges: string[] }[];
  out_of_scope: string[];
  warnings: string[];
}

export interface SymptomSuspect {
  item_id: string;
  source: 'fridge' | 'meal'; // 냉장고 재료 / 먹은 것 기록
  rank: number; // 1~3 = 원인 후보 TOP3
  name: string;
  last_eaten_at: string;
  hours_before: number;
  times_eaten: number;
  level: '높음' | '보통' | '낮음'; // 확인해 볼 순서 (원인 판정 아님)
  reasons: { code: string; text: string }[];
  dining_type: DiningType | null;
  advice: string | null; // 직접 조리: 남은 재료 확인 / 외식: 가게 조리·보관
  notes: string[]; // 알아두기 (식중독 가능성 설명)
}

// 먹은 것 기록 (냉장고 밖 식사)
export type DiningType = 'DIRECT_COOK' | 'DINING_OUT' | 'UNKNOWN';
export type MealFeature = 'SPICY' | 'OILY' | 'UNDERCOOKED' | 'LONG_STORED' | 'DOUBTFUL' | 'RAW';

export interface Meal {
  id: string;
  name: string;
  eaten_at: string;
  dining_type: DiningType;
  features: MealFeature[];
  main_ingredients: string[] | null;
  eaten_precision?: 'EXACT' | 'RANGE' | 'DATE' | 'UNKNOWN' | null; // FINAL-2: UNKNOWN 이면 eaten_at 은 기록한 시각
  eaten_latest?: string | null;
  recorded_at?: string | null;
}

export interface FoodWarning {
  code: string;
  text: string;
}

export interface ProfileItem {
  label: string;
  count: number;
  total: number;
}

export interface SymptomCheck {
  symptom: SymptomLog;
  window_start: string;
  suspects: SymptomSuspect[];
  care_day: number; // 증상 시작 후 며칠째
  care: string[]; // 일자별 행동 안내
  notice: string; // 진단 아님 안내 (고정 문구)
  seek_care: string; // 바로 병원에 가야 하는 경우 (고정 문구)
}

// 사진 1장. 폰에서는 uri, 웹에서는 File 객체를 쓴다.
export interface PhotoInput {
  uri: string;
  mimeType?: string | null;
  fileName?: string | null;
  file?: Blob | null;
}

export interface NewItem {
  custom_name: string;
  expiry_date?: string | null;
  expiry_source?: 'MANUAL' | 'OCR';
  opened_date?: string | null;
  storage_type?: StorageType | null;
  food_kind?: FoodKind | null;
  main_ingredients?: string[] | null;
  // M1.5/M4 (선택): 처음 수량·단위, 제품 식별 정보(회수 정보 대조)
  quantity?: number | null;
  quantity_unit?: string | null;
  barcode?: string | null;
  manufacturer?: string | null;
  lot_no?: string | null;
}

// --- 이웃 나눔 (친구 프로젝트 이웃냉장고 기능 병합, 2026-11-24) ---
export type TradeType = 'SHARE' | 'TRADE' | 'FREE_MEAL';
export type SharePostStatus = 'ACTIVE' | 'RESERVED' | 'COMPLETED' | 'EXPIRED' | 'DELETED';
export type ShareSort = 'distance' | 'expiry';

export interface ShareProfile {
  user_id: string;
  nickname: string | null;
  neighborhood_name: string | null;
  has_location: boolean; // 좌표가 있으면 거리로, 없으면 같은 동네 이름으로만 찾는다
  search_radius_km: number;
  ready: boolean;
  notify_reviews: boolean; // 새 후기 배지 받기
}

export interface ShareProfileInput {
  nickname: string;
  neighborhood_name: string;
  latitude?: number;
  longitude?: number;
  clear_location?: boolean;
  search_radius_km: number;
  notify_reviews?: boolean;
}

export interface SharePost {
  id: string;
  item_name: string;
  description: string | null;
  expiry_date: string;
  days_left: number;
  trade_type: TradeType;
  status: SharePostStatus;
  neighborhood_name: string;
  place_name: string | null;
  distance_km: number | null; // 둘 다 위치가 있을 때만
  nickname: string;
  is_mine: boolean;
  from_fridge: boolean;
  created_at: string;
  owner_id: string;
  liked: boolean;
  like_count: number;
  photo_url: string | null; // API_URL 뒤에 붙이는 경로
  weight_grams: number | null;
  allergens: string[]; // 표시 이름 (예: '대두')
  allergen_warning: string[]; // 내가 고른 알레르기와 겹치는 것
}

export interface NewSharePost {
  inventory_item_id?: string;
  item_name?: string;
  expiry_date?: string;
  trade_type: TradeType;
  description?: string;
  place_name?: string;
  weight_grams?: number;
  allergens?: string[]; // 식약처 알레르기 코드
  latitude?: number; // 이번 나눔만 '지금 위치'에서
  longitude?: number;
}

export interface LabelRead {
  item_name: string | null;
  expiry_date: string | null;
  weight_text: string | null;
  weight_grams: number | null;
  allergens: string[]; // 코드
  allergen_labels: string[];
  allergen_label_found: boolean; // false = 표시를 못 찾음 (없다는 뜻 아님)
}

export interface ChatMessage {
  id: string;
  seq: number;
  body: string;
  is_mine: boolean;
  sent_at: string;
  read: boolean;
}

export interface ChatRoom {
  id: string;
  post: SharePost;
  other_nickname: string;
  other_user_id: string;
  i_am_owner: boolean;
  meet_at: string | null;
  meet_place: string | null;
  meet_status: 'PROPOSED' | 'ACCEPTED' | null;
  meet_proposed_by_me: boolean;
  last_message: ChatMessage | null;
  unread_count: number;
}

export interface PendingReview {
  post_id: string;
  item_name: string;
  partner_nickname: string;
  i_was_owner: boolean;
}

export interface ReceivedReview {
  rating: number;
  rating_label: string;
  praises: string[];
  item_name: string;
  reviewer_nickname: string;
  created_at: string;
  is_new: boolean;
}

export interface NeighborProfile {
  user_id: string;
  nickname: string;
  neighborhood_name: string | null;
  manner_temperature: number;
  review_count: number;
  completed_count: number;
  active_count: number;
  praises: { praise: string; count: number }[];
  is_me: boolean;
  chat_partner_count: number;
  shared_kg: number;
  carbon_saved_kg: number; // 추정치
}

export interface ShareBadges {
  unread_chats: number;
  pending_reviews: number;
  new_reviews: number;
  total: number;
}

export interface ReviewOptions {
  ratings: Record<string, string>;
  positive: string[];
  negative: string[];
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

function errorMessage(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { msg?: string };
    if (first.msg) return first.msg.replace(/^Value error, /, '');
  }
  return `요청에 실패했어요 (${status})`;
}


// M1.1: 식사 기록 확인(실제 섭취 여부·시각) + 확인할 식사 이력 + 한 번에 하나씩 추가 질문 (진단 아님, 확률 없음)
export type IntakeStatus = 'RECORD' | 'EATEN' | 'PARTIAL' | 'NOT_EATEN' | 'UNKNOWN';
export interface MealRecordCheck {
  key: string;
  kind: 'cook' | 'fridge' | 'meal';
  kind_label: string;
  ref: string;
  name: string;
  record_at: string;
  intake: IntakeStatus;
  intake_label: string;
  eaten_times: (string | null)[][];
  ingredients: { name: string; basis: string }[];
}
export interface IntakeInput {
  record_kind: 'cook' | 'fridge' | 'meal';
  record_ref: string;
  status: 'EATEN' | 'PARTIAL' | 'NOT_EATEN' | 'UNKNOWN';
  precision?: 'EXACT' | 'RANGE' | 'DATE' | 'UNKNOWN' | 'SAME_AS_RECORD';
  times?: string[];
  earliest?: string;
  latest?: string;
  date?: string;
}
export interface M11Evidence {
  cause: string;
  time: string;
  time_text: string;
  symptom: string;
  food: string;
  food_matched: string[];
  food_basis: string[];
}
export interface M11Candidate {
  key: string;
  kind_label: string;
  name: string;
  layer: number;
  intake_label: string;
  exposures: (string | null)[][];
  elapsed: (number | null)[][];
  time_summary: string[];
  groups: Record<string, string[]>;
  ingredients: string[];
  m0_level: string | null;
  m0_reasons: string[];
  evidence: M11Evidence[];
  unknowns: string[];
  conflicts: string[];
}
export interface M11Question {
  qid: string;
  qtype: 'EATEN' | 'TIME' | 'INGR' | 'MISSING';
  text: string;
  options: string[];
  record_at: string | null;
  choices: string[];
}
export interface M11Result {
  version: string;
  demo: boolean;
  rule: string;
  abstain: boolean;
  abstain_reason: string | null;
  layers: M11Candidate[][];
  time_unknown: M11Candidate[];
  excluded: { key: string; name: string; reason: string }[];
  out_of_window: number;
  red_flags: string[];
  seek_care: string[];
  non_food_notes: string[];
  limits: string[];
  question: M11Question | null;
  question_end_reason: string | null;
  answered: number;
  effect: string | null;
  notice: string;
}
// M1.2: 섭취 단위 + 기록 범위 확인 + 탐색형(기록 안 한 식사 찾기)·확인형 질문
export interface M12Result extends Omit<M11Result, 'question' | 'rule'> {
  links: Record<string, { text: string; status: string }[]>;
  coverage: Record<string, string>;
  days: Record<string, { eaten: number; cook_only: number; time_unknown: number }>;
  n_candidates: number;
  question: (Omit<M11Question, 'qtype'> & { qtype: M11Question['qtype'] | 'EXPLORE' | 'TIME_UNKNOWN' }) | null;
  question_kind: 'EXPLORE' | 'CONFIRM' | null;
  // M1.4: 확인 범위 날짜 · 범위 안내 · '그 이전 식사도 확인하기' 가능 여부
  range_dates?: Record<string, { label: string; from: string; to: string }>;
  scope_note?: string | null;
  far_available?: boolean;
}
export interface MealInput {
  name: string;
  origin?: 'HOME' | 'EAT_OUT' | 'DELIVERY' | 'SNACK' | 'LEFTOVER' | 'OTHER';
  precision: 'EXACT' | 'DATE' | 'RANGE' | 'UNKNOWN';
  eaten_at?: string;
  date?: string;
  earliest?: string;
  latest?: string;
  keep_general?: boolean;
}
// M1.3: 요리 뒤 식사 결과 · 남은 음식 · 한 문장 초안 · 최근 음식
export type CookChoice = 'ALL' | 'PARTIAL' | 'NOT_YET' | 'NOT_EATEN' | 'LATER';
export interface LeftoverInput { storage?: 'FRIDGE' | 'FREEZER' | 'ROOM' | 'UNKNOWN'; scope?: 'MY_PORTION' | 'WHOLE' | 'UNKNOWN'; amount?: 'LITTLE' | 'HALF' | 'LOTS' | 'UNKNOWN' }
export interface Leftover {
  id: string; cook_ref: string; name: string; cooked_at: string; storage: string | null; storage_label: string;
  amount_label: string | null; scope: string | null; status: string; status_label: string; stored_at: string | null;
  eaten_count: number; history: string[];
}
export interface MealDraft {
  name: string; day: string | null; day_label: string | null; slot: string | null; precision: 'EXACT' | 'RANGE' | 'DATE' | 'UNKNOWN';
  earliest: string | null; latest: string | null; origin: MealInput['origin'] | null; partial: boolean; notes: string[];
  source_text: string; link_candidates: { kind: 'leftover' | 'cook'; id: string; label: string }[];
  // M1.4: 섭취 상태(EATEN 만 기본 저장) · 확인 필요(DAY 날짜 / YEAR 연도 / AMPM 오전·오후 / TIME) · 같은 식사 묶음
  status?: 'EATEN' | 'NOT_EATEN' | 'PLANNED' | 'UNCERTAIN'; status_label?: string; needs?: string[]; group?: number;
  approx?: boolean; made_day?: string | null;
}
// M1.4 식후 상태·반복 섭취·보관 이력
export interface MealCheckItem { state: 'OK' | 'UNCOMFORTABLE' | 'DK'; label: string; observed: string; symptom_linked: boolean }
export interface MealCheckTarget { key: string; name: string; eaten: string; leftover: boolean; checks: MealCheckItem[] | null }
export interface StorageReview {
  category: 'COMPARABLE' | 'OUTSIDE' | 'INSUFFICIENT' | 'UNKNOWN_STORAGE' | 'NOT_APPLICABLE'; label: string; timeline: string[];
  checks: { rule: string; category: string; text: string }[]; missing: string[];
  sources: { org: string; title: string; date: string; url: string; quote: string }[]; notice: string;
}
export interface RepeatTally {
  level: 'NAME' | 'INGREDIENT' | 'PURCHASE' | 'BATCH'; label: string; basis: string; intakes: number; confirmed: number; period: string;
  planned_note?: string;
  checks: { meals_with_check: number; ok_only: number; uncomfortable_only: number; both_ok_and_uncomfortable: number; dk_only: number;
    no_check: number; check_events: number } | null;
}
export interface RepeatSummary { target: string; name: string; levels: RepeatTally[]; notice: string }
export interface M14Item {
  key: string; name: string; eaten: string; range: 'NEAR' | 'FAR'; relation: string; relation_label: string;
  storage: StorageReview | null; repeat_brief: string; repeat: RepeatSummary; checks: { label: string; observed: string; after_hours: number | null }[];
}
export interface M14Detail {
  range: { onset: string; onset_basis: string; near: { from: string; to: string; label: string }; far: { from: string; to: string; label: string } };
  items: M14Item[]; time_unknown: { key: string; name: string }[]; scope_note: string; notice: string;
}
// 저장 버튼 한 번 = 키 하나. 실패 뒤 다시 보낼 때 같은 키를 쓰면 서버가 한 번만 저장한다.
export function newRequestKey(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}
const keyHeader = (key?: string) => (key ? { 'Idempotency-Key': key } : undefined);
export interface M12Answer extends Omit<M11Answer, 'value'> {
  value: M11Answer['value'] | 'NONE' | 'PARTIAL';
  meals?: MealInput[];
  force_duplicate?: boolean;
}
export interface M11Answer {
  qid: string;
  value: 'YES_SAME' | 'LATER' | 'NO' | 'DK' | 'SAME' | 'ENTER' | 'ADD' | 'SKIP';
  times?: string[];
  ranges?: string[][];
  ingredients?: string[];
  meal_name?: string;
  meal_at?: string;
}

async function request<T>(path: string, init: RequestInit & { token?: string | null } = {}): Promise<T> {
  const { token, headers, ...rest } = init;
  // 공개 체험판(EXPO_PUBLIC_DEMO=1): 서버 대신 이 브라우저 안의 가짜 서버가 답한다 (src/demo/server.ts)
  if (IS_DEMO) {
    try {
      return (await demoRequest(path, rest)) as T;
    } catch (e) {
      if (isDemoError(e)) throw new ApiError(e.status, e.message);
      throw new ApiError(500, '체험판에서 오류가 났어요. 정보 화면에서 체험판을 처음으로 되돌려 보세요.');
    }
  }
  // FormData(사진 업로드)는 브라우저/RN 이 boundary 포함 Content-Type 을 직접 붙인다.
  const isForm = typeof FormData !== 'undefined' && rest.body instanceof FormData;
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...rest,
      headers: {
        ...(isForm ? {} : { 'Content-Type': 'application/json' }),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...headers,
      },
    });
  } catch {
    throw new ApiError(0, '서버에 연결할 수 없어요. 서버가 켜져 있는지 확인해 주세요.');
  }
  if (response.status === 204) return undefined as T;
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, errorMessage(body, response.status));
  return body as T;
}

// --- M1.5 ~ M4 ---
export interface ItemUses { item_id: string; name: string; unit: string | null; quantity: string | null; remaining: string | null; remaining_note: string | null;
  uses: { cook_ref: string; recipe: string; at: string; mode: string; amount: string | null; from_recipe: boolean }[] }
export interface RecallStatus { key_configured?: boolean; source: string; official_url: string; last_try: string | null; last_status: string; last_message: string;
  last_success: string | null; cached_notices: number; fresh: boolean; notice: string }
export interface RecallMatch { item_id: string; item: string; level: 'A' | 'B' | 'C'; level_label: string; matched: string[]; to_check: string[];
  order_uncertain?: boolean; order_note?: string;
  notice: { source: string; mock: boolean; product_name: string; maker: string | null; barcode: string | null; mnf_date: string | null; expiry: string | null;
    reason: string | null; registered: string | null; url: string | null; fetched_at: string };
  history: { purchased: string; in_fridge: boolean; cooks: { recipe: string; at: string; eaten: string }[]; ate_directly: string[] } }
export interface RecallPayload { status: RecallStatus; matches: RecallMatch[]; lacking_info: { count: number; items: string[]; text: string; label: string }; notice: string }
export interface SharedMealRow { id: string; title: string; role: 'OWNER' | 'MEMBER'; created: string; health_share: boolean }
export interface SharedMealDetail { id: string; title: string; my_role: string; my_health_share: boolean;
  items: { id: string; name: string; made: string | null; ingredients: { name: string; basis: string; purchase: boolean; lot: string | null }[] }[];
  people: { label: string; me: boolean; role: string; intakes: { item: string; status: string; when: string | null }[];
    health: { shared: boolean; text: string | null; symptoms?: { types: string[]; onset: string }[]; checks?: { state: string; observed: string }[] } }[];
  common: { level: string; label: string; what: string; members: string[]; via: string[] }[]; unconfirmed: string[]; notice: string }
export interface ContactView {
  pairs: { source: { name: string; unit_id: string | null; cook_ref: string; dish: string; group: string }; target: { name: string; cook_ref: string; dish: string };
    tool: string; question: string; options: [string, string][] }[];
  paths: { id: string; state: string; state_label: string; chain: string[]; text: string }[];
  sources: { topic: string; org: string; title: string; date: string; url: string; quote: string }[]; notice: string }
export interface SummaryView { sections: { key: string; title: string; lines: string[]; basic: boolean; health: boolean; others: boolean }[];
  selected: string[]; text: string; notice: string }

// FINAL-1 데모 모드 (서버 데모 세션 — 가상 기록, 일반 계정과 분리)
export interface DemoStart {
  device_key: string; access_token: string; scenario: string; scenario_label: string; seconds: number;
  counts: Record<string, number>; notice: string;
}
export interface DemoMe { is_demo: boolean; scenario: string | null; scenario_label: string | null; seeded_at: string | null; notice: string | null }

// FINAL-2 배 아파요 종합 결과 (음식별)
export interface OverviewMeal {
  key: string; name: string; kind: string; leftover: boolean; direct: boolean; intake_at: string | null; intake_label: string; nth_label?: string;
  status: 'EVIDENCE' | 'SIMILAR' | 'GENERAL' | 'NO_CLEAR' | 'INSUFFICIENT'; status_label: string;
  candidates: { cause_id: string; name: string; basis: string; tier?: string; tier_label?: string }[]; hard_to_separate: string[][];
  shared_evidence?: string[]; distinguishing_evidence?: { cause: string; axes: string[] }[];
  specific?: string[]; general?: string[]; recall?: { product: string; reason: string | null; mock: boolean; scope_checked: boolean }[];
  confirmed: string[]; conflicts: string[]; unknown: string[]; food_management: string[]; time_symptom_only: string[];
}
export interface Overview {
  symptom_id: string; demo: boolean; onset: string; red_flags: string[]; red_flag_first: boolean; seek_care: string;
  summary: { state: 'HAS_FOCUS' | 'GENERAL_ONLY' | 'NO_CLEAR' | 'INSUFFICIENT' | 'NO_MEALS'; causes: string[]; general?: string[]; hard_to_separate: string[]; focus_keys: string[];
    top_meal: { key: string; name: string; nth_label?: string | null; intake_label: string; status: string; status_label: string } | null; other_focus: number };
  meals: OverviewMeal[];
  question: { id: string; text: string; target: string; target_name: string; options: [string, string][]; related: string[]; why: string } | null;
  unverified_red_flags?: string[]; // QA-03: 기록으로 판단할 수 없는 공식 위험 신호(기록 안 함 ≠ 없음)
  questions?: { id: string; text: string; target: string; target_name: string; options: [string, string][]; related: string[]; why: string }[]; // QA-03: '더 자세히'일 때 음식마다 하나
  default_questions?: number;
  more_questions_available: boolean; answered: { question_id: string; target: string | null; answer: string }[];
  actions: { target: string; text: string; source: string }[]; care: string[];
  repeat: { same_purchase_dishes: string[]; summary: string[]; persistent: boolean; recurrence: number; note: string;
    purchase_compare?: { name: string; exposures: number; dishes: string[]; ok: number; uncomfortable: number; unknown: number; symptom_events: number }[]; purchase_note?: string | null } | null;
  no_meals_hint: string | null; notice: string; limit_text?: string;
}

export const api = {
  overview: (token: string, id: string, more = false) => request<Overview>(`/symptoms/${id}/overview${more ? '?more=true' : ''}`, { token }),
  // EXP-RECOVERY-02: 경과 기록·상태별 식사 안내(추천은 기록을 만들지 않음)
  mealGuide: (token: string, id: string) => request<MealGuide>(`/symptoms/${id}/meal-guide`, { token }),
  observations: (token: string, id: string) => request<ObservationList>(`/symptoms/${id}/observations`, { token }),
  addObservation: (token: string, id: string, body: Record<string, unknown>) =>
    request<{ id: string; state: string }>(`/symptoms/${id}/observations`, { method: 'POST', token, body: JSON.stringify(body) }),
  demoScenarios: () => request<{ enabled: boolean; scenarios: { key: string; label: string }[]; notice: string }>('/demo/scenarios'),
  demoStart: (scenario: string) => request<DemoStart>('/demo/start', { method: 'POST', body: JSON.stringify({ scenario }) }),
  demoMe: (token: string) => request<DemoMe>('/demo/me', { token }),
  demoReset: (token: string) => request<DemoStart>('/demo/reset', { method: 'POST', token }),
  demoEnd: (token: string) => request<{ ended: boolean }>('/demo/end', { method: 'POST', token }),
  // --- 이웃 나눔 ---
  shareProfile: (token: string) => request<ShareProfile>('/share/me', { token }),
  updateShareProfile: (token: string, body: ShareProfileInput) =>
    request<ShareProfile>('/share/me', { method: 'PUT', body: JSON.stringify(body), token }),
  sharePosts: (token: string, sort: ShareSort, tradeType: TradeType | null) =>
    request<SharePost[]>(`/share/posts?sort=${sort}${tradeType ? `&trade_type=${tradeType}` : ''}`, { token }),
  mySharePosts: (token: string) => request<SharePost[]>('/share/posts/mine', { token }),
  sharePost: (token: string, id: string) => request<SharePost>(`/share/posts/${id}`, { token }),
  createSharePost: (token: string, body: NewSharePost) =>
    request<SharePost>('/share/posts', { method: 'POST', body: JSON.stringify(body), token }),
  setSharePostStatus: (token: string, id: string, status: SharePostStatus, completedRoomId: string | null = null) =>
    request<SharePost>(`/share/posts/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ status, ...(completedRoomId ? { completed_room_id: completedRoomId } : {}) }),
      token,
    }),
  likedSharePosts: (token: string) => request<SharePost[]>('/share/posts/liked', { token }),
  likeSharePost: (token: string, id: string, like: boolean) =>
    request<SharePost>(`/share/posts/${id}/like`, { method: like ? 'PUT' : 'DELETE', token }),
  uploadSharePhoto: (token: string, id: string, photo: PhotoInput) => {
    const form = new FormData();
    const type = photo.mimeType ?? 'image/jpeg';
    const name = photo.fileName ?? 'photo.jpg';
    if (photo.file) form.append('image', photo.file, name);
    else form.append('image', { uri: photo.uri, name, type } as unknown as Blob);
    return request<SharePost>(`/share/posts/${id}/photo`, { method: 'POST', body: form, token });
  },
  reviewOptions: (token: string) => request<ReviewOptions>('/share/reviews/options', { token }),
  pendingReviews: (token: string) => request<PendingReview[]>('/share/reviews/pending', { token }),
  createReview: (token: string, postId: string, rating: number, praises: string[]) =>
    request<PendingReview>('/share/reviews', {
      method: 'POST',
      body: JSON.stringify({ post_id: postId, rating, praises }),
      token,
    }),
  receivedReviews: (token: string, userId: string | null = null) =>
    request<ReceivedReview[]>(`/share/reviews/received${userId ? `?user_id=${userId}` : ''}`, { token }),
  markReviewsSeen: (token: string) => request<void>('/share/reviews/seen', { method: 'POST', token }),
  neighborProfile: (token: string, userId: string) =>
    request<NeighborProfile>(`/share/users/${userId}/profile`, { token }),
  shareBadges: (token: string) => request<ShareBadges>('/share/badges', { token }),
  readShareLabel: (token: string, photo: PhotoInput) => {
    const form = new FormData();
    const type = photo.mimeType ?? 'image/jpeg';
    const name = photo.fileName ?? 'photo.jpg';
    if (photo.file) form.append('image', photo.file, name);
    else form.append('image', { uri: photo.uri, name, type } as unknown as Blob);
    return request<LabelRead>('/share/label', { method: 'POST', body: form, token });
  },
  deleteShareData: (token: string) => request<void>('/share/me', { method: 'DELETE', token }),
  openChat: (token: string, postId: string) =>
    request<ChatRoom>(`/share/posts/${postId}/chat`, { method: 'POST', token }),
  chats: (token: string) => request<ChatRoom[]>('/share/chats', { token }),
  chat: (token: string, roomId: string) => request<ChatRoom>(`/share/chats/${roomId}`, { token }),
  chatMessages: (token: string, roomId: string, afterSeq: number) =>
    request<ChatMessage[]>(`/share/chats/${roomId}/messages?after_seq=${afterSeq}`, { token }),
  sendChat: (token: string, roomId: string, body: string) =>
    request<ChatMessage>(`/share/chats/${roomId}/messages`, { method: 'POST', body: JSON.stringify({ body }), token }),
  markChatRead: (token: string, roomId: string) =>
    request<void>(`/share/chats/${roomId}/read`, { method: 'POST', token }),
  proposeMeet: (token: string, roomId: string, meetAt: string, meetPlace: string) =>
    request<ChatRoom>(`/share/chats/${roomId}/appointment`, {
      method: 'PUT',
      body: JSON.stringify({ meet_at: meetAt, meet_place: meetPlace }),
      token,
    }),
  acceptMeet: (token: string, roomId: string) =>
    request<ChatRoom>(`/share/chats/${roomId}/appointment/accept`, { method: 'POST', token }),
  // 기기 키로 계정 받기 (없으면 서버가 만든다). 로그인 화면 대신 앱 시작 시 호출.
  recoveryCodeStatus: (token: string) =>
    request<{ exists: boolean; created_at: string | null }>('/auth/recovery-code', { token }),
  // 새 복구 코드 (예전 코드는 무효). 원문은 이 응답에서만 받을 수 있다.
  createRecoveryCode: (token: string) =>
    request<{ recovery_code: string; created_at: string }>('/auth/recovery-code', { method: 'POST', token }),
  // 복구 코드 + 이 기기에서 새로 만든 기기 키 → 예전 계정의 토큰
  recover: (recoveryCode: string, deviceKey: string) =>
    request<{ access_token: string }>('/auth/recover', {
      method: 'POST',
      body: JSON.stringify({ recovery_code: recoveryCode, device_key: deviceKey }),
    }),
  device: (deviceKey: string) =>
    request<{ access_token: string }>('/auth/device', {
      method: 'POST',
      body: JSON.stringify({ device_key: deviceKey }),
    }),
  signup: (email: string, password: string) =>
    request<{ access_token: string }>('/auth/signup', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  login: (email: string, password: string) =>
    request<{ access_token: string }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  logout: (token: string) => request<void>('/auth/logout', { method: 'POST', token }),
  listItems: (token: string) => request<InventoryItem[]>('/inventory', { token }),
  // 시연용 예시 냉장고: 음식을 넣은 적 없는 계정에만 (그 밖엔 409)
  seedDemo: (token: string) => request<InventoryItem[]>('/inventory/demo', { method: 'POST', token }),
  createItem: (token: string, item: NewItem) =>
    request<InventoryItem>('/inventory', { method: 'POST', body: JSON.stringify(item), token }),
  act: (
    token: string,
    itemId: string,
    actionType: ActionType,
    options: { remainingRatio?: string; recommendationId?: string } = {},
  ) =>
    request<{ action_id: string; item: InventoryItem }>(`/inventory/${itemId}/actions`, {
      method: 'POST',
      token,
      body: JSON.stringify({
        action_type: actionType,
        remaining_ratio: options.remainingRatio ?? null,
        recommendation_id: options.recommendationId ?? null,
      }),
    }),
  // 원탭 기록 되돌리기: 이 재료의 가장 최근 기록만, 10분 안에만 (서버가 확인)
  undoAction: (token: string, itemId: string, actionId: string) =>
    request<InventoryItem>(`/inventory/${itemId}/actions/${actionId}/undo`, { method: 'POST', token }),
  eatFirst: (token: string, limit = 3) =>
    request<EatFirstBatch>(`/eat-first?limit=${limit}`, { method: 'POST', token }),
  parseSpeech: (token: string, text: string) =>
    request<SpokenFood[]>('/foods/parse-speech', { method: 'POST', token, body: JSON.stringify({ text }) }),
  readName: (token: string, photo: PhotoInput) => {
    const form = new FormData();
    const type = photo.mimeType ?? 'image/jpeg';
    const name = photo.fileName ?? 'photo.jpg';
    if (photo.file) form.append('image', photo.file, name);
    else form.append('image', { uri: photo.uri, name, type } as unknown as Blob);
    return request<NameResult>('/ocr/name', { method: 'POST', body: form, token });
  },
  readExpiry: (token: string, photo: PhotoInput) => {
    const form = new FormData();
    const type = photo.mimeType ?? 'image/jpeg';
    const name = photo.fileName ?? 'photo.jpg';
    if (photo.file) {
      form.append('image', photo.file, name);
    } else {
      // React Native 의 FormData 파일 표기
      form.append('image', { uri: photo.uri, name, type } as unknown as Blob);
    }
    return request<OcrResult>('/ocr/expiry', { method: 'POST', body: form, token });
  },
  // '이 요리 했어요': 고른 냉장고 음식을 한 번에 '다 먹음' 으로 기록 (하나라도 실패하면 전부 취소)
  cooked: (token: string, recipeId: string, itemIds: string[], recommendationId: string | null = null, uses?: ItemUseInput[], key?: string) =>
    request<{ recipe_id: string; consumed_item_ids: string[]; cook_ref?: string | null; uses?: UseResult[] }>(`/recipes/${recipeId}/cooked`, {
      method: 'POST',
      body: JSON.stringify(uses && uses.length ? { uses, recommendation_id: recommendationId } : { item_ids: itemIds, recommendation_id: recommendationId }),
      token,
      headers: keyHeader(key),
    }),
  // QA-01: '이 요리 했어요' 한 번을 통째로 되돌린다(먹은 기록·남은 음식이 붙으면 서버가 거절)
  undoCook: (token: string, cookRef: string) =>
    request<{ cook_ref: string; restored: { item_id: string; name: string; remaining: number | null; unit: string | null }[] }>(
      `/recipes/cooks/${encodeURIComponent(cookRef)}/undo`, { method: 'POST', token }),
  // 추천과 함께 카드마다 순위·당시 상태를 서버에 기록한다 (로깅 없는 추천은 내보내지 않는다)
  suggestRecipes: (
    token: string,
    style: string | null = null,
    limit = 5,
    mode: RecipeMode = 'urgent',
    sort: ShopSort = 'count',
  ) =>
    request<RecipeBatch>(
      `/recipes/suggest?limit=${limit}&mode=${mode}&sort=${sort}${style ? `&style=${encodeURIComponent(style)}` : ''}`,
      { method: 'POST', token },
    ),
  markRecipesShown: (token: string, batchId: string) =>
    request<void>(`/recipes/batches/${batchId}/shown`, { method: 'POST', token }),
  recipeEvent: (token: string, recommendationId: string, eventType: RecipeEventType) =>
    request<void>(`/recipes/recommendations/${recommendationId}/events`, {
      method: 'POST',
      token,
      body: JSON.stringify({ event_type: eventType }),
    }),
  upcomingReminders: (token: string, days = 7) =>
    request<Reminder[]>(`/reminders/upcoming?days=${days}`, { token }),
  monthStats: (token: string, month: string | null = null) =>
    request<{ current: MonthSummary; previous: MonthSummary }>(
      `/stats/month${month ? `?month=${month}` : ''}`,
      { token },
    ),
  suggestFoods: (token: string, q: string) =>
    request<FoodNameSuggestion[]>(`/foods/suggest?q=${encodeURIComponent(q)}`, { token }),
  recipeStyles: (token: string, mode: RecipeMode = 'urgent') =>
    request<StyleCount[]>(`/recipes/styles?mode=${mode}`, { token }),
  symptomConsent: (token: string) =>
    request<{ enabled: boolean; consented_at: string | null }>('/symptoms/consent', { token }),
  giveSymptomConsent: (token: string) =>
    request<{ enabled: boolean; consented_at: string | null }>('/symptoms/consent', { method: 'POST', token }),
  // 동의 철회: 불편감 기록을 전부 지운다
  withdrawSymptomConsent: (token: string) => request<void>('/symptoms/consent', { method: 'DELETE', token }),
  reportSymptom: (token: string, symptoms: SymptomType[], severity: number, hoursAgo: number) =>
    request<SymptomCheck>('/symptoms', {
      method: 'POST',
      token,
      body: JSON.stringify({ symptoms, severity, hours_ago: hoursAgo }),
    }),
  // M1 입력(증상 시작 시각·정확도·없었던 증상·1~5단계)으로 기록. 응답은 기존 M0 결과
  reportSymptomM1: (token: string, body: SymptomReport) =>
    request<SymptomCheck>('/symptoms', { method: 'POST', token, body: JSON.stringify(body) }),
  symptomM1: (token: string, id: string) => request<M1Result>(`/symptoms/${id}/m1`, { token }),
  symptomTimeline: (token: string, id: string) => request<TimelineItem[]>(`/symptoms/${id}/timeline`, { token }),
  m1Sources: () => request<M1Sources>('/symptoms/m1/sources'),
  symptomM11: (token: string, id: string) => request<M11Result>(`/symptoms/${id}/m11`, { token }),
  answerM11: (token: string, id: string, body: M11Answer) =>
    request<M11Result>(`/symptoms/${id}/m11/answer`, { method: 'POST', body: JSON.stringify(body), token }),
  symptomM12: (token: string, id: string, mode: 'simple' | 'detail' = 'simple', extend = false) =>
    request<M12Result>(`/symptoms/${id}/m12?mode=${mode}${extend ? '&extend=true' : ''}`, { token }),
  answerM12: (token: string, id: string, body: M12Answer, mode: 'simple' | 'detail' = 'simple') =>
    request<M12Result>(`/symptoms/${id}/m12/answer?mode=${mode}`, { method: 'POST', body: JSON.stringify(body), token }),
  addMeals: (token: string, meals: MealInput[], force = false, purpose: 'GENERAL' | 'SYMPTOM' = 'GENERAL', key?: string) =>
    request<{ added: number; replayed?: boolean }>(`/meal-facts/meals?purpose=${purpose}${force ? '&force_duplicate=true' : ''}`, {
      method: 'POST', body: JSON.stringify(meals), token, headers: keyHeader(key),
    }),
  cookOutcome: (token: string, cookRef: string, choice: CookChoice, when?: Record<string, string>, leftover?: LeftoverInput, key?: string,
    cooked?: Record<string, string>) =>
    request<{ choice: CookChoice; leftover: Leftover | null }>(`/cooks/${cookRef}/outcome`, {
      method: 'POST', body: JSON.stringify({ choice, ...(when ? { when } : {}), ...(leftover ? { leftover } : {}), ...(cooked ? { cooked } : {}) }), token,
      headers: keyHeader(key),
    }),
  leftovers: (token: string, all = false) => request<Leftover[]>(`/leftovers${all ? '?all=true' : ''}`, { token }),
  leftoverEvent: (token: string, id: string, body: { event: string; when?: Record<string, string>; reheated?: string; storage?: string; amount?: string }, key?: string) =>
    request<Leftover>(`/leftovers/${id}/events`, { method: 'POST', body: JSON.stringify(body), token, headers: keyHeader(key) }),
  parseMeals: (token: string, text: string) =>
    request<{ drafts: MealDraft[]; unparsed: string[]; supported: string; held?: { text: string; reason: string }[]; processing?: string }>(
      '/meal-facts/parse', { method: 'POST', body: JSON.stringify({ text }), token }),
  // M1.4
  mealCheckTargets: (token: string) => request<{ consent: boolean; items: MealCheckTarget[] }>('/meal-checks/targets', { token }),
  addMealCheck: (token: string, body: { intake_key: string; state: 'OK' | 'UNCOMFORTABLE' | 'DK'; symptom_id?: string }, key?: string) =>
    request<{ id: string; label: string; message: string; checks_for_meal: number; offer_symptom: boolean }>('/meal-checks', {
      method: 'POST', body: JSON.stringify(body), token, headers: keyHeader(key),
    }),
  repeatIntake: (token: string, key: string) => request<RepeatSummary>(`/repeat-intake/${encodeURIComponent(key)}`, { token }),
  leftoverReview: (token: string, id: string) =>
    request<{ name: string; overall: StorageReview; per_intake: StorageReview[] }>(`/leftovers/${id}/review`, { token }),
  symptomM14: (token: string, id: string) => request<M14Detail>(`/symptoms/${id}/m14`, { token }),
  // M1.5 ~ M4
  itemUses: (token: string, id: string) => request<ItemUses>(`/inventory/${id}/uses`, { token }),
  updateItem: (token: string, id: string, body: Record<string, unknown>) =>
    request<InventoryItem>(`/inventory/${id}`, { method: 'PATCH', body: JSON.stringify(body), token }),
  cookDoneTime: (token: string, ref: string, when: Record<string, string>) =>
    request<{ ok: boolean }>(`/cooks/${ref}/done-time`, { method: 'POST', body: JSON.stringify(when), token }),
  recallStatus: (token: string) => request<RecallStatus>('/recalls/status', { token }),
  recallRefresh: (token: string) => request<RecallStatus>('/recalls/refresh', { method: 'POST', token }),
  recallMatches: (token: string) => request<RecallPayload>('/recalls/matches', { token }),
  recallRecent: (token: string) => request<{ notices: (RecallMatch['notice'] & { registered: string | null })[] }>('/recalls/recent', { token }),
  symptomRecalls: (token: string, id: string) => request<RecallPayload>(`/symptoms/${id}/recalls`, { token }),
  sharedMeals: (token: string) => request<SharedMealRow[]>('/shared-meals', { token }),
  sharedMeal: (token: string, id: string) => request<SharedMealDetail>(`/shared-meals/${id}`, { token }),
  createSharedMeal: (token: string, title: string, records: { kind: string; ref: string }[], label: string) =>
    request<{ id: string }>('/shared-meals', { method: 'POST', body: JSON.stringify({ title, records, label }), token }),
  sharedInvite: (token: string, id: string) => request<{ code: string; expires_at: string; note: string }>(`/shared-meals/${id}/invites`, { method: 'POST', token }),
  joinSharedMeal: (token: string, code: string, label: string) =>
    request<{ id: string }>('/shared-meals/join', { method: 'POST', body: JSON.stringify({ code, label }), token }),
  sharedIntakes: (token: string, id: string, body: { item_id: string; status: string }[], key?: string) =>
    request<{ saved: number }>(`/shared-meals/${id}/intakes`, { method: 'POST', body: JSON.stringify(body), token, headers: keyHeader(key) }),
  sharedHealth: (token: string, id: string, share: boolean) =>
    request<{ health_share: boolean }>(`/shared-meals/${id}/health-share`, { method: 'POST', body: JSON.stringify({ share }), token }),
  leaveSharedMeal: (token: string, id: string) => request<{ left: boolean }>(`/shared-meals/${id}/leave`, { method: 'POST', token }),
  guestLink: (token: string, id: string) => request<{ id: string; url: string; expires_at: string; note: string }>(`/shared-meals/${id}/guest-links`, { method: 'POST', token }),
  guestLinks: (token: string, id: string) => request<{ id: string; created: string; state: string }[]>(`/shared-meals/${id}/guest-links`, { token }),
  revokeGuestLink: (token: string, id: string, linkId: string) => request<null>(`/shared-meals/${id}/guest-links/${linkId}`, { method: 'DELETE', token }),
  personalExposure: (token: string) => request<PersonalExposure>('/exposure/personal', { token }),
  storageItems: (token: string) => request<StorageRow[]>('/storage/items', { token }),
  storageItem: (token: string, id: string) => request<StorageDetail>(`/storage/items/${id}`, { token }),
  storageEvent: (token: string, id: string, body: { event: string; location?: string; when?: Record<string, string>; measured_temp_c?: number }) =>
    request<StorageDetail>(`/storage/items/${id}/events`, { method: 'POST', body: JSON.stringify(body), token }),
  // QA-03: 처음 등록할 때 보관 방법 안내(읽기 전용, 저장 안 함)
  storageGuide: (token: string, name: string, kind?: string | null, opened = false) =>
    request<StorageGuide>(`/storage/guide?name=${encodeURIComponent(name)}${kind ? `&kind=${kind}` : ''}&opened=${opened}`, { token }),
  storageLeftover: (token: string, id: string) => request<StorageDetail>(`/storage/leftovers/${id}`, { token }),
  // QA-01: 남은 음식 '언제 다시 먹을 예정인가요?' → 보관 방법 안내(읽기 전용, 서버에 저장하지 않음)
  planAdvice: (token: string, name: string, plan: LeftoverPlan, cookedAt?: string | null) =>
    request<PlanAdvice>(`/storage/plan-advice?name=${encodeURIComponent(name)}&plan=${plan}${cookedAt ? `&cooked_at=${encodeURIComponent(cookedAt)}` : ''}`, { token }),
  leftoverPlanAdvice: (token: string, id: string, plan: LeftoverPlan) =>
    request<PlanAdvice>(`/storage/leftovers/${id}/plan-advice?plan=${plan}`, { token }),
  // M6.1 '특별히 더운 곳이었나요'(선택) — 온도를 묻지 않는다. 그 상온 구간 하나에만 붙는다
  storageHot: (token: string, id: string, segment: string, answer: string) =>
    request<StorageDetail>(`/storage/items/${id}/hot`, { method: 'POST', body: JSON.stringify({ segment, answer }), token }),
  leftoverHot: (token: string, id: string, segment: string, answer: string) =>
    request<StorageDetail>(`/storage/leftovers/${id}/hot`, { method: 'POST', body: JSON.stringify({ segment, answer }), token }),
  storageHabits: (token: string) => request<{ habits: { code: string; label: string; count: number; repeated: boolean }[]; notice: string }>('/storage/habits', { token }),
  mechanism: (token: string, id: string) => request<MechanismView>(`/symptoms/${id}/m6`, { token }),
  mechanismAnswer: (token: string, id: string, question_id: string, answer: string, target?: string | null) =>
    request<MechanismView>(`/symptoms/${id}/m6/answers`, { method: 'POST', body: JSON.stringify({ question_id, answer, ...(target ? { target } : {}) }), token }),
  labResult: (token: string, id: string, cause_id: string | null) =>
    request<{ lab_cause: string | null; label: string }>(`/symptoms/${id}/lab`, { method: 'POST', body: JSON.stringify({ cause_id }), token }),
  repeatM6: (token: string, id: string) => request<RepeatM6>(`/symptoms/${id}/m6/repeat`, { token }),
  growthModel: (params: Record<string, string>) => request<GrowthModel>(`/research/growth-model?${new URLSearchParams(params).toString()}`, {}),
  exposureDetail: (token: string, level: string, key: string) =>
    request<ExposureDetail>(`/exposure/personal/detail?level=${level}&key=${encodeURIComponent(key)}`, { token }),
  episodeQuestion: (token: string, id: string) => request<EpisodeQuestion>(`/symptoms/${id}/episode`, { token }),
  answerEpisode: (token: string, id: string, relation: string, prev_id?: string) =>
    request<{ relation: string; label: string }>(`/symptoms/${id}/episode`, { method: 'POST', body: JSON.stringify({ relation, prev_id: prev_id ?? null }), token }),
  contacts: (token: string, id: string) => request<ContactView>(`/symptoms/${id}/contacts`, { token }),
  answerContact: (token: string, id: string, body: Record<string, unknown>) =>
    request<{ id: string }>(`/symptoms/${id}/contacts`, { method: 'POST', body: JSON.stringify(body), token }),
  summary: (token: string, id: string, sections?: string[]) =>
    request<SummaryView>(`/symptoms/${id}/summary${sections ? `?sections=${sections.join(',')}` : ''}`, { token }),
  recentFoods: (token: string) =>
    request<{ recent: string[]; frequent: string[]; cooked: { cook_ref: string; name: string }[]; leftovers: { id: string; name: string }[] }>('/meal-facts/recent', { token }),
  mealRecords: (token: string) => request<MealRecordCheck[]>('/meal-facts/records', { token }),
  recordIntake: (token: string, body: IntakeInput) =>
    request<MealRecordCheck[]>('/meal-facts/intake', { method: 'POST', body: JSON.stringify(body), token }),
  listSymptoms: (token: string) => request<SymptomLog[]>('/symptoms', { token }),
  checkSymptom: (token: string, id: string) => request<SymptomCheck>(`/symptoms/${id}/check`, { token }),
  deleteSymptom: (token: string, id: string) => request<void>(`/symptoms/${id}`, { method: 'DELETE', token }),
  symptomProfile: (token: string) => request<ProfileItem[]>('/symptoms/profile', { token }),
  createMeal: (
    token: string,
    meal: { name: string; hours_ago: number; dining_type: DiningType; features: MealFeature[]; main_ingredients: string[] | null },
  ) => request<{ meal: Meal; warnings: FoodWarning[] }>('/meals', { method: 'POST', token, body: JSON.stringify(meal) }),
  listMeals: (token: string, days = 7) => request<Meal[]>(`/meals?days=${days}`, { token }),
  deleteMeal: (token: string, id: string) => request<void>(`/meals/${id}`, { method: 'DELETE', token }),
  foodWarnings: (token: string, name: string, ingredients: string[] = []) =>
    request<FoodWarning[]>(
      `/foods/warnings?name=${encodeURIComponent(name)}&ingredients=${encodeURIComponent(ingredients.join(','))}`,
      { token },
    ),
  allergenOptions: () => request<{ code: string; label: string }[]>('/allergens/options', {}),
  myAllergens: (token: string) => request<{ allergens: string[] }>('/me/allergens', { token }),
  setAllergens: (token: string, allergens: string[]) =>
    request<{ allergens: string[] }>('/me/allergens', { method: 'PUT', token, body: JSON.stringify({ allergens }) }),
  markShown: (token: string, batchId: string) =>
    request<void>(`/eat-first/${batchId}/shown`, { method: 'POST', token }),
};

// M5 개인 시계열 공통 노출 · 증상 사건
export type ExposureTally = { uncomfortable: number; ok: number; mixed: number; dk: number; no_record: number; uncomfortable_events: number; ok_events: number };
export type ExposureRow = {
  level: 'DISH' | 'KIND' | 'PURCHASE' | 'BATCH'; level_label: string; key: string; name: string; headline: string;
  exposures: number; batches: number; dishes: number; dish_names: string[]; purchases: number | null; kind_without_purchase: number | null;
  episodes_confirmed: number; episodes_uncertain: number; uncertain_links: number; in_all_confirmed_episodes: boolean;
  related: { total: number; present: number; absent: number; unknown: number }; checks: ExposureTally;
  frequent: boolean; frequent_note: string | null; per_purchase_note?: string; intake_labels: string[]; leftover_intakes: number;
};
export type EpisodeRow = { id: string; onset: string; status: string; status_label: string; basis: string; relation_labels: string[]; log_ids: string[];
  candidates: { key: string; label: string }[]; time_unknown: { key: string; label: string }[] };
export type PersonalExposure = {
  days: number; episodes: EpisodeRow[]; episode_counts: { records: number; confirmed: number; uncertain: number; continuation_records: number };
  check_counts: { records: number; uncomfortable: number; ok: number; dk: number }; intakes: number; intakes_with_ingredients: number;
  related_intakes: number; common: ExposureRow[]; full_intersection: string[][];
  indirect: { source: string; tool: string; target: string; state: string; text: string }[]; range_basis: string; limits: string[]; notice: string;
};
export type ExposureDetail = {
  headline: string | null; evidence: string; notice: string; unknown: string[];
  purchase: { name: string; purchased: string; quantity: string; remaining: string; manufacturer: string | null; lot: string | null;
    uses: { at: string; amount: string; from_recipe: boolean }[] } | null;
  timeline: { key: string; name: string; eaten: string; leftover: boolean; cook: { done: string } | null; storage: string[] | null; basis: string[];
    checks: { state: string; observed: string }[]; episodes: { onset: string; status: string }[] }[];
};
export type EpisodeQuestion = { ask: boolean; answered: string | null; answered_label: string | null; previous: { id: string; onset: string }[];
  question: string; options: string[][]; more_options: string[][]; note: string };

// M6 보관 관리 · 원인별 발생 기전 · 연구용 성장 모델
export type StorageAction = { code: string; text: string; rules: string[]; limits: string; need: string[] };
export type StorageBar = { kind: string; label: string; elapsed_min_h: number; elapsed_max_h: number | null; range_min_h: number; range_max_h: number; meaning: string };
export type LeftoverPlan = 'TODAY' | 'TOMORROW' | 'IN_2' | 'IN_3_4' | 'IN_5_PLUS' | 'UNKNOWN';
export type PlanAdvice = {
  plan: LeftoverPlan; plan_label: string; state: string; recommend: 'FRIDGE' | 'FREEZER' | null; text: string; notice: string;
  fridge_window: { min_days: number; max_days: number; basis: string } | null; freezer: string; stored: boolean; limits?: string; general_note?: string | null;
};
export type StorageGuide = { name: string; known: boolean; basis: string; recommend: string | null; recommend_label?: string | null; text: string;
  periods: { cond: string; label: string; range: string; quality_only: boolean; multi: boolean }[]; tips?: string[]; rules: { topic: string; source: string }[];
  period_source?: string | null; level_label?: string | null; notice: string; stored: boolean };
export type StorageRow = { id: string; name: string; overall: string; overall_label: string; location: string; action: StorageAction | null; bar: StorageBar | null; mapping_level: string };
export type GuidanceQuote = { src: string; text: string; org: string; title: string; date: string; url: string; country: string; page: number | null };
export type StorageDetail = {
  name: string; overall: string; overall_label: string; current_location: string; current_location_label: string; thawed: boolean;
  findings: { code: string; cat: string; text: string; rules: string[] }[]; bars: StorageBar[]; actions: StorageAction[];
  segments: { location: string; label: string; start: string; end?: string; duration: string; basis: string; temp_c?: number | null }[];
  mapping: { id: string; level: string; level_label: string; foodkeeper_ids: number[] } | null;
  guidance: { id: string; topic: string; kind: string; quotes: GuidanceQuote[] }[]; unknown?: string[]; notice: string; anchor?: string;
  asks?: { id: string; text: string; options: string[][]; segment: string; why: string; optional: boolean }[];
  policy?: { top_tier: number | null; top_label: string | null; blocked: { code: string; reason: string }[]; unresolved: string[] };
  general_info?: { code: string; text: string; rules: string[]; note: string }[];
};
export type AxisState = { state: string; state_label: string; why: string };
export type MechanismView = {
  red_flags: string[]; onset: string; meals: { key: string; name: string }[];
  comparison: { causes: { id: string; name: string; category: string; mechanism_ko: string; fsk_class: string; reheat_note: string | null; storage_note: string | null;
    meals: { key: string; name: string; axes: Record<string, AxisState>; conditions: { code: string; label: string; axis: string; state: string; state_label: string; why: string }[] }[] }[] };
  question: { id: string; text: string; options: string[][]; separates: string[]; from: string[]; why: string; target?: string; target_name?: string } | null;
  neuro_question?: { id: string; text: string; options: string[][]; basis: string } | null;
  unresolved_pairs?: string[][];
  reference_only: { id: string; name: string; reason: string; red_flag: string | null; conditions: string[] }[];
  medical: { id: string; name: string; quotes: { text: string; text_ko?: string; audience?: string; condition_ko?: string; org: string; title: string; date: string; url: string }[];
    note: string | null; ko_note?: string }[];
  cause_cautions?: { cause: string; name: string; kind: string; text_ko: string; text: string; page?: number | null; org: string; title: string; date: string; url: string | null; reason?: string }[];
  lab: { cause: string | null; label: string }; scope_note: string; axis_labels: Record<string, string>; notice: string;
};
export type RepeatM6 = { summary: string[]; persistent: boolean; recurrence: number; same_purchase: string[]; same_kind: string[];
  habits: { code: string; label: string; count: number }[]; postinfection: { applies: boolean; text: string; quotes: string[]; use_limit: string; source: { title: string; url: string } };
  consult: string; notice: string };
export type GrowthModel = { status: string; organism: string; matrix: string; model: string;
  conditions: { strain: string; temp_c: number; treatment_min: number; mu_log10_per_day: number; lag_day: number; rmse: number; author_mu: number | null; author_lag: number | null;
    curve: { observed: number[][]; fitted: number[][]; form: string } }[];
  loto_summary: Record<string, { n_curves: number; rmse_median: number }>; use_limits: string[]; notice: string; data: { doi: string; license: string; publication: string };
  comparison?: { rows: { eval: string; model: string; median_rmse: number; n: number }[]; secondary: { model: string; mae: number; n: number }[]; notes: string[] } };


// EXP-RECOVERY-02
export type MealGuide = {
  state: string; state_ko: string; guidance: string[]; fluids: string | null; reason?: string; home_empty_reason?: string;
  home: { recipe_id: string; name: string; uses: { unit: string; name: string }[]; missing: string[]; fully_owned: boolean; time_related_units: string[] }[];
  external: { name: string; routes: string[]; search: string; map_url: string; allergen_status: string; check: string; not_shown: string }[];
  excluded_units: { unit: string; name: string; class: string; why: string }[]; kept_time_related_units: { unit: string; name: string; why: string }[];
  pool?: { candidates: number; removed_by_symptom_filter: number; why: string }; nutrition_note: string;
  flags_now: string[]; flags_past: string[]; notice: string; allergies: string[]; audience_note?: string;
  check_separately_units?: { unit: string; name: string; why: string }[];
};
export type ObservationList = {
  items: { id: string; observed_at: string; quick: string | null; quick_ko: string | null; entered_late: boolean }[];
  state: string; state_ko: string; flags_now: string[]; flags_past: string[]; note: string; recurred: boolean;
  symptoms: Record<string, { status: string; first_seen: string | null; last_seen: string | null; observed_span_h: number | null }>;
};
