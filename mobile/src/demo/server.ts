// 공개 체험판(정적 웹, GitHub Pages)용 가짜 서버. EXPO_PUBLIC_DEMO=1 로 빌드하면 api.ts 의 모든 요청이 여기로 온다.
// 서버·DB 없이 이 브라우저의 localStorage 에만 저장한다. 실제 서버(app/)의 규칙을 체험에 필요한 만큼만 옮긴 근사판이다.
// - 레시피: 밥경찰 자체 레시피 40개만 (식약처 레시피·참가격 가격은 공개 재배포 조건을 확인하지 않아 넣지 않음)
// - 이웃 나눔: 가상의 체험 이웃 4명이 올린 나눔과 자동 답장 (실제 사람 아님)
// - 사진 읽기·사진 올리기·복구 코드·알림은 체험판에서 쓰지 않는다 (안내 문구로 응답)
import data from './demo-data.json';

type Json = Record<string, unknown>;
type DemoError = { status: number; message: string };

interface Item {
  id: string;
  custom_name: string;
  expiry_date: string | null;
  purchase_date: string | null;
  opened_date: string | null;
  storage_type: 'FRIDGE' | 'FREEZER' | 'PANTRY' | null;
  food_kind: string | null;
  main_ingredients: string[] | null;
  remaining_ratio: string | null;
  status: string;
  created_at: string;
}
interface Action {
  id: string;
  item_id: string;
  type: string;
  prev_status: string;
  prev_ratio: string | null;
  at: string;
  undone: boolean;
  via_recipe: boolean;
}
interface Post {
  id: string;
  owner_id: string;
  nickname: string;
  item_name: string;
  description: string | null;
  expiry_date: string;
  trade_type: 'SHARE' | 'TRADE' | 'FREE_MEAL';
  status: string;
  neighborhood_name: string;
  place_name: string | null;
  distance_km: number | null;
  from_fridge: boolean;
  created_at: string;
  weight_grams: number | null;
  allergens: string[]; // 코드
  completed_with: string | null;
}
interface Room {
  id: string;
  post_id: string;
  owner_id: string;
  requester_id: string;
  meet_at: string | null;
  meet_place: string | null;
  meet_status: 'PROPOSED' | 'ACCEPTED' | null;
  meet_proposed_by: string | null;
  created_at: string;
}
interface Message {
  id: string;
  room_id: string;
  sender_id: string;
  body: string;
  seq: number;
  sent_at: string;
  read: boolean;
}
interface State {
  version: 1;
  seq: number;
  seeded: boolean;
  items: Item[];
  actions: Action[];
  meals: Json[];
  symptoms: Json[];
  consent: string | null;
  allergens: string[];
  share: {
    nickname: string | null;
    neighborhood_name: string | null;
    radius: number;
    notify: boolean;
    seen_at: string | null;
    posts: Post[];
    rooms: Room[];
    messages: Message[];
    likes: string[]; // 내가 찜한 post id
    reviews: { id: string; post_id: string; reviewer_id: string; reviewee_id: string; rating: number; praises: string[]; created_at: string }[];
  };
}

const KEY = 'bapgyeongchal.demo.v1';
const ME = 'demo-me';
const URGENT_DAYS = 3;
const RECIPES = data.recipes;
const STYLES: string[] = data.styles;
const PANTRY = new Set<string>(data.pantry);
const SYNONYMS: Record<string, string> = data.synonyms;
const MODIFIERS: string[] = data.modifiers;
const ALLERGENS = data.allergens;
const RATING_LABEL: Record<string, string> = { '2': '최고예요', '1': '좋아요', '-1': '별로예요' };
const POSITIVE = ['시간 약속을 잘 지켜요', '친절하고 매너가 좋아요', '응답이 빨라요', '상품 상태가 설명과 같아요', '나눔이 정성스러워요'];
const NEGATIVE = ['약속 시간을 안 지켜요', '불친절해요', '응답이 느려요', '상품 상태가 설명과 달라요'];
const NEIGHBORS: Record<string, { nickname: string; temp: number; reviews: number; praises: [string, number][] }> = {
  'demo-n1': { nickname: '체험이웃 콩두부', temp: 38.2, reviews: 9, praises: [['응답이 빨라요', 6], ['시간 약속을 잘 지켜요', 4]] },
  'demo-n2': { nickname: '체험이웃 아침빵', temp: 37.1, reviews: 4, praises: [['친절하고 매너가 좋아요', 3]] },
  'demo-n3': { nickname: '체험이웃 반찬나눔', temp: 40.5, reviews: 15, praises: [['나눔이 정성스러워요', 11], ['상품 상태가 설명과 같아요', 7]] },
  'demo-n4': { nickname: '체험이웃 텃밭', temp: 36.5, reviews: 0, praises: [] },
};
const NOTICE =
  "의학적 진단이 아니에요. 앱에 기록한 음식만 볼 수 있어요 (냉장고 재료 '다 먹음·일부 먹음'과 '먹은 것 기록'). 원인 후보는 가능성 순서일 뿐이에요.";
const SEEK_CARE =
  '고열, 피가 섞인 변, 소변이 거의 안 나올 정도의 탈수, 하루 넘게 계속되는 구토, 숨쉬기 어렵거나 입술·얼굴이 붓는 경우에는 바로 병원이나 119 에 연락하세요.';
const NOT_IN_DEMO = '체험판에서는 쓸 수 없는 기능이에요. 실제 앱에서 쓸 수 있어요.';

// --- 저장 ---

function fresh(): State {
  return {
    version: 1,
    seq: 0,
    seeded: false,
    items: [],
    actions: [],
    meals: [],
    symptoms: [],
    consent: null,
    allergens: [],
    share: { nickname: null, neighborhood_name: null, radius: 3, notify: true, seen_at: null, posts: [], rooms: [], messages: [], likes: [], reviews: [] },
  };
}

let memory: State | null = null;

