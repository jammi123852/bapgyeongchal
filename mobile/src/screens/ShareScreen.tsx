// 이웃 나눔: 동네 나눔 목록 · 내 나눔 · 채팅 (친구 프로젝트 이웃냉장고 기능을 밥경찰에 합침, 2026-11-24).
// 원작: https://github.com/minu2246/NeighborFridge — 같은 흐름을 밥경찰 서버(/share/*)와 디자인(DESIGN.md)으로 다시 만들었다.
// 위치는 집 주소 대신 동네 이름과 대략적인 거리만 보여 준다. 소비기한이 지난 음식은 올릴 수 없고 목록에서도 빠진다.
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import {
  ApiError,
  ChatMessage,
  ChatRoom,
  InventoryItem,
  SharePost,
  SharePostStatus,
  ShareProfile,
  ShareSort,
  TradeType,
  api,
} from '../api';
import { DayTag } from '../components/ItemSheet';
import { daysFromToday, formatMonthDayTime, isValidIsoDate } from '../dates';
import { colors, font, radius, space } from '../theme';

interface Props {
  token: string;
  fromItem: InventoryItem | null; // 냉장고 음식 시트에서 "이웃에게 나눔"으로 들어온 경우
  onClose: () => void;
  onUnauthorized: () => void;
}

type Tab = 'near' | 'mine' | 'chats';
type Overlay =
  | { kind: 'profile' }
  | { kind: 'compose'; item: InventoryItem | null }
  | { kind: 'detail'; post: SharePost }
  | { kind: 'room'; roomId: string }
  | null;

const TRADE_LABEL: Record<TradeType, string> = { SHARE: '나눔', TRADE: '교환', FREE_MEAL: '한끼 나눔' };
const TRADE_HELP: Record<TradeType, string> = {
  SHARE: '무료로 드려요',
  TRADE: '다른 식재료와 바꿔요',
  FREE_MEAL: '만든 음식을 나눠요',
};
const STATUS_LABEL: Record<SharePostStatus, string> = {
  ACTIVE: '나눔 중',
  RESERVED: '예약 중',
  COMPLETED: '나눔 완료',
  EXPIRED: '기한 지남',
  DELETED: '내림',
};
const TRADES: (TradeType | null)[] = [null, 'SHARE', 'TRADE', 'FREE_MEAL'];
const SORTS: { value: ShareSort; label: string }[] = [
  { value: 'distance', label: '가까운 순' },
  { value: 'expiry', label: '기한 임박 순' },
];
const EXPIRY_PRESETS = [
  { label: '오늘', offset: 0 },
  { label: '내일', offset: 1 },
  { label: '3일 뒤', offset: 3 },
  { label: '일주일 뒤', offset: 7 },
];
const POLL_MS = 5000;

function placeLine(post: SharePost): string {
  const where = post.distance_km !== null ? `${post.distance_km}km` : post.neighborhood_name;
  return [TRADE_LABEL[post.trade_type], where, post.nickname].join(' · ');
}

// 받침 유무로 을/를 고르기 (한글이 아니면 '을(를)')
function objectParticle(word: string): string {
  const code = word.trim().charCodeAt(word.trim().length - 1);
  if (code >= 0xac00 && code <= 0xd7a3) return (code - 0xac00) % 28 === 0 ? '를' : '을';
  return '을(를)';
}

function errorText(e: unknown, fallback: string): string {
  return e instanceof ApiError ? e.message : fallback;
}

