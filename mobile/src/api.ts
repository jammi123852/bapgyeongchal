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
}

export interface OcrResult {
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
}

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

// 요리 화면 모드: 임박 재료로 / 냉장고 재료로 / 조금만 사면. shop 정렬: 적게 사는 순 / 싸게 사는 순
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
  | 'OTHER';

export interface SymptomLog {
  id: string;
  occurred_at: string;
  symptoms: SymptomType[];
  severity: number; // 1 약함 · 2 보통 · 3 심함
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

export const api = {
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
  cooked: (token: string, recipeId: string, itemIds: string[], recommendationId: string | null = null) =>
    request<{ recipe_id: string; consumed_item_ids: string[] }>(`/recipes/${recipeId}/cooked`, {
      method: 'POST',
      token,
      body: JSON.stringify({ item_ids: itemIds, recommendation_id: recommendationId }),
    }),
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