function load(): State {
  if (memory) return memory;
  try {
    const raw = typeof window !== 'undefined' ? window.localStorage.getItem(KEY) : null;
    memory = raw ? (JSON.parse(raw) as State) : fresh();
  } catch {
    memory = fresh();
  }
  return memory!;
}

function save(state: State): void {
  memory = state;
  try {
    window.localStorage.setItem(KEY, JSON.stringify(state));
  } catch {
    // 저장 못 해도 이번 화면에서는 계속 동작
  }
}

// --- 도우미 ---

function uid(): string {
  const c = (globalThis as { crypto?: { randomUUID?: () => string } }).crypto;
  return c?.randomUUID ? c.randomUUID() : `id-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}
function pad(n: number): string {
  return String(n).padStart(2, '0');
}
function iso(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
function today(): string {
  return iso(new Date());
}
function addDays(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return iso(d);
}
function daysLeft(expiry: string | null): number | null {
  if (!expiry) return null;
  const [y, m, d] = expiry.split('-').map(Number);
  const t = new Date();
  t.setHours(0, 0, 0, 0);
  return Math.round((new Date(y, m - 1, d).getTime() - t.getTime()) / 86400000);
}
function fail(status: number, message: string): never {
  throw { status, message } as DemoError;
}
function normalize(name: string): string {
  let key = name.trim().replace(/\s+/g, '');
  let changed = true;
  while (changed) {
    changed = false;
    for (const mod of MODIFIERS) {
      if (key.startsWith(mod) && key.length - mod.length >= 1) {
        key = key.slice(mod.length);
        changed = true;
      }
    }
  }
  return SYNONYMS[key] ?? key;
}
function sameIngredient(fridgeKey: string, ingredientKey: string): boolean {
  if (!fridgeKey || !ingredientKey) return false;
  if (fridgeKey === ingredientKey) return true;
  return fridgeKey.length >= 2 && ingredientKey.endsWith(fridgeKey);
}
function allergensIn(text: string): string[] {
  const compact = text.replace(/\s/g, '');
  return ALLERGENS.filter((a) => a.words.some((w) => compact.includes(w))).map((a) => a.code);
}
function allergenLabel(code: string): string {
  return ALLERGENS.find((a) => a.code === code)?.label ?? code;
}
function active(state: State): Item[] {
  return state.items.filter((i) => i.status === 'ACTIVE');
}
function itemOut(i: Item): Json {
  const { created_at: _c, ...rest } = i;
  return rest;
}

// --- 냉장고 ---

function seedDemo(state: State): Item[] {
  if (state.items.length > 0 || state.seeded) fail(409, '이미 음식을 넣은 적이 있는 냉장고에는 예시를 채울 수 없어요.');
  const rows: [string, number | null, Item['storage_type']][] = [
    ['두부', 1, 'FRIDGE'], ['우유', 2, 'FRIDGE'], ['계란', 12, 'FRIDGE'], ['김치', 30, 'FRIDGE'],
    ['애호박', 4, 'FRIDGE'], ['대파', 6, 'FRIDGE'], ['돼지고기', 2, 'FRIDGE'], ['어묵', 5, 'FRIDGE'],
    ['만두', 90, 'FREEZER'], ['식빵', 3, 'PANTRY'], ['감자', null, 'PANTRY'], ['참치캔', 400, 'PANTRY'],
  ];
  const made = rows.map(([name, days, storage]) => newItem(state, { custom_name: name, expiry_date: days === null ? null : addDays(days), storage_type: storage }));
  state.seeded = true;
  return made;
}

function newItem(state: State, body: Json): Item {
  const name = String(body.custom_name ?? '').trim();
  if (!name) fail(422, '음식 이름을 입력해 주세요.');
  const item: Item = {
    id: uid(),
    custom_name: name.slice(0, 100),
    expiry_date: (body.expiry_date as string | null) ?? null,
    purchase_date: null,
    opened_date: (body.opened_date as string | null) ?? null,
    storage_type: (body.storage_type as Item['storage_type']) ?? null,
    food_kind: (body.food_kind as string | null) ?? null,
    main_ingredients: (body.main_ingredients as string[] | null) ?? null,
    remaining_ratio: '1.00',
    status: 'ACTIVE',
    created_at: new Date().toISOString(),
  };
  state.items.push(item);
  return item;
}

function listItems(state: State): Json[] {
  return active(state)
    .slice()
    .sort((a, b) => (a.expiry_date ?? '9999').localeCompare(b.expiry_date ?? '9999') || a.custom_name.localeCompare(b.custom_name))
    .map(itemOut);
}

function act(state: State, itemId: string, body: Json, viaRecipe = false): Json {
  const item = state.items.find((i) => i.id === itemId && i.status === 'ACTIVE');
  if (!item) fail(404, '재고를 찾을 수 없습니다.');
  const type = String(body.action_type);
  const action: Action = { id: uid(), item_id: item.id, type, prev_status: item.status, prev_ratio: item.remaining_ratio, at: new Date().toISOString(), undone: false, via_recipe: viaRecipe };
  if (type === 'CONSUMED') item.status = 'CONSUMED';
  else if (type === 'DISCARDED') item.status = 'DISCARDED';
  else if (type === 'MARKED_EXPIRED') item.status = 'EXPIRED';
  else if (type === 'PARTIALLY_CONSUMED') item.remaining_ratio = String(body.remaining_ratio ?? '0.50');
  else fail(422, '알 수 없는 기록이에요.');
  if (type === 'CONSUMED') item.remaining_ratio = '0.00';
  state.actions.push(action);
  return { action_id: action.id, item: itemOut(item) };
}

function undo(state: State, itemId: string, actionId: string): Json {
  const action = state.actions.find((a) => a.id === actionId && a.item_id === itemId && !a.undone);
  const item = state.items.find((i) => i.id === itemId);
  if (!action || !item) fail(404, '되돌릴 기록이 없어요.');
  action.undone = true;
  item.status = action.prev_status;
  item.remaining_ratio = action.prev_ratio;
  return itemOut(item);
}

function eatFirst(state: State, limit: number): Json {
  const ranked = active(state)
    .map((i) => ({ i, d: daysLeft(i.expiry_date) }))
    .filter((x) => x.d !== null && x.d >= 0)
    .sort((a, b) => a.d! - b.d! || a.i.custom_name.localeCompare(b.i.custom_name))
    .slice(0, limit);
  return {
    batch_id: uid(),
    algorithm_version: 'demo_baseline1',
    entries: ranked.map((x, n) => ({
      recommendation_id: uid(),
      rank: n + 1,
      reasons: [x.d === 0 ? { code: 'expiry_d0', n: 0, text: '소비기한 오늘까지' } : { code: 'expiry_dn', n: x.d, text: `소비기한 D-${x.d}` }],
      item: itemOut(x.i),
    })),
  };
}

// --- 요리 ---

type Recipe = (typeof RECIPES)[number];
interface Match {
  recipe: Recipe;
  uses: { item: Item; days: number | null; urgent: boolean; amount: string }[];
  missing: Recipe['ingredients'];
}

function fridgeOf(state: State): { item: Item; key: string; days: number | null }[] {
  return active(state)
    .map((item) => ({ item, key: normalize(item.custom_name), days: daysLeft(item.expiry_date) }))
    .filter((f) => f.days === null || f.days >= 0); // 기한 지난 것은 재료로 쓰지 않는다
}

function match(recipe: Recipe, fridge: ReturnType<typeof fridgeOf>): Match {
  const used = new Set<string>();
  const uses: Match['uses'] = [];
  const missing: Recipe['ingredients'] = [];
  for (const ing of recipe.ingredients) {
    const hit = fridge.find((f) => !used.has(f.item.id) && sameIngredient(f.key, ing.key));
    if (hit) {
      used.add(hit.item.id);
      uses.push({ item: hit.item, days: hit.days, urgent: hit.days !== null && hit.days <= URGENT_DAYS, amount: ing.amount });
    } else if (!ing.pantry) {
      missing.push(ing);
    }
  }
  return { recipe, uses, missing };
}

function matchesStyle(recipe: Recipe, style: string | null): boolean {
  if (!style) return true;
  if (style === '쉬운 요리') return recipe.easy;
  return recipe.tags.includes(style);
}

function candidates(state: State, mode: string): Match[] {
  const fridge = fridgeOf(state);
  if (fridge.length === 0) return [];
  const all = RECIPES.map((r) => match(r, fridge));
  if (mode === 'urgent') return all.filter((m) => m.uses.some((u) => u.urgent));
  if (mode === 'shop') return all.filter((m) => m.uses.length > 0 && m.missing.length > 0);
  return all.filter((m) => m.uses.length > 0);
}

function suggest(state: State, q: URLSearchParams): Json {
  const mode = q.get('mode') ?? 'urgent';
  const sort = q.get('sort') ?? 'count';
  const style = q.get('style');
  const limit = Number(q.get('limit') ?? 10);
  const found = candidates(state, mode).filter((m) => matchesStyle(m.recipe, style));
  const urgentCount = (m: Match) => m.uses.filter((u) => u.urgent).length;
  const minDays = (m: Match) => Math.min(...m.uses.filter((u) => u.urgent).map((u) => u.days ?? 99), 99);
  found.sort((a, b) => {
    if (sort === 'easy') return a.recipe.steps.length - b.recipe.steps.length || a.recipe.ingredients.length - b.recipe.ingredients.length || a.missing.length - b.missing.length;
    if (mode === 'urgent') return a.missing.length - b.missing.length || urgentCount(b) - urgentCount(a) || b.uses.length - a.uses.length || minDays(a) - minDays(b);
    return a.missing.length - b.missing.length || b.uses.length - a.uses.length || urgentCount(b) - urgentCount(a);
  });
  // 남은 재료 이어 쓰기: 이 재료 하나만 더 있으면 되는 다른 요리 (조금만 쓰는 재료일 때만)
  const onlyNeeds: Record<string, string[]> = {};
  for (const m of candidates(state, 'shop')) {
    const keys = [...new Set(m.missing.filter((x) => !x.optional).map((x) => x.key))];
    if (keys.length === 1) (onlyNeeds[keys[0]] ??= []).push(m.recipe.name);
  }
  return {
    batch_id: uid(),
    algorithm_version: `demo_${mode}`,
    suggestions: found.slice(0, limit).map((m) => ({
      recipe_id: m.recipe.id,
      source: 'OWN',
      name: m.recipe.name,
      category: null,
      image_url: null,
      url: null,
      video_id: null,
      channel_title: null,
      steps: m.recipe.steps,
      uses: m.uses.map((u) => ({ item_id: u.item.id, name: u.item.custom_name, days_left: u.days, urgent: u.urgent, amount: u.amount })),
      missing: m.missing.map((x) => {
        const others = x.buy_hint?.includes('훨씬 적게') && !x.optional ? (onlyNeeds[x.key] ?? []).filter((n) => n !== m.recipe.name).sort() : [];
        return {
          name: x.name, amount: x.amount, price: null, optional: x.optional, buy_hint: x.buy_hint,
          cost_low: null, cost_high: null, use_low: null, use_high: null,
          leftover_count: others.length, leftover_names: others.slice(0, 3),
        };
      }),
      missing_price_low: null,
      missing_price_high: null,
      missing_use_low: null,
      missing_use_high: null,
      missing_unpriced: m.missing.filter((x) => !x.optional).length,
      easy: m.recipe.easy,
      tags: m.recipe.tags,
      attribution: '밥경찰 자체 레시피 (팀 작성)',
      recommendation_id: uid(),
    })),
  };
}

function styles(state: State, mode: string): Json[] {
  const found = candidates(state, mode);
  return STYLES.map((style) => ({ style, count: found.filter((m) => matchesStyle(m.recipe, style)).length }));
}

function cooked(state: State, recipeId: string, body: Json): Json {
  const ids = (body.item_ids as string[]) ?? [];
  if (ids.length === 0) fail(422, '쓴 재료를 골라 주세요.');
  if (ids.some((id) => !state.items.find((i) => i.id === id && i.status === 'ACTIVE'))) fail(409, '이미 기록된 재료가 있어요.');
  for (const id of ids) act(state, id, { action_type: 'CONSUMED' }, true);
  return { recipe_id: recipeId, consumed_item_ids: ids };
}

// --- 성적표·자동완성·경고 ---

function monthSummary(state: State, month: string): Json {
  const acts = state.actions.filter((a) => !a.undone && a.at.slice(0, 7) === month);
  const count = (t: string) => acts.filter((a) => a.type === t).length;
  const eaten = count('CONSUMED');
  const discarded = count('DISCARDED');
  const expired = count('MARKED_EXPIRED');
  const total = eaten + discarded + expired;
  const wasted: Record<string, number> = {};
  for (const a of acts.filter((x) => x.type !== 'CONSUMED' && x.type !== 'PARTIALLY_CONSUMED')) {
    const name = state.items.find((i) => i.id === a.item_id)?.custom_name ?? '?';
    wasted[name] = (wasted[name] ?? 0) + 1;
  }
  return {
    month, eaten, discarded, expired, partial: count('PARTIALLY_CONSUMED'),
    eat_rate: total ? Math.round((eaten / total) * 1000) / 1000 : null,
    via_eat_first: 0, via_recipe: acts.filter((a) => a.via_recipe).length,
    waste_value_low: null, waste_value_high: null, waste_unpriced: discarded + expired,
    wasted_top: Object.entries(wasted).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([name, c]) => ({ name, count: c })),
  };
}

function stats(state: State, q: URLSearchParams): Json {
  const now = new Date();
  const month = q.get('month') ?? `${now.getFullYear()}-${pad(now.getMonth() + 1)}`;
  const [y, m] = month.split('-').map(Number);
  const prev = m === 1 ? `${y - 1}-12` : `${y}-${pad(m - 1)}`;
  return { current: monthSummary(state, month), previous: monthSummary(state, prev) };
}

function foodSuggest(state: State, q: string): Json[] {
  const query = q.trim();
  if (!query) return [];
  const mine = [...new Set(state.items.map((i) => i.custom_name))].filter((n) => n.includes(query)).slice(0, 5);
  const common = [...new Set(RECIPES.flatMap((r) => r.ingredients.map((i) => i.name)))]
    .filter((n) => n.includes(query) && !mine.includes(n))
    .slice(0, 8 - mine.length);
  return [...mine.map((name) => ({ name, source: 'mine', last_days: null })), ...common.map((name) => ({ name, source: 'common', last_days: null }))];
}

function warnings(state: State, name: string, ingredients: string): Json[] {
  const codes = allergensIn(`${name} ${ingredients}`).filter((c) => state.allergens.includes(c));
  return codes.map((c) => ({ code: `allergen:${c}`, text: `${allergenLabel(c)} 알레르기가 있다고 고르셨어요. 재료를 확인해 주세요.` }));
}

// --- 먹은 것·배 아파요 ---

function createMeal(state: State, body: Json): Json {
  const name = String(body.name ?? '').trim();
  if (!name) fail(422, '무엇을 먹었는지 입력해 주세요.');
  const eaten = new Date(Date.now() - Number(body.hours_ago ?? 0) * 3600000).toISOString();
  const meal = { id: uid(), name, eaten_at: eaten, dining_type: body.dining_type ?? 'UNKNOWN', features: body.features ?? [], main_ingredients: body.main_ingredients ?? null };
  state.meals.push(meal);
  return { meal, warnings: warnings(state, name, ((body.main_ingredients as string[]) ?? []).join(',')) };
}

function symptomCheck(state: State, log: Json): Json {
  const at = new Date(String(log.occurred_at)).getTime();
  const start = at - 72 * 3600000;
  const eaten: { id: string; source: string; name: string; when: number; dining: string | null }[] = [];
  for (const a of state.actions) {
    if (a.undone || (a.type !== 'CONSUMED' && a.type !== 'PARTIALLY_CONSUMED')) continue;
    const t = new Date(a.at).getTime();
    const item = state.items.find((i) => i.id === a.item_id);
    if (item && t >= start && t <= at) eaten.push({ id: item.id, source: 'fridge', name: item.custom_name, when: t, dining: 'DIRECT_COOK' });
  }
  for (const m of state.meals) {
    const t = new Date(String(m.eaten_at)).getTime();
    if (t >= start && t <= at) eaten.push({ id: String(m.id), source: 'meal', name: String(m.name), when: t, dining: String(m.dining_type) });
  }
  eaten.sort((a, b) => b.when - a.when);
  return {
    symptom: log,
    window_start: new Date(start).toISOString(),
    suspects: eaten.slice(0, 10).map((e, n) => {
      const hours = Math.max(0, Math.round((at - e.when) / 3600000));
      return {
        item_id: e.id, source: e.source, rank: n < 3 ? n + 1 : 4 + n, name: e.name, last_eaten_at: new Date(e.when).toISOString(),
        hours_before: hours, times_eaten: 1, level: n === 0 ? '보통' : '낮음',
        reasons: [{ code: 'recent', text: `불편감 ${hours}시간 전에 먹었어요` }],
        dining_type: e.dining, advice: null, notes: [],
      };
    }),
    care_day: Math.max(1, Math.floor((Date.now() - at) / 86400000) + 1),
    care: ['물을 조금씩 자주 마셔요.', '기름지거나 매운 음식은 쉬어 가요.', '체험판 안내: 실제 앱은 음식 특징·잠복 시간까지 함께 봐요.'],
    notice: NOTICE,
    seek_care: SEEK_CARE,
  };
}

// --- 이웃 나눔 ---

function shareReady(state: State): boolean {
  return !!(state.share.nickname && state.share.neighborhood_name);
}

function shareProfile(state: State): Json {
  const s = state.share;
  return { user_id: ME, nickname: s.nickname, neighborhood_name: s.neighborhood_name, has_location: false, search_radius_km: s.radius, ready: shareReady(state), notify_reviews: s.notify };
}

function seedNeighbors(state: State): void {
  if (state.share.posts.some((p) => p.owner_id !== ME)) return;
  const town = state.share.neighborhood_name ?? '우리 동네';
  const rows: [string, string, number, Post['trade_type'], number, string, string | null, number | null, string[]][] = [
    ['demo-n1', '국산콩 두부 반 모', 1, 'SHARE', 0.3, '오늘 저녁에 가능해요. 반 모 남았어요.', '편의점 앞', 150, ['SOY']],
    ['demo-n2', '식빵 반 봉지', 2, 'SHARE', 0.8, '이번 주 안에 못 먹을 것 같아요.', '역 2번 출구', 200, ['WHEAT', 'MILK']],
    ['demo-n3', '시금치나물', 0, 'FREE_MEAL', 1.2, '어제 무친 나물이에요. 오늘까지 드세요.', '공원 정문', null, []],
    ['demo-n4', '방울토마토', 4, 'TRADE', 2.1, '계란 몇 알과 바꿔요.', null, 500, ['TOMATO']],
  ];
  for (const [owner, name, days, type, km, desc, place, grams, allergens] of rows) {
    state.share.posts.push({
      id: uid(), owner_id: owner, nickname: NEIGHBORS[owner].nickname, item_name: name, description: desc,
      expiry_date: addDays(days), trade_type: type, status: 'ACTIVE', neighborhood_name: town, place_name: place,
      distance_km: km, from_fridge: false, created_at: new Date().toISOString(), weight_grams: grams, allergens, completed_with: null,
    });
  }
}

function effectiveStatus(p: Post): string {
  const d = daysLeft(p.expiry_date) ?? 0;
  return (p.status === 'ACTIVE' || p.status === 'RESERVED') && d < 0 ? 'EXPIRED' : p.status;
}

function postOut(state: State, p: Post): Json {
  const mine = p.owner_id === ME;
  const codes = new Set([...p.allergens, ...allergensIn(`${p.item_name} ${p.description ?? ''}`)]);
  return {
    id: p.id, item_name: p.item_name, description: p.description, expiry_date: p.expiry_date,
    days_left: daysLeft(p.expiry_date) ?? 0, trade_type: p.trade_type, status: effectiveStatus(p),
    neighborhood_name: p.neighborhood_name, place_name: p.place_name, distance_km: mine ? null : p.distance_km,
    nickname: mine ? state.share.nickname ?? '나' : p.nickname, is_mine: mine, from_fridge: p.from_fridge,
    created_at: p.created_at, owner_id: p.owner_id, liked: state.share.likes.includes(p.id),
    like_count: state.share.likes.includes(p.id) ? 1 : 0, photo_url: null, weight_grams: p.weight_grams,
    allergens: ALLERGENS.filter((a) => p.allergens.includes(a.code)).map((a) => a.label),
    allergen_warning: mine ? [] : ALLERGENS.filter((a) => codes.has(a.code) && state.allergens.includes(a.code)).map((a) => a.label),
  };
}

function getPost(state: State, id: string): Post {
  const p = state.share.posts.find((x) => x.id === id && !(x.status === 'DELETED' && x.owner_id !== ME));
  if (!p) fail(404, '게시물을 찾을 수 없어요.');
  return p;
}

function roomOut(state: State, r: Room): Json {
  const post = state.share.posts.find((p) => p.id === r.post_id)!;
  const otherId = r.owner_id === ME ? r.requester_id : r.owner_id;
  const msgs = state.share.messages.filter((m) => m.room_id === r.id);
  const last = msgs[msgs.length - 1];
  return {
    id: r.id, post: postOut(state, post), other_nickname: NEIGHBORS[otherId]?.nickname ?? '이웃', other_user_id: otherId,
    i_am_owner: r.owner_id === ME, meet_at: r.meet_at, meet_place: r.meet_place, meet_status: r.meet_status,
    meet_proposed_by_me: r.meet_proposed_by === ME, last_message: last ? msgOut(last) : null,
    unread_count: msgs.filter((m) => m.sender_id !== ME && !m.read).length,
  };
}

function msgOut(m: Message): Json {
  return { id: m.id, seq: m.seq, body: m.body, is_mine: m.sender_id === ME, sent_at: m.sent_at, read: m.read };
}

function addMessage(state: State, room: Room, sender: string, body: string): Message {
  state.seq += 1;
  const m: Message = { id: uid(), room_id: room.id, sender_id: sender, body, seq: state.seq, sent_at: new Date().toISOString(), read: sender === ME };
  state.share.messages.push(m);
  return m;
}

function meetText(at: string, place: string): string {
  const d = new Date(at);
  return `${d.getMonth() + 1}월 ${d.getDate()}일 ${pad(d.getHours())}:${pad(d.getMinutes())}, ${place}`;
}

function getRoom(state: State, id: string): Room {
  const r = state.share.rooms.find((x) => x.id === id);
  if (!r) fail(404, '채팅방을 찾을 수 없어요.');
  return r;
}

function pendingReviews(state: State): Json[] {
  return state.share.posts
    .filter((p) => p.status === 'COMPLETED' && p.completed_with && (p.owner_id === ME || p.completed_with === ME))
    .filter((p) => !state.share.reviews.some((r) => r.post_id === p.id && r.reviewer_id === ME))
    .map((p) => {
      const partner = p.owner_id === ME ? p.completed_with! : p.owner_id;
      return { post_id: p.id, item_name: p.item_name, partner_nickname: NEIGHBORS[partner]?.nickname ?? '이웃', i_was_owner: p.owner_id === ME };
    });
}

function neighborProfile(state: State, userId: string): Json {
  if (userId === ME) {
    const mine = state.share.reviews.filter((r) => r.reviewee_id === ME);
    const temp = Math.min(99, Math.max(0, 36.5 + mine.reduce((s, r) => s + (r.rating === 2 ? 0.2 : r.rating === 1 ? 0.1 : -0.3), 0)));
    const posts = state.share.posts.filter((p) => p.owner_id === ME);
    const sharedG = posts.filter((p) => p.status === 'COMPLETED').reduce((s, p) => s + (p.weight_grams ?? 0), 0);
    return {
      user_id: ME, nickname: state.share.nickname ?? '나', neighborhood_name: state.share.neighborhood_name,
      manner_temperature: Math.round(temp * 10) / 10, review_count: mine.length,
      completed_count: posts.filter((p) => p.status === 'COMPLETED').length,
      active_count: posts.filter((p) => ['ACTIVE', 'RESERVED'].includes(effectiveStatus(p))).length, praises: [], is_me: true,
      chat_partner_count: new Set(state.share.rooms.filter((r) => state.share.messages.some((m) => m.room_id === r.id)).map((r) => (r.owner_id === ME ? r.requester_id : r.owner_id))).size,
      shared_kg: Math.round(sharedG / 10) / 100, carbon_saved_kg: Math.round((sharedG / 1000) * 2.5 * 100) / 100,
    };
  }
  const n = NEIGHBORS[userId];
  if (!n) fail(404, '이웃을 찾을 수 없어요.');
  const posts = state.share.posts.filter((p) => p.owner_id === userId);
  return {
    user_id: userId, nickname: n.nickname, neighborhood_name: state.share.neighborhood_name, manner_temperature: n.temp,
    review_count: n.reviews, completed_count: n.reviews, active_count: posts.filter((p) => effectiveStatus(p) === 'ACTIVE').length,
    praises: n.praises.map(([praise, count]) => ({ praise, count })), is_me: false, chat_partner_count: n.reviews,
    shared_kg: 0, carbon_saved_kg: 0,
  };
}

function badges(state: State): Json {
  if (!shareReady(state)) return { unread_chats: 0, pending_reviews: 0, new_reviews: 0, total: 0 };
  const unread = state.share.messages.filter((m) => m.sender_id !== ME && !m.read).length;
  const pending = pendingReviews(state).length;
  const seen = state.share.seen_at;
  const fresh = state.share.notify ? state.share.reviews.filter((r) => r.reviewee_id === ME && (!seen || r.created_at > seen)).length : 0;
  return { unread_chats: unread, pending_reviews: pending, new_reviews: fresh, total: unread + pending + fresh };
}

function share(state: State, method: string, parts: string[], q: URLSearchParams, body: Json): unknown {
  const [, section, id, sub, sub2] = parts; // ['share', section, id, sub, sub2]
  if (section === 'me') {
    if (method === 'GET') return shareProfile(state);
    if (method === 'DELETE') {
      state.share = { ...fresh().share };
      return undefined;
    }
    const nick = String(body.nickname ?? '').trim();
    const town = String(body.neighborhood_name ?? '').trim();
    if (nick.length < 2) fail(422, '닉네임은 2자 이상이에요.');
    if (!town) fail(422, '동네 이름을 입력해 주세요.');
    Object.assign(state.share, { nickname: nick, neighborhood_name: town, radius: Number(body.search_radius_km ?? 3), notify: body.notify_reviews !== false });
    seedNeighbors(state);
    return shareProfile(state);
  }
  if (section === 'badges') return badges(state);
  if (section === 'label') fail(503, '체험판에서는 포장지 사진 읽기를 쓸 수 없어요. 직접 입력해 주세요.');
  if (section === 'photos') fail(404, '사진이 없어요.');
  if (!shareReady(state) && (section === 'posts' && method !== 'GET' || (section === 'posts' && !id))) {
    if (!(section === 'posts' && (id === 'mine' || id === 'liked'))) fail(409, '먼저 닉네임과 동네를 정해 주세요.');
  }
  if (section === 'reviews') {
    if (id === 'options') return { ratings: RATING_LABEL, positive: POSITIVE, negative: NEGATIVE };
    if (id === 'pending') return pendingReviews(state);
    if (id === 'seen') {
      state.share.seen_at = new Date().toISOString();
      return undefined;
    }
    if (id === 'received') {
      const target = q.get('user_id') ?? ME;
      if (target !== ME) return [];
      return state.share.reviews.filter((r) => r.reviewee_id === ME).map((r) => ({
        rating: r.rating, rating_label: RATING_LABEL[String(r.rating)], praises: r.praises, item_name: state.share.posts.find((p) => p.id === r.post_id)?.item_name ?? '',
        reviewer_nickname: NEIGHBORS[r.reviewer_id]?.nickname ?? '이웃', created_at: r.created_at, is_new: !state.share.seen_at || r.created_at > state.share.seen_at,
      }));
    }
    // 후기 남기기: 체험 이웃도 바로 답 후기를 남긴다
    const pend = pendingReviews(state).find((p) => p.post_id === body.post_id);
    if (!pend) fail(404, '후기를 남길 거래가 없어요.');
    const post = state.share.posts.find((p) => p.id === body.post_id)!;
    const partner = post.owner_id === ME ? post.completed_with! : post.owner_id;
    const now = new Date().toISOString();
    state.share.reviews.push({ id: uid(), post_id: post.id, reviewer_id: ME, reviewee_id: partner, rating: Number(body.rating), praises: (body.praises as string[]) ?? [], created_at: now });
    if (!state.share.reviews.some((r) => r.post_id === post.id && r.reviewer_id === partner)) {
      state.share.reviews.push({ id: uid(), post_id: post.id, reviewer_id: partner, reviewee_id: ME, rating: 2, praises: ['응답이 빨라요'], created_at: new Date(Date.now() + 1000).toISOString() });
    }
    return pend;
  }
  if (section === 'users') return neighborProfile(state, String(id));
  if (section === 'chats') {
    if (!id) {
      return state.share.rooms
        .map((r) => roomOut(state, r))
        .sort((a, b) => (((b.last_message as Json)?.seq as number) ?? 0) - (((a.last_message as Json)?.seq as number) ?? 0));
    }
    const room = getRoom(state, id);
    if (!sub) return roomOut(state, room);
    if (sub === 'messages' && method === 'GET') {
      const after = Number(q.get('after_seq') ?? 0);
      return state.share.messages.filter((m) => m.room_id === room.id && m.seq > after).map(msgOut);
    }
    if (sub === 'messages') {
      const text = String(body.body ?? '').trim();
      if (!text) fail(422, '메시지를 입력해 주세요.');
      const sent = addMessage(state, room, ME, text.slice(0, 1000));
      const other = room.owner_id === ME ? room.requester_id : room.owner_id;
      if (NEIGHBORS[other] && !state.share.messages.some((m) => m.room_id === room.id && m.sender_id === other)) {
        addMessage(state, room, other, '(체험판 자동 답장) 네, 아직 나눔 가능해요. 아래 "약속 잡기"로 시간과 장소를 정해 주세요.');
      }
      return msgOut(sent);
    }
    if (sub === 'read') {
      state.share.messages.filter((m) => m.room_id === room.id && m.sender_id !== ME).forEach((m) => (m.read = true));
      return undefined;
    }
    if (sub === 'appointment' && !sub2) {
      const at = String(body.meet_at);
      if (new Date(at).getTime() <= Date.now()) fail(422, '약속 시간은 지금보다 뒤여야 해요.');
      Object.assign(room, { meet_at: at, meet_place: String(body.meet_place ?? ''), meet_status: 'PROPOSED', meet_proposed_by: ME });
      addMessage(state, room, ME, `[약속 제안] ${meetText(at, room.meet_place!)}`);
      const other = room.owner_id === ME ? room.requester_id : room.owner_id;
      if (NEIGHBORS[other]) {
        room.meet_status = 'ACCEPTED';
        addMessage(state, room, other, `[약속 확정] ${meetText(at, room.meet_place!)} (체험판 자동 수락)`);
      }
      return roomOut(state, room);
    }
    if (sub === 'appointment' && sub2 === 'accept') {
      if (room.meet_status !== 'PROPOSED' || room.meet_proposed_by === ME) fail(409, '수락할 약속 제안이 없어요.');
      room.meet_status = 'ACCEPTED';
      addMessage(state, room, ME, `[약속 확정] ${meetText(room.meet_at!, room.meet_place ?? '')}`);
      return roomOut(state, room);
    }
  }
  if (section === 'posts') {
    if (!id && method === 'POST') {
      const fromItem = body.inventory_item_id ? state.items.find((i) => i.id === body.inventory_item_id && i.status === 'ACTIVE') : null;
      const name = String(body.item_name ?? fromItem?.custom_name ?? '').trim();
      const expiry = String(body.expiry_date ?? fromItem?.expiry_date ?? '');
      if (!name) fail(422, '음식 이름을 입력해 주세요.');
      if (!expiry) fail(422, '소비기한을 입력해 주세요.');
      if (expiry < today()) fail(422, '소비기한이 지난 음식은 나눌 수 없어요.');
      const post: Post = {
        id: uid(), owner_id: ME, nickname: state.share.nickname ?? '나', item_name: name.slice(0, 60),
        description: (body.description as string) ?? null, expiry_date: expiry, trade_type: (body.trade_type as Post['trade_type']) ?? 'SHARE',
        status: 'ACTIVE', neighborhood_name: state.share.neighborhood_name ?? '', place_name: (body.place_name as string) ?? null,
        distance_km: null, from_fridge: !!fromItem, created_at: new Date().toISOString(), weight_grams: (body.weight_grams as number) ?? null,
        allergens: (body.allergens as string[]) ?? [], completed_with: null,
      };
      state.share.posts.push(post);
      return postOut(state, post);
    }
    if (!id) {
      const sort = q.get('sort') ?? 'distance';
      const trade = q.get('trade_type');
      const list = state.share.posts.filter((p) => p.owner_id !== ME && ['ACTIVE', 'RESERVED'].includes(effectiveStatus(p)) && (!trade || p.trade_type === trade) && (p.distance_km ?? 0) <= state.share.radius + 99);
      list.sort((a, b) => (sort === 'expiry' ? a.expiry_date.localeCompare(b.expiry_date) || (a.distance_km ?? 0) - (b.distance_km ?? 0) : (a.distance_km ?? 0) - (b.distance_km ?? 0)));
      return list.map((p) => postOut(state, p));
    }
    if (id === 'mine') return state.share.posts.filter((p) => p.owner_id === ME && p.status !== 'DELETED').reverse().map((p) => postOut(state, p));
    if (id === 'liked') return state.share.posts.filter((p) => state.share.likes.includes(p.id) && ['ACTIVE', 'RESERVED'].includes(effectiveStatus(p))).map((p) => postOut(state, p));
    const post = getPost(state, id);
    if (!sub && method === 'GET') return postOut(state, post);
    if (!sub && method === 'PATCH') {
      if (post.owner_id !== ME) fail(403, '내가 올린 게시물만 바꿀 수 있어요.');
      const next = String(body.status);
      const cur = effectiveStatus(post);
      if (['EXPIRED', 'COMPLETED', 'DELETED'].includes(cur) && ['ACTIVE', 'RESERVED'].includes(next)) fail(409, '끝난 게시물은 다시 열 수 없어요.');
      if (next === 'COMPLETED' && body.completed_room_id) {
        const room = getRoom(state, String(body.completed_room_id));
        post.completed_with = room.requester_id;
      }
      post.status = next;
      return postOut(state, post);
    }
    if (sub === 'like') {
      if (post.owner_id === ME) fail(409, '내 게시물은 찜할 수 없어요.');
      state.share.likes = state.share.likes.filter((x) => x !== post.id);
      if (method === 'PUT') state.share.likes.push(post.id);
      return postOut(state, post);
    }
    if (sub === 'photo') fail(503, '체험판에서는 사진을 올릴 수 없어요.');
    if (sub === 'chat') {
      if (post.owner_id === ME) fail(409, '내 게시물에는 채팅을 열 수 없어요.');
      let room = state.share.rooms.find((r) => r.post_id === post.id && r.requester_id === ME);
      if (!room) {
        if (!['ACTIVE', 'RESERVED'].includes(effectiveStatus(post))) fail(409, '끝났거나 기한이 지난 나눔이에요.');
        room = { id: uid(), post_id: post.id, owner_id: post.owner_id, requester_id: ME, meet_at: null, meet_place: null, meet_status: null, meet_proposed_by: null, created_at: new Date().toISOString() };
        state.share.rooms.push(room);
      }
      return roomOut(state, room);
    }
  }
  fail(404, '체험판에 없는 기능이에요.');
}

// --- 진입점 ---

function route(method: string, path: string, body: Json): unknown {
  const url = new URL(path, 'http://demo.local');
  const parts = url.pathname.split('/').filter(Boolean);
  const q = url.searchParams;
  const state = load();
  const [head, a, b, c] = parts;
  switch (head) {
    case 'health':
      return { status: 'ok' };
    case 'auth':
      if (a === 'device') return { access_token: 'demo', token_type: 'bearer', expires_in: 3600 * 24 * 365 };
      if (a === 'recovery-code' && method === 'GET') return { exists: false, created_at: null };
      return fail(409, '체험판에서는 기기 옮기기(복구 코드)를 쓸 수 없어요. 이 브라우저에만 저장돼요.');
    case 'inventory':
      if (!a && method === 'GET') return listItems(state);
      if (!a && method === 'POST') return itemOut(newItem(state, body));
      if (a === 'demo') return seedDemo(state).map(itemOut);
      if (b === 'actions' && !c) return act(state, a, body);
      if (b === 'actions' && parts[4] === 'undo') return undo(state, a, c);
      break;
    case 'eat-first':
      if (!a) return eatFirst(state, Number(q.get('limit') ?? 3));
      return undefined; // shown 기록
    case 'recipes':
      if (a === 'suggest') return suggest(state, q);
      if (a === 'styles') return styles(state, q.get('mode') ?? 'urgent');
      if (a === 'batches' || a === 'recommendations') return undefined;
      if (b === 'cooked') return cooked(state, a, body);
      break;
    case 'stats':
      return stats(state, q);
    case 'reminders':
      return [];
    case 'foods':
      if (a === 'suggest') return foodSuggest(state, q.get('q') ?? '');
      if (a === 'warnings') return warnings(state, q.get('name') ?? '', q.get('ingredients') ?? '');
      if (a === 'parse-speech') return fail(503, NOT_IN_DEMO);
      break;
    case 'ocr':
      return fail(503, '체험판에서는 사진 읽기를 쓸 수 없어요. 직접 입력해 주세요.');
    case 'allergens':
      return ALLERGENS.map((x) => ({ code: x.code, label: x.label }));
    case 'me':
      if (method === 'PUT') state.allergens = ((body.allergens as string[]) ?? []).filter((x) => ALLERGENS.some((y) => y.code === x));
      return { allergens: state.allergens };
    case 'meals':
      if (!a && method === 'POST') return createMeal(state, body);
      if (!a) {
        const days = Number(q.get('days') ?? 7);
        const since = Date.now() - days * 86400000;
        return state.meals.filter((m) => new Date(String(m.eaten_at)).getTime() >= since).sort((x, y) => String(y.eaten_at).localeCompare(String(x.eaten_at)));
      }
      if (method === 'DELETE') {
        state.meals = state.meals.filter((m) => m.id !== a);
        return undefined;
      }
      break;
    case 'symptoms':
      if (a === 'consent') {
        if (method === 'POST') state.consent = new Date().toISOString();
        if (method === 'DELETE') {
          state.consent = null;
          state.symptoms = [];
          return undefined;
        }
        return { enabled: !!state.consent, consented_at: state.consent };
      }
      if (!state.consent) return fail(403, '불편감 기록 사용에 먼저 동의해 주세요.');
      if (a === 'profile') return [];
      if (!a && method === 'POST') {
        const log = { id: uid(), occurred_at: new Date(Date.now() - Number(body.hours_ago ?? 0) * 3600000).toISOString(), symptoms: body.symptoms ?? [], severity: Number(body.severity ?? 1) };
        state.symptoms.push(log);
        return symptomCheck(state, log);
      }
      if (!a) return state.symptoms.slice().reverse();
      if (b === 'check') {
        const log = state.symptoms.find((s) => s.id === a);
        if (!log) return fail(404, '기록을 찾을 수 없어요.');
        return symptomCheck(state, log);
      }
      if (method === 'DELETE') {
        state.symptoms = state.symptoms.filter((s) => s.id !== a);
        return undefined;
      }
      break;
    case 'share':
      return share(state, method, parts, q, body);
  }
  return fail(404, '체험판에 없는 기능이에요.');
}

export const IS_DEMO = process.env.EXPO_PUBLIC_DEMO === '1';

// api.ts 의 request() 가 부른다. 실패는 { status, message } 로 던지고 api.ts 가 ApiError 로 바꾼다.
export async function demoRequest(path: string, init: RequestInit = {}): Promise<unknown> {
  const method = (init.method ?? 'GET').toUpperCase();
  let body: Json = {};
  if (typeof init.body === 'string') {
    try {
      body = JSON.parse(init.body) as Json;
    } catch {
      body = {};
    }
  }
  const state = load();
  const result = route(method, path, body);
  save(state);
  return result;
}

export function isDemoError(e: unknown): e is DemoError {
  return typeof e === 'object' && e !== null && 'status' in e && 'message' in e;
}

export function resetDemo(): void {
  memory = fresh();
  save(memory);
}