export function ShareScreen({ token, fromItem, onClose, onUnauthorized }: Props) {
  const [profile, setProfile] = useState<ShareProfile | null>(null);
  const [tab, setTab] = useState<Tab>('near');
  const [overlay, setOverlay] = useState<Overlay>(null);
  const [sort, setSort] = useState<ShareSort>('distance');
  const [trade, setTrade] = useState<TradeType | null>(null);
  const [posts, setPosts] = useState<SharePost[]>([]);
  const [mine, setMine] = useState<SharePost[]>([]);
  const [rooms, setRooms] = useState<ChatRoom[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const pendingItem = useRef<InventoryItem | null>(fromItem);

  const fail = useCallback(
    (e: unknown, fallback: string) => {
      if (e instanceof ApiError && e.status === 401) onUnauthorized();
      else setError(errorText(e, fallback));
    },
    [onUnauthorized],
  );

  const loadLists = useCallback(async () => {
    setError(null);
    try {
      const [near, own, chats] = await Promise.all([
        api.sharePosts(token, sort, trade),
        api.mySharePosts(token),
        api.chats(token),
      ]);
      setPosts(near);
      setMine(own);
      setRooms(chats);
    } catch (e) {
      fail(e, '나눔 목록을 불러오지 못했어요.');
    } finally {
      setLoading(false);
    }
  }, [token, sort, trade, fail]);

  // 처음: 프로필 확인 → 없으면 프로필부터, 있으면 목록 (냉장고에서 왔으면 바로 올리기)
  useEffect(() => {
    api
      .shareProfile(token)
      .then((p) => {
        setProfile(p);
        if (!p.ready) {
          setOverlay({ kind: 'profile' });
          setLoading(false);
        } else if (pendingItem.current) {
          setOverlay({ kind: 'compose', item: pendingItem.current });
          pendingItem.current = null;
        }
      })
      .catch((e) => {
        fail(e, '나눔 정보를 불러오지 못했어요.');
        setLoading(false);
      });
  }, [token, fail]);

  useEffect(() => {
    if (profile?.ready) loadLists();
  }, [profile?.ready, loadLists]);

  // 채팅 탭의 새 메시지 수는 30초마다 다시 센다 (화면이 열려 있는 동안만)
  useEffect(() => {
    if (!profile?.ready) return;
    const timer = setInterval(() => {
      api.chats(token).then(setRooms).catch(() => undefined);
    }, 30000);
    return () => clearInterval(timer);
  }, [token, profile?.ready]);

  const unread = rooms.reduce((sum, r) => sum + r.unread_count, 0);

  function closeOverlay() {
    setOverlay(null);
    if (profile?.ready) loadLists();
  }

  async function openChat(post: SharePost) {
    try {
      const room = await api.openChat(token, post.id);
      setOverlay({ kind: 'room', roomId: room.id });
    } catch (e) {
      fail(e, '채팅을 열지 못했어요.');
    }
  }

  async function setStatus(post: SharePost, status: SharePostStatus) {
    try {
      const updated = await api.setSharePostStatus(token, post.id, status);
      setMessage(`${updated.item_name}: ${STATUS_LABEL[updated.status]}`);
      if (overlay?.kind === 'detail') setOverlay({ kind: 'detail', post: updated });
      loadLists();
    } catch (e) {
      fail(e, '상태를 바꾸지 못했어요.');
    }
  }

  // --- 겹쳐 그리는 화면 ---
  if (overlay?.kind === 'profile') {
    return (
      <ProfileForm
        token={token}
        profile={profile}
        onCancel={profile?.ready ? closeOverlay : onClose}
        onSaved={(p) => {
          setProfile(p);
          setMessage('나눔 프로필을 저장했어요.');
          if (pendingItem.current) {
            setOverlay({ kind: 'compose', item: pendingItem.current });
            pendingItem.current = null;
          } else {
            setOverlay(null);
          }
        }}
        onUnauthorized={onUnauthorized}
      />
    );
  }
  if (overlay?.kind === 'compose') {
    return (
      <ComposeForm
        token={token}
        item={overlay.item}
        onCancel={closeOverlay}
        onDone={(post) => {
          setMessage(`${post.item_name}${objectParticle(post.item_name)} 이웃에게 올렸어요.`);
          setTab('mine');
          closeOverlay();
        }}
        onUnauthorized={onUnauthorized}
      />
    );
  }
  if (overlay?.kind === 'room') {
    return <ChatRoomView token={token} roomId={overlay.roomId} onBack={closeOverlay} onUnauthorized={onUnauthorized} />;
  }
  if (overlay?.kind === 'detail') {
    const post = overlay.post;
    const open = post.status === 'ACTIVE' || post.status === 'RESERVED';
    return (
      <View style={styles.screen}>
        <TopBar title="나눔 자세히" left="목록" onLeft={closeOverlay} />
        <ScrollView contentContainerStyle={styles.content}>
          <View style={styles.card}>
            <View style={styles.rowHead}>
              <Text style={styles.detailName}>{post.item_name}</Text>
              <DayTag expiry={post.expiry_date} />
            </View>
            <Text style={styles.meta}>{placeLine(post)}</Text>
            <Text style={styles.meta}>
              {STATUS_LABEL[post.status]}
              {post.from_fridge ? ' · 냉장고에서 올림' : ''}
            </Text>
            {post.place_name ? <Text style={styles.body}>만날 곳: {post.place_name}</Text> : null}
            {post.description ? <Text style={styles.body}>{post.description}</Text> : null}
          </View>
          {error ? <Text style={styles.error}>{error}</Text> : null}
          {post.is_mine ? (
            <OwnerButtons post={post} onStatus={setStatus} />
          ) : open ? (
            <Pressable accessibilityRole="button" onPress={() => openChat(post)} style={styles.primary}>
              <Text style={styles.primaryText}>채팅으로 물어보기</Text>
            </Pressable>
          ) : (
            <Text style={styles.empty}>이미 끝났거나 기한이 지난 나눔이에요.</Text>
          )}
          <Text style={styles.note}>
            처음 만날 때는 집 대신 역·편의점 앞처럼 사람이 많은 곳에서 만나요. 받은 음식은 상태와 기한을 직접 확인해
            주세요.
          </Text>
        </ScrollView>
      </View>
    );
  }

  // --- 탭 화면 ---
  const list = tab === 'near' ? posts : tab === 'mine' ? mine : [];
  return (
    <View style={styles.screen}>
      <TopBar title="이웃 나눔" left="닫기" onLeft={onClose} right="동네" onRight={() => setOverlay({ kind: 'profile' })} />
      <ScrollView contentContainerStyle={styles.content}>
        {profile?.ready && (
          <Text style={styles.help}>
            {profile.nickname} · {profile.neighborhood_name}
            {profile.has_location ? ` · 반경 ${profile.search_radius_km}km` : ' · 같은 동네 이름으로 찾아요'}
          </Text>
        )}
        <View style={styles.tabs} accessibilityRole="tablist">
          {(
            [
              ['near', '동네 나눔'],
              ['mine', '내 나눔'],
              ['chats', unread > 0 ? `채팅 ${unread}` : '채팅'],
            ] as [Tab, string][]
          ).map(([value, label]) => {
            const on = tab === value;
            return (
              <Pressable
                key={value}
                accessibilityRole="tab"
                accessibilityState={{ selected: on }}
                aria-selected={on}
                accessibilityLabel={value === 'chats' && unread > 0 ? `채팅, 새 메시지 ${unread}개` : label}
                onPress={() => setTab(value)}
                style={[styles.tab, on && styles.tabOn]}
              >
                <Text style={[styles.tabText, on && styles.tabTextOn]}>{label}</Text>
              </Pressable>
            );
          })}
        </View>

        {message ? (
          <View style={styles.toast} accessibilityLiveRegion="polite">
            <Text style={styles.toastText}>{message}</Text>
          </View>
        ) : null}
        {error ? <Text style={styles.error}>{error}</Text> : null}

        {tab === 'near' && (
          <>
            <ChipRow
              label="정렬"
              options={SORTS.map((s) => ({ key: s.value, label: s.label, on: sort === s.value, press: () => setSort(s.value) }))}
            />
            <ChipRow
              label="종류"
              options={TRADES.map((t) => ({
                key: t ?? 'all',
                label: t ? TRADE_LABEL[t] : '전체',
                on: trade === t,
                press: () => setTrade(t),
              }))}
            />
          </>
        )}
        {tab === 'mine' && (
          <Pressable accessibilityRole="button" onPress={() => setOverlay({ kind: 'compose', item: null })} style={styles.secondary}>
            <Text style={styles.secondaryText}>+ 나눔 올리기</Text>
          </Pressable>
        )}

        {loading ? (
          <ActivityIndicator color={colors.primary} style={{ marginVertical: space.xl }} accessibilityLabel="불러오는 중" />
        ) : tab === 'chats' ? (
          rooms.length === 0 ? (
            <Text style={styles.empty}>아직 채팅이 없어요. 동네 나눔에서 마음에 드는 음식을 골라 물어보세요.</Text>
          ) : (
            rooms.map((room) => (
              <Pressable
                key={room.id}
                accessibilityRole="button"
                accessibilityLabel={`${room.other_nickname}, ${room.post.item_name}${room.unread_count ? `, 새 메시지 ${room.unread_count}개` : ''}`}
                onPress={() => setOverlay({ kind: 'room', roomId: room.id })}
                style={({ pressed }) => [styles.card, pressed && { opacity: 0.85 }]}
              >
                <View style={styles.rowHead}>
                  <Text style={styles.rowName}>
                    {room.other_nickname} · {room.post.item_name}
                  </Text>
                  {room.unread_count > 0 ? <Text style={styles.badge}>새 메시지 {room.unread_count}</Text> : null}
                </View>
                <Text style={styles.meta} numberOfLines={1}>
                  {room.last_message ? room.last_message.body : '아직 메시지가 없어요'}
                </Text>
                {room.meet_status ? (
                  <Text style={styles.meta}>
                    약속 {room.meet_status === 'ACCEPTED' ? '확정' : '제안'}
                    {room.meet_at ? ` · ${formatMonthDayTime(room.meet_at)}` : ''}
                  </Text>
                ) : null}
              </Pressable>
            ))
          )
        ) : list.length === 0 ? (
          <Text style={styles.empty}>
            {tab === 'near'
              ? '지금 동네에 올라온 나눔이 없어요. 냉장고에서 남을 것 같은 음식을 먼저 올려 보세요.'
              : '올린 나눔이 없어요. 냉장고 음식을 누르고 “이웃에게 나눔”을 고르거나 위 버튼으로 올려요.'}
          </Text>
        ) : (
          list.map((post) => (
            <Pressable
              key={post.id}
              accessibilityRole="button"
              accessibilityLabel={`${post.item_name}, ${placeLine(post)}, ${STATUS_LABEL[post.status]}`}
              onPress={() => setOverlay({ kind: 'detail', post })}
              style={({ pressed }) => [styles.card, pressed && { opacity: 0.85 }]}
            >
              <View style={styles.rowHead}>
                <Text style={styles.rowName}>{post.item_name}</Text>
                <DayTag expiry={post.expiry_date} />
              </View>
              <Text style={styles.meta}>{placeLine(post)}</Text>
              {post.status !== 'ACTIVE' ? <Text style={styles.statusText}>{STATUS_LABEL[post.status]}</Text> : null}
            </Pressable>
          ))
        )}
        <Text style={styles.source}>이웃 나눔 기능은 팀원 프로젝트 “이웃냉장고”(minu2246)를 합친 것이에요.</Text>
      </ScrollView>
    </View>
  );
}

// --- 작은 부품 ---

function TopBar({
  title,
  left,
  onLeft,
  right,
  onRight,
}: {
  title: string;
  left: string;
  onLeft: () => void;
  right?: string;
  onRight?: () => void;
}) {
  return (
    <View style={styles.topBar}>
      <Pressable accessibilityRole="button" onPress={onLeft} style={styles.barButton}>
        <Text style={styles.barText}>{left}</Text>
      </Pressable>
      <Text style={styles.title} accessibilityRole="header">
        {title}
      </Text>
      {right && onRight ? (
        <Pressable accessibilityRole="button" onPress={onRight} style={[styles.barButton, { alignItems: 'flex-end' }]}>
          <Text style={styles.barText}>{right}</Text>
        </Pressable>
      ) : (
        <View style={styles.barButton} />
      )}
    </View>
  );
}

function ChipRow({
  label,
  options,
}: {
  label: string;
  options: { key: string; label: string; on: boolean; press: () => void }[];
}) {
  return (
    <View style={styles.chips} accessibilityRole="radiogroup" accessibilityLabel={label}>
      {options.map((o) => (
        <Pressable
          key={o.key}
          accessibilityRole="radio"
          accessibilityState={{ checked: o.on }}
          aria-checked={o.on}
          onPress={o.press}
          style={[styles.chip, o.on && styles.chipOn]}
        >
          <Text style={[styles.chipText, o.on && styles.chipTextOn]}>{o.label}</Text>
        </Pressable>
      ))}
    </View>
  );
}

function OwnerButtons({ post, onStatus }: { post: SharePost; onStatus: (p: SharePost, s: SharePostStatus) => void }) {
  if (post.status === 'COMPLETED' || post.status === 'EXPIRED') {
    return <Text style={styles.empty}>{STATUS_LABEL[post.status]}된 나눔이에요.</Text>;
  }
  return (
    <View style={styles.buttonRow}>
      {post.status === 'ACTIVE' ? (
        <Pressable accessibilityRole="button" onPress={() => onStatus(post, 'RESERVED')} style={[styles.secondary, styles.flex]}>
          <Text style={styles.secondaryText}>예약 중으로</Text>
        </Pressable>
      ) : (
        <Pressable accessibilityRole="button" onPress={() => onStatus(post, 'ACTIVE')} style={[styles.secondary, styles.flex]}>
          <Text style={styles.secondaryText}>다시 나눔 중</Text>
        </Pressable>
      )}
      <Pressable accessibilityRole="button" onPress={() => onStatus(post, 'COMPLETED')} style={[styles.primary, styles.flex]}>
        <Text style={styles.primaryText}>나눔 완료</Text>
      </Pressable>
      <Pressable accessibilityRole="button" onPress={() => onStatus(post, 'DELETED')} style={styles.ghost}>
        <Text style={styles.dangerText}>내리기</Text>
      </Pressable>
    </View>
  );
}

function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <View style={styles.field}>
      <Text style={styles.label}>{label}</Text>
      {children}
      {hint ? <Text style={styles.hint}>{hint}</Text> : null}
    </View>
  );
}

// --- 나눔 프로필 ---

function ProfileForm({
  token,
  profile,
  onCancel,
  onSaved,
  onUnauthorized,
}: {
  token: string;
  profile: ShareProfile | null;
  onCancel: () => void;
  onSaved: (p: ShareProfile) => void;
  onUnauthorized: () => void;
}) {
  const [nickname, setNickname] = useState(profile?.nickname ?? '');
  const [town, setTown] = useState(profile?.neighborhood_name ?? '');
  const [radiusKm, setRadiusKm] = useState(profile?.search_radius_km ?? 3);
  const [coords, setCoords] = useState<{ latitude: number; longitude: number } | null>(null);
  const [clearLocation, setClearLocation] = useState(false);
  const [locating, setLocating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canLocate = typeof navigator !== 'undefined' && !!navigator.geolocation;
  const hasLocation = coords !== null || (!!profile?.has_location && !clearLocation);

  function locate() {
    if (!canLocate) return;
    setLocating(true);
    setError(null);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setCoords({ latitude: pos.coords.latitude, longitude: pos.coords.longitude });
        setClearLocation(false);
        setLocating(false);
      },
      () => {
        setError('위치를 확인하지 못했어요. 위치 없이도 같은 동네 이름으로 나눔을 찾을 수 있어요.');
        setLocating(false);
      },
      { enableHighAccuracy: false, timeout: 10000 },
    );
  }

  async function save() {
    if (nickname.trim().length < 2) return setError('닉네임은 2자 이상이에요.');
    if (!town.trim()) return setError('동네 이름을 입력해 주세요. 예: 망원동');
    setSaving(true);
    setError(null);
    try {
      const saved = await api.updateShareProfile(token, {
        nickname: nickname.trim(),
        neighborhood_name: town.trim(),
        search_radius_km: radiusKm,
        ...(coords ?? {}),
        ...(clearLocation && !coords ? { clear_location: true } : {}),
      });
      onSaved(saved);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) onUnauthorized();
      else setError(errorText(e, '저장하지 못했어요.'));
    } finally {
      setSaving(false);
    }
  }

  return (
    <View style={styles.screen}>
      <TopBar title="나눔 프로필" left="취소" onLeft={onCancel} />
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <Text style={styles.help}>이웃에게 보일 닉네임과 동네예요. 집 주소는 저장하지 않고, 이웃에게는 대략적인 거리만 보여요.</Text>
        <Field label="닉네임" hint="2~20자">
          <TextInput value={nickname} onChangeText={setNickname} maxLength={20} style={styles.input} placeholder="예: 망원동두부" />
        </Field>
        <Field label="동네 이름" hint="위치를 쓰지 않으면 이 이름이 같은 이웃끼리 보여요">
          <TextInput value={town} onChangeText={setTown} maxLength={40} style={styles.input} placeholder="예: 망원동" />
        </Field>
        <Field label="내 위치 (선택)">
          <Text style={styles.meta}>
            {hasLocation ? '위치를 쓰고 있어요 (약 100m 단위로만 저장)' : '위치 없이 같은 동네 이름으로 찾아요'}
          </Text>
          <View style={styles.buttonRow}>
            {canLocate ? (
              <Pressable accessibilityRole="button" onPress={locate} disabled={locating} style={[styles.secondary, styles.flex]}>
                <Text style={styles.secondaryText}>{locating ? '확인 중…' : '지금 위치 쓰기'}</Text>
              </Pressable>
            ) : null}
            {hasLocation ? (
              <Pressable
                accessibilityRole="button"
                onPress={() => {
                  setCoords(null);
                  setClearLocation(true);
                }}
                style={styles.ghost}
              >
                <Text style={styles.ghostText}>위치 지우기</Text>
              </Pressable>
            ) : null}
          </View>
        </Field>
        {hasLocation && (
          <Field label="찾을 거리">
            <ChipRow
              label="찾을 거리"
              options={[1, 3, 5].map((km) => ({ key: String(km), label: `${km}km`, on: radiusKm === km, press: () => setRadiusKm(km) }))}
            />
          </Field>
        )}
        {error ? <Text style={styles.error}>{error}</Text> : null}
        <Pressable accessibilityRole="button" onPress={save} disabled={saving} style={[styles.primary, saving && { opacity: 0.85 }]}>
          <Text style={styles.primaryText}>{saving ? '저장 중…' : '저장'}</Text>
        </Pressable>
      </ScrollView>
    </View>
  );
}

// --- 나눔 올리기 ---

function ComposeForm({
  token,
  item,
  onCancel,
  onDone,
  onUnauthorized,
}: {
  token: string;
  item: InventoryItem | null;
  onCancel: () => void;
  onDone: (post: SharePost) => void;
  onUnauthorized: () => void;
}) {
  const [name, setName] = useState(item?.custom_name ?? '');
  const [expiry, setExpiry] = useState(item?.expiry_date ?? '');
  const [trade, setTrade] = useState<TradeType>('SHARE');
  const [place, setPlace] = useState('');
  const [description, setDescription] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    if (!name.trim()) return setError('음식 이름을 입력해 주세요.');
    if (!isValidIsoDate(expiry)) return setError('소비기한을 2026-11-30 처럼 입력하거나 아래에서 골라 주세요.');
    if (expiry < daysFromToday(0)) return setError('소비기한이 지난 음식은 나눌 수 없어요.');
    setSaving(true);
    setError(null);
    try {
      const post = await api.createSharePost(token, {
        ...(item ? { inventory_item_id: item.id } : {}),
        item_name: name.trim(),
        expiry_date: expiry,
        trade_type: trade,
        ...(place.trim() ? { place_name: place.trim() } : {}),
        ...(description.trim() ? { description: description.trim() } : {}),
      });
      onDone(post);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) onUnauthorized();
      else setError(errorText(e, '올리지 못했어요.'));
    } finally {
      setSaving(false);
    }
  }

  return (
    <View style={styles.screen}>
      <TopBar title="나눔 올리기" left="취소" onLeft={onCancel} />
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        {item ? <Text style={styles.help}>냉장고의 “{item.custom_name}”{objectParticle(item.custom_name)} 이웃에게 올려요. 냉장고 기록은 그대로예요.</Text> : null}
        <Field label="음식 이름">
          <TextInput value={name} onChangeText={setName} maxLength={60} style={styles.input} placeholder="예: 두부 반 모" />
        </Field>
        <Field label="소비기한" hint="지난 음식은 올릴 수 없어요">
          <TextInput value={expiry} onChangeText={setExpiry} maxLength={10} style={styles.input} placeholder="2026-11-30" />
          <ChipRow
            label="소비기한 빠르게 고르기"
            options={EXPIRY_PRESETS.map((p) => {
              const value = daysFromToday(p.offset);
              return { key: p.label, label: p.label, on: expiry === value, press: () => setExpiry(value) };
            })}
          />
        </Field>
        <Field label="종류" hint={TRADE_HELP[trade]}>
          <ChipRow
            label="종류"
            options={(['SHARE', 'TRADE', 'FREE_MEAL'] as TradeType[]).map((t) => ({
              key: t,
              label: TRADE_LABEL[t],
              on: trade === t,
              press: () => setTrade(t),
            }))}
          />
        </Field>
        <Field label="만날 곳 (선택)" hint="집 주소 대신 역·편의점 앞처럼 공공장소를 적어 주세요">
          <TextInput value={place} onChangeText={setPlace} maxLength={80} style={styles.input} placeholder="예: 망원역 2번 출구" />
        </Field>
        <Field label="설명 (선택)">
          <TextInput
            value={description}
            onChangeText={setDescription}
            maxLength={500}
            multiline
            style={[styles.input, styles.multiline]}
            placeholder="예: 반 모 남았어요. 오늘 저녁에 가능해요."
          />
        </Field>
        {error ? <Text style={styles.error}>{error}</Text> : null}
        <Pressable accessibilityRole="button" onPress={submit} disabled={saving} style={[styles.primary, saving && { opacity: 0.85 }]}>
          <Text style={styles.primaryText}>{saving ? '올리는 중…' : '이웃에게 올리기'}</Text>
        </Pressable>
      </ScrollView>
    </View>
  );
}

// --- 채팅방 ---

function ChatRoomView({
  token,
  roomId,
  onBack,
  onUnauthorized,
}: {
  token: string;
  roomId: string;
  onBack: () => void;
  onUnauthorized: () => void;
}) {
  const [room, setRoom] = useState<ChatRoom | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [proposing, setProposing] = useState(false);
  const [meetDate, setMeetDate] = useState(daysFromToday(1));
  const [meetTime, setMeetTime] = useState('18:00');
  const [meetPlace, setMeetPlace] = useState('');
  const lastSeq = useRef(0);
  const scroll = useRef<ScrollView>(null);

  const handle = useCallback(
    (e: unknown, fallback: string) => {
      if (e instanceof ApiError && e.status === 401) onUnauthorized();
      else setError(errorText(e, fallback));
    },
    [onUnauthorized],
  );

  // 새 메시지만 받아 붙이고, 상대 메시지가 있으면 읽음으로 표시한다
  const poll = useCallback(async () => {
    try {
      const fresh = await api.chatMessages(token, roomId, lastSeq.current);
      if (fresh.length > 0) {
        lastSeq.current = fresh[fresh.length - 1].seq;
        setMessages((prev) => [...prev, ...fresh]);
        if (fresh.some((m) => !m.is_mine)) {
          await api.markChatRead(token, roomId);
          setRoom(await api.chat(token, roomId));
        }
      }
    } catch (e) {
      handle(e, '메시지를 불러오지 못했어요.');
    }
  }, [token, roomId, handle]);

  useEffect(() => {
    api.chat(token, roomId).then(setRoom).catch((e) => handle(e, '채팅방을 열지 못했어요.'));
    poll();
    const timer = setInterval(poll, POLL_MS);
    return () => clearInterval(timer);
  }, [token, roomId, poll, handle]);

  async function send() {
    const body = text.trim();
    if (!body) return;
    setSending(true);
    try {
      await api.sendChat(token, roomId, body);
      setText('');
      await poll();
    } catch (e) {
      handle(e, '보내지 못했어요.');
    } finally {
      setSending(false);
    }
  }

  async function propose() {
    if (!isValidIsoDate(meetDate) || !/^\d{1,2}:\d{2}$/.test(meetTime)) {
      return setError('날짜는 2026-11-30, 시간은 18:00 처럼 입력해 주세요.');
    }
    if (!meetPlace.trim()) return setError('만날 곳을 입력해 주세요.');
    const [y, m, d] = meetDate.split('-').map(Number);
    const [hh, mm] = meetTime.split(':').map(Number);
    const at = new Date(y, m - 1, d, hh, mm);
    try {
      setRoom(await api.proposeMeet(token, roomId, at.toISOString(), meetPlace.trim()));
      setProposing(false);
      setError(null);
      await poll();
    } catch (e) {
      handle(e, '약속을 보내지 못했어요.');
    }
  }

  async function accept() {
    try {
      setRoom(await api.acceptMeet(token, roomId));
      await poll();
    } catch (e) {
      handle(e, '수락하지 못했어요.');
    }
  }

  return (
    <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <TopBar title={room ? room.other_nickname : '채팅'} left="목록" onLeft={onBack} />
      {room && (
        <View style={[styles.content, styles.roomHead]}>
          <View style={styles.rowHead}>
            <Text style={styles.rowName}>{room.post.item_name}</Text>
            <DayTag expiry={room.post.expiry_date} />
          </View>
          <Text style={styles.meta}>
            {placeLine(room.post)} · {STATUS_LABEL[room.post.status]}
          </Text>
          {room.meet_status ? (
            <View style={[styles.meetBox, room.meet_status === 'ACCEPTED' && styles.meetBoxOn]}>
              <Text style={styles.meetText}>
                약속 {room.meet_status === 'ACCEPTED' ? '확정' : room.meet_proposed_by_me ? '제안함 · 상대 수락 대기' : '제안 받음'}
                {room.meet_at ? `\n${formatMonthDayTime(room.meet_at)}, ${room.meet_place ?? ''}` : ''}
              </Text>
              {room.meet_status === 'PROPOSED' && !room.meet_proposed_by_me ? (
                <Pressable accessibilityRole="button" onPress={accept} style={styles.smallPrimary}>
                  <Text style={styles.primaryText}>수락</Text>
                </Pressable>
              ) : null}
            </View>
          ) : null}
          {proposing ? (
            <View style={styles.proposeBox}>
              <View style={styles.buttonRow}>
                <TextInput value={meetDate} onChangeText={setMeetDate} maxLength={10} style={[styles.input, styles.flex]} accessibilityLabel="약속 날짜" />
                <TextInput value={meetTime} onChangeText={setMeetTime} maxLength={5} style={[styles.input, styles.timeInput]} accessibilityLabel="약속 시간" />
              </View>
              <TextInput value={meetPlace} onChangeText={setMeetPlace} maxLength={80} style={styles.input} placeholder="만날 곳 (예: 망원역 2번 출구)" accessibilityLabel="만날 곳" />
              <View style={styles.buttonRow}>
                <Pressable accessibilityRole="button" onPress={() => setProposing(false)} style={[styles.secondary, styles.flex]}>
                  <Text style={styles.secondaryText}>취소</Text>
                </Pressable>
                <Pressable accessibilityRole="button" onPress={propose} style={[styles.primary, styles.flex]}>
                  <Text style={styles.primaryText}>약속 제안</Text>
                </Pressable>
              </View>
            </View>
          ) : (
            <Pressable accessibilityRole="button" onPress={() => setProposing(true)} style={styles.secondary}>
              <Text style={styles.secondaryText}>{room.meet_status ? '약속 다시 잡기' : '약속 잡기'}</Text>
            </Pressable>
          )}
          {error ? <Text style={styles.error}>{error}</Text> : null}
        </View>
      )}
      <ScrollView
        ref={scroll}
        style={styles.flex}
        contentContainerStyle={[styles.content, styles.messages]}
        onContentSizeChange={() => scroll.current?.scrollToEnd({ animated: false })}
      >
        {messages.length === 0 ? <Text style={styles.empty}>첫 메시지를 보내 보세요. 예: 아직 나눔 가능할까요?</Text> : null}
        {messages.map((m) => (
          <View key={m.id} style={[styles.bubble, m.is_mine ? styles.bubbleMine : styles.bubbleOther]}>
            <Text style={styles.bubbleText}>{m.body}</Text>
            <Text style={styles.bubbleTime}>
              {formatMonthDayTime(m.sent_at)}
              {m.is_mine && m.read ? ' · 읽음' : ''}
            </Text>
          </View>
        ))}
      </ScrollView>
      <View style={styles.composer}>
        <TextInput
          value={text}
          onChangeText={setText}
          maxLength={1000}
          style={[styles.input, styles.flex]}
          placeholder="메시지"
          accessibilityLabel="메시지"
          onSubmitEditing={send}
        />
        <Pressable accessibilityRole="button" onPress={send} disabled={sending || !text.trim()} style={[styles.smallPrimary, (sending || !text.trim()) && { opacity: 0.5 }]}>
          <Text style={styles.primaryText}>보내기</Text>
        </Pressable>
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  flex: { flex: 1 },
  topBar: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingHorizontal: space.lg,
    paddingTop: space.xl + space.md,
    paddingBottom: space.md,
    width: '100%',
    maxWidth: 560,
    alignSelf: 'center',
  },
  barButton: { minHeight: 44, minWidth: 56, justifyContent: 'center' },
  barText: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  title: { fontSize: font.lg, fontWeight: '700', color: colors.text },
  content: { paddingHorizontal: space.lg, gap: space.md, maxWidth: 560, width: '100%', alignSelf: 'center', paddingBottom: space.lg },
  help: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  tabs: {
    flexDirection: 'row',
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    padding: space.xs,
    gap: space.xs,
  },
  tab: { flex: 1, minHeight: 44, borderRadius: radius.md - space.xs, alignItems: 'center', justifyContent: 'center' },
  tabOn: { backgroundColor: colors.primary },
  tabText: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  tabTextOn: { color: colors.primaryText },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  chip: {
    minHeight: 44,
    paddingHorizontal: space.md,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.surface,
    justifyContent: 'center',
  },
  chipOn: { borderColor: colors.primary, backgroundColor: colors.primary },
  chipText: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  chipTextOn: { color: colors.primaryText },
  card: {
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    padding: space.md,
    gap: space.xs,
  },
  rowHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: space.md },
  rowName: { fontSize: font.base, fontWeight: '700', color: colors.text, flex: 1 },
  detailName: { fontSize: font.xl, fontWeight: '700', color: colors.text, flex: 1 },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  body: { fontSize: font.base, color: colors.text, lineHeight: 23 },
  statusText: { fontSize: font.xs, fontWeight: '600', color: colors.primary },
  badge: {
    fontSize: font.xs,
    fontWeight: '700',
    color: colors.primaryText,
    backgroundColor: colors.primary,
    borderRadius: radius.sm,
    paddingHorizontal: space.sm,
    paddingVertical: 2,
    overflow: 'hidden',
  },
  toast: { backgroundColor: colors.soft, borderRadius: radius.md, padding: space.md },
  toastText: { fontSize: font.sm, color: colors.primary },
  error: { fontSize: font.sm, color: colors.danger },
  empty: { fontSize: font.sm, color: colors.sub, lineHeight: 21, paddingVertical: space.lg },
  note: { fontSize: font.xs, color: colors.sub, lineHeight: 18 },
  source: { fontSize: font.xs, color: colors.sub, textAlign: 'center', paddingTop: space.sm },
  buttonRow: { flexDirection: 'row', gap: space.sm, alignItems: 'center' },
  primary: {
    minHeight: 48,
    borderRadius: radius.md,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.lg,
  },
  smallPrimary: {
    minHeight: 44,
    borderRadius: radius.md,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.lg,
  },
  primaryText: { color: colors.primaryText, fontSize: font.base, fontWeight: '700' },
  secondary: {
    minHeight: 48,
    borderRadius: radius.md,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.md,
  },
  secondaryText: { color: colors.primary, fontSize: font.base, fontWeight: '700' },
  ghost: { minHeight: 44, justifyContent: 'center', paddingHorizontal: space.md },
  ghostText: { fontSize: font.sm, fontWeight: '600', color: colors.sub },
  dangerText: { fontSize: font.sm, fontWeight: '600', color: colors.danger },
  field: { gap: space.xs },
  label: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  hint: { fontSize: font.xs, color: colors.sub },
  input: {
    minHeight: 44,
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: radius.md,
    backgroundColor: colors.surface,
    paddingHorizontal: space.md,
    fontSize: font.base,
    color: colors.text,
  },
  multiline: { minHeight: 88, paddingTop: space.sm, textAlignVertical: 'top' },
  timeInput: { width: 88 },
  roomHead: { paddingBottom: space.md, borderBottomWidth: 1, borderBottomColor: colors.line },
  meetBox: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    backgroundColor: colors.soon,
    borderRadius: radius.md,
    padding: space.md,
  },
  meetBoxOn: { backgroundColor: colors.soft },
  meetText: { flex: 1, fontSize: font.sm, color: colors.text, lineHeight: 20 },
  proposeBox: { gap: space.sm },
  messages: { paddingTop: space.md },
  bubble: { maxWidth: '80%', borderRadius: radius.md, padding: space.md, gap: space.xs },
  bubbleMine: { alignSelf: 'flex-end', backgroundColor: colors.soft },
  bubbleOther: { alignSelf: 'flex-start', backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.line },
  bubbleText: { fontSize: font.base, color: colors.text, lineHeight: 22 },
  bubbleTime: { fontSize: font.xs, color: colors.sub },
  composer: {
    flexDirection: 'row',
    gap: space.sm,
    alignItems: 'center',
    paddingHorizontal: space.lg,
    paddingTop: space.sm,
    paddingBottom: space.xl,
    borderTopWidth: 1,
    borderTopColor: colors.line,
    backgroundColor: colors.bg,
    width: '100%',
    maxWidth: 560,
    alignSelf: 'center',
  },
});
