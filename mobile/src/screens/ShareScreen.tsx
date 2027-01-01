// 이웃 나눔: 동네 나눔 · 찜 · 내 나눔(매너 온도·후기) · 채팅 (친구 프로젝트 이웃냉장고 기능을 밥경찰에 합침, 2026-11-24).
// 원작: https://github.com/minu2246/NeighborFridge — 같은 흐름을 밥경찰 서버(/share/*)와 디자인(DESIGN.md)으로 다시 만들었다.
// 위치는 집 주소 대신 동네 이름과 대략적인 거리만 보여 준다. 소비기한이 지난 음식은 올릴 수 없고 목록에서도 빠진다.
import * as ImagePicker from 'expo-image-picker';
import { useCallback, useEffect, useRef, useState } from 'react';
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

import {
  API_URL,
  ApiError,
  ChatMessage,
  ChatRoom,
  InventoryItem,
  NeighborProfile,
  PendingReview,
  PhotoInput,
  ReceivedReview,
  ReviewOptions,
  SharePost,
  SharePostStatus,
  ShareProfile,
  ShareSort,
  TradeType,
  api,
} from '../api';
import { DayTag } from '../components/ItemSheet';
import { daysFromToday, formatMonthDayTime, isValidIsoDate } from '../dates';
import { colors, font, pillBase, pop, radius, space, stroke } from '../theme';
import { WIDTH, frame, useLayout } from '../layout';
import { Grid } from '../components/Grid';

interface Props {
  token: string;
  fromItem: InventoryItem | null; // 냉장고 음식 시트에서 "이웃에게 나눔"으로 들어온 경우
  onClose: () => void;
  onUnauthorized: () => void;
}

type Tab = 'near' | 'liked' | 'mine' | 'chats';
type Overlay =
  | { kind: 'profile' }
  | { kind: 'complete'; post: SharePost }
  | { kind: 'review'; pending: PendingReview }
  | { kind: 'neighbor'; userId: string; back: { kind: 'detail'; post: SharePost } | null }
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

function photoUri(post: SharePost): string | null {
  return post.photo_url ? `${API_URL}${post.photo_url}` : null;
}

// 사진 한 장 고르기 (앨범). 취소하면 null
async function pickPhoto(): Promise<PhotoInput | null> {
  const permission = await ImagePicker.requestMediaLibraryPermissionsAsync();
  if (!permission.granted) throw new ApiError(0, '사진 접근 권한이 필요해요.');
  const picked = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], quality: 0.8 });
  if (picked.canceled || !picked.assets?.[0]) return null;
  const a = picked.assets[0];
  return { uri: a.uri, mimeType: a.mimeType, fileName: a.fileName, file: a.file ?? null };
}

function errorText(e: unknown, fallback: string): string {
  return e instanceof ApiError ? e.message : fallback;
}

export function ShareScreen({ token, fromItem, onClose, onUnauthorized }: Props) {
  const { wide, tablet } = useLayout(); // PC 웹 폭 단계 (FINAL-1)
  const [profile, setProfile] = useState<ShareProfile | null>(null);
  const [tab, setTab] = useState<Tab>('near');
  const [overlay, setOverlay] = useState<Overlay>(null);
  const [sort, setSort] = useState<ShareSort>('distance');
  const [trade, setTrade] = useState<TradeType | null>(null);
  const [posts, setPosts] = useState<SharePost[]>([]);
  const [mine, setMine] = useState<SharePost[]>([]);
  const [liked, setLiked] = useState<SharePost[]>([]);
  const [pending, setPending] = useState<PendingReview[]>([]);
  const [me, setMe] = useState<NeighborProfile | null>(null);
  const [newReviews, setNewReviews] = useState(0);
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
      const [near, own, chats, likes, todo, badges] = await Promise.all([
        api.sharePosts(token, sort, trade),
        api.mySharePosts(token),
        api.chats(token),
        api.likedSharePosts(token),
        api.pendingReviews(token),
        api.shareBadges(token),
      ]);
      setPosts(near);
      setMine(own);
      setRooms(chats);
      setLiked(likes);
      setPending(todo);
      setNewReviews(badges.new_reviews);
      if (profile?.user_id) setMe(await api.neighborProfile(token, profile.user_id));
    } catch (e) {
      fail(e, '나눔 목록을 불러오지 못했어요.');
    } finally {
      setLoading(false);
    }
  }, [token, sort, trade, fail, profile?.user_id]);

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

  // 목록의 사본 대신 최신 상태로 연다 (그사이 찜·상태가 바뀌었을 수 있다)
  async function openDetail(post: SharePost) {
    setOverlay({ kind: 'detail', post });
    try {
      const fresh = await api.sharePost(token, post.id);
      setOverlay((cur) => (cur?.kind === 'detail' && cur.post.id === post.id ? { kind: 'detail', post: fresh } : cur));
    } catch (e) {
      fail(e, '나눔을 불러오지 못했어요.');
    }
  }

  async function openChat(post: SharePost) {
    try {
      const room = await api.openChat(token, post.id);
      setOverlay({ kind: 'room', roomId: room.id });
    } catch (e) {
      fail(e, '채팅을 열지 못했어요.');
    }
  }

  async function toggleLike(post: SharePost) {
    try {
      const updated = await api.likeSharePost(token, post.id, !post.liked);
      if (overlay?.kind === 'detail') setOverlay({ kind: 'detail', post: updated });
      loadLists();
    } catch (e) {
      fail(e, '찜하지 못했어요.');
    }
  }

  async function addPhoto(post: SharePost) {
    setError(null);
    try {
      const photo = await pickPhoto();
      if (!photo) return;
      const updated = await api.uploadSharePhoto(token, post.id, photo);
      setOverlay({ kind: 'detail', post: updated });
      setMessage('사진을 올렸어요. 사진 속 위치 정보는 지우고 저장했어요.');
    } catch (e) {
      fail(e, '사진을 올리지 못했어요.');
    }
  }

  async function setStatus(post: SharePost, status: SharePostStatus, completedRoomId: string | null = null) {
    // 나눔 완료는 먼저 받은 사람을 고른다 (후기 대상)
    if (status === 'COMPLETED' && overlay?.kind !== 'complete') {
      setOverlay({ kind: 'complete', post });
      return;
    }
    try {
      const updated = await api.setSharePostStatus(token, post.id, status, completedRoomId);
      setMessage(`${updated.item_name}: ${STATUS_LABEL[updated.status]}`);
      if (overlay?.kind === 'detail') setOverlay({ kind: 'detail', post: updated });
      if (overlay?.kind === 'complete') setOverlay(null);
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
        onDeleted={(p) => {
          setProfile(p);
          setPosts([]);
          setMine([]);
          setRooms([]);
          setLiked([]);
          setPending([]);
          setMe(null);
          setMessage('나눔 기록을 모두 지웠어요.');
        }}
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
  if (overlay?.kind === 'complete') {
    const post = overlay.post;
    const partners = rooms.filter((r) => r.post.id === post.id);
    return (
      <View style={styles.screen}>
        <TopBar title="누구에게 나눴나요?" left="취소" onLeft={() => setOverlay({ kind: 'detail', post })} />
        <ScrollView contentContainerStyle={[styles.content, frame(WIDTH.wide, wide, tablet)]}>
          {partners.map((r) => (
            <Pressable key={r.id} accessibilityRole="button" onPress={() => setStatus(post, 'COMPLETED', r.id)} style={styles.card}>
              <Text style={styles.rowName}>{r.other_nickname}</Text>
              <Text style={styles.meta} numberOfLines={1}>
                {r.last_message ? r.last_message.body : '메시지 없음'}
              </Text>
            </Pressable>
          ))}
          <Pressable accessibilityRole="button" onPress={() => setStatus(post, 'COMPLETED', null)} style={styles.secondary}>
            <Text style={styles.secondaryText}>채팅 밖에서 나눴어요 (후기 없음)</Text>
          </Pressable>
          {error ? <Text style={styles.error}>{error}</Text> : null}
        </ScrollView>
      </View>
    );
  }
  if (overlay?.kind === 'review') {
    return (
      <ReviewForm
        token={token}
        pending={overlay.pending}
        onCancel={closeOverlay}
        onDone={(p) => {
          setMessage(`${p.partner_nickname}님에게 후기를 남겼어요.`);
          closeOverlay();
        }}
        onUnauthorized={onUnauthorized}
      />
    );
  }
  if (overlay?.kind === 'neighbor') {
    const back = overlay.back;
    return (
      <NeighborView
        token={token}
        userId={overlay.userId}
        onBack={() => (back ? setOverlay(back) : closeOverlay())}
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
        <ScrollView contentContainerStyle={[styles.content, frame(WIDTH.wide, wide, tablet)]}>
          {photoUri(post) ? (
            <Image source={{ uri: photoUri(post)! }} style={styles.photo} accessibilityLabel={`${post.item_name} 사진`} />
          ) : null}
          <View style={styles.card}>
            <View style={styles.rowHead}>
              <Text style={styles.detailName}>{post.item_name}</Text>
              <DayTag expiry={post.expiry_date} />
            </View>
            <Text style={styles.meta}>{placeLine(post)}</Text>
            {!post.is_mine ? (
              <Pressable
                accessibilityRole="button"
                onPress={() => setOverlay({ kind: 'neighbor', userId: post.owner_id, back: { kind: 'detail', post } })}
                style={styles.linkButton}
              >
                <Text style={styles.link}>{post.nickname}님 프로필·매너 온도 보기</Text>
              </Pressable>
            ) : null}
            <Text style={styles.meta}>
              {STATUS_LABEL[post.status]}
              {post.from_fridge ? ' · 냉장고에서 올림' : ''}
            </Text>
            {post.place_name ? <Text style={styles.body}>만날 곳: {post.place_name}</Text> : null}
            {post.weight_grams ? <Text style={styles.meta}>무게 약 {post.weight_grams}g</Text> : null}
            {post.allergens.length ? <Text style={styles.meta}>알레르기 표시: {post.allergens.join(', ')}</Text> : null}
            {post.description ? <Text style={styles.body}>{post.description}</Text> : null}
          </View>
          {post.allergen_warning.length ? (
            <View style={styles.warnBox} accessibilityLiveRegion="polite">
              <Text style={styles.warnText}>
                내가 고른 알레르기({post.allergen_warning.join(', ')})가 들어 있을 수 있어요. 받기 전에 포장지를 꼭 확인해 주세요.
              </Text>
            </View>
          ) : null}
          {error ? <Text style={styles.error}>{error}</Text> : null}
          {post.is_mine ? (
            <>
              <OwnerButtons post={post} onStatus={setStatus} />
              {open ? (
                <Pressable accessibilityRole="button" onPress={() => addPhoto(post)} style={styles.secondary}>
                  <Text style={styles.secondaryText}>{post.photo_url ? '사진 바꾸기' : '사진 올리기'}</Text>
                </Pressable>
              ) : null}
              {post.like_count > 0 ? <Text style={styles.meta}>찜한 이웃 {post.like_count}명</Text> : null}
            </>
          ) : open ? (
            <View style={styles.buttonRow}>
              <Pressable
                accessibilityRole="button"
                accessibilityState={{ selected: post.liked }}
                onPress={() => toggleLike(post)}
                style={[styles.secondary, styles.likeButton, post.liked && styles.likeOn]}
              >
                <Text style={[styles.secondaryText, post.liked && styles.likeOnText]}>{post.liked ? '찜함' : '찜하기'}</Text>
              </Pressable>
              <Pressable accessibilityRole="button" onPress={() => openChat(post)} style={[styles.primary, styles.flex]}>
                <Text style={styles.primaryText}>채팅으로 물어보기</Text>
              </Pressable>
            </View>
          ) : (
            <Text style={styles.empty}>이미 끝났거나 기한이 지난 나눔이에요.</Text>
          )}
          <View style={styles.safety}>
            <Text style={styles.safetyText}>
              처음 만날 때는 역·편의점 앞처럼 사람이 많은 곳에서 만나요. 받은 음식은 상태와 기한을 직접 확인해 주세요.
            </Text>
          </View>
        </ScrollView>
      </View>
    );
  }

  // --- 탭 화면 ---
  const list = tab === 'near' ? posts : tab === 'liked' ? liked : tab === 'mine' ? mine : [];
  const mineBadge = pending.length + newReviews;
  return (
    <View style={styles.screen}>
      <TopBar title="이웃 나눔" left="닫기" onLeft={onClose} right="설정" onRight={() => setOverlay({ kind: 'profile' })} />
      <ScrollView contentContainerStyle={[styles.content, frame(WIDTH.wide, wide, tablet)]}>
        {profile?.ready && (
          <Text style={styles.help}>
            {profile.nickname} · {profile.neighborhood_name}
            {profile.has_location ? ` · 반경 ${profile.search_radius_km}km` : ''}
          </Text>
        )}
        <View style={styles.tabs} accessibilityRole="tablist">
          {(
            [
              ['near', '동네'],
              ['liked', '찜'],
              ['mine', mineBadge > 0 ? `내 나눔 ${mineBadge}` : '내 나눔'],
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
                accessibilityLabel={
                  value === 'chats' && unread > 0
                    ? `채팅, 새 메시지 ${unread}개`
                    : value === 'mine' && mineBadge > 0
                      ? `내 나눔, 확인할 후기 ${mineBadge}개`
                      : value === 'near'
                        ? '동네 나눔'
                        : label
                }
                onPress={() => {
                  setTab(value);
                  if (value !== tab) loadLists();
                }}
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
          <>
            {me ? (
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={`내 매너 온도 ${me.manner_temperature}도, 받은 후기 ${me.review_count}개${newReviews ? `, 새 후기 ${newReviews}개` : ''}`}
                onPress={() => setOverlay({ kind: 'neighbor', userId: me.user_id, back: null })}
                style={styles.card}
              >
                <View style={styles.rowHead}>
                  <Text style={styles.rowName}>매너 온도 {me.manner_temperature}°</Text>
                  {newReviews > 0 ? <Text style={styles.badge}>새 후기 {newReviews}</Text> : null}
                </View>
                <Text style={styles.meta}>
                  받은 후기 {me.review_count}개 · 나눔 완료 {me.completed_count}번 · 눌러서 후기 보기
                </Text>
              </Pressable>
            ) : null}
            {pending.map((p) => (
              <Pressable
                key={p.post_id}
                accessibilityRole="button"
                onPress={() => setOverlay({ kind: 'review', pending: p })}
                style={[styles.card, styles.todoCard]}
              >
                <Text style={styles.rowName}>후기 남기기: {p.item_name}</Text>
                <Text style={styles.meta}>
                  {p.partner_nickname}님{p.i_was_owner ? '에게 나눴어요' : '에게 받았어요'}
                </Text>
              </Pressable>
            ))}
            <Pressable accessibilityRole="button" onPress={() => setOverlay({ kind: 'compose', item: null })} style={styles.secondary}>
              <Text style={styles.secondaryText}>+ 나눔 올리기</Text>
            </Pressable>
          </>
        )}

        {loading ? (
          <ActivityIndicator color={colors.primary} style={{ marginVertical: space.xl }} accessibilityLabel="불러오는 중" />
        ) : tab === 'chats' ? (
          rooms.length === 0 ? (
            <Text style={styles.empty}>아직 채팅이 없어요.</Text>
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
              ? '동네에 올라온 나눔이 없어요.'
              : tab === 'liked'
                ? '찜한 나눔이 없어요.'
                : '올린 나눔이 없어요.'}
          </Text>
        ) : (
          <Grid cols={wide ? 3 : tablet ? 2 : 1}>
          {list.map((post) => (
            <Pressable
              key={post.id}
              accessibilityRole="button"
              accessibilityLabel={`${post.item_name}, ${placeLine(post)}, ${STATUS_LABEL[post.status]}`}
              onPress={() => openDetail(post)}
              style={({ pressed }) => [styles.card, pressed && { opacity: 0.85 }]}
            >
              <View style={styles.cardRow}>
                {photoUri(post) ? <Image source={{ uri: photoUri(post)! }} style={styles.thumb} accessibilityLabel="" /> : null}
                <View style={[styles.flex, { gap: space.xs }]}>
                  <View style={styles.rowHead}>
                    <Text style={styles.rowName}>{post.item_name}</Text>
                    <DayTag expiry={post.expiry_date} />
                  </View>
                  <Text style={styles.meta}>{placeLine(post)}</Text>
                  {post.allergen_warning.length ? (
                    <Text style={styles.warnLine}>내 알레르기 확인: {post.allergen_warning.join(', ')}</Text>
                  ) : null}
                  {post.status !== 'ACTIVE' || post.like_count > 0 ? (
                    <Text style={styles.statusText}>
                      {[post.status !== 'ACTIVE' ? STATUS_LABEL[post.status] : null, post.like_count > 0 ? `찜 ${post.like_count}` : null]
                        .filter(Boolean)
                        .join(' · ')}
                    </Text>
                  ) : null}
                </View>
              </View>
            </Pressable>
          ))}
          </Grid>
        )}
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
  const { wide, tablet } = useLayout(); // PC 웹 폭 단계 (FINAL-1)
  return (
    <View style={[styles.topBar, frame(WIDTH.wide, wide, tablet)]}>
      <Pressable accessibilityRole="button" onPress={onLeft} style={styles.barButton}>
        <Text style={styles.barText}>{left}</Text>
      </Pressable>
      <Text style={styles.title} accessibilityRole="header">
        {title}
      </Text>
      {right && onRight ? (
        <Pressable accessibilityRole="button" onPress={onRight} style={styles.barButton}>
          <Text style={styles.barText}>{right}</Text>
        </Pressable>
      ) : (
        <View style={styles.barSpacer} />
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
  onDeleted,
  onUnauthorized,
}: {
  token: string;
  profile: ShareProfile | null;
  onCancel: () => void;
  onSaved: (p: ShareProfile) => void;
  onDeleted: (p: ShareProfile) => void;
  onUnauthorized: () => void;
}) {
  const { wide, tablet } = useLayout(); // PC 웹 폭 단계 (FINAL-1)
  const [notify, setNotify] = useState(profile?.notify_reviews ?? true);
  const [confirmDelete, setConfirmDelete] = useState(false);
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
        setError('위치를 못 찾았어요. 동네 이름으로도 찾을 수 있어요.');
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
        notify_reviews: notify,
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
      <TopBar title="나눔 설정" left="취소" onLeft={onCancel} />
      <ScrollView contentContainerStyle={[styles.content, frame(WIDTH.reading, wide, tablet)]} keyboardShouldPersistTaps="handled">
        <Text style={styles.body}>집 주소는 저장하지 않고, 이웃에게는 대략적인 거리만 보여요.</Text>
        <Field label="닉네임">
          <TextInput value={nickname} onChangeText={setNickname} maxLength={20} style={styles.input} placeholder="예: 망원동두부" />
        </Field>
        <Field label="동네 이름">
          <TextInput value={town} onChangeText={setTown} maxLength={40} style={styles.input} placeholder="예: 망원동" />
        </Field>
        <Field label="내 위치 (선택)">
          {hasLocation ? <Text style={styles.meta}>위치 사용 중 (약 100m 단위)</Text> : null}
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
        <Field label="알림">
          <View style={styles.buttonRow}>
            <Pressable
              accessibilityRole="checkbox"
              accessibilityState={{ checked: notify }}
              aria-checked={notify}
              onPress={() => setNotify((v) => !v)}
              style={[styles.chip, notify && styles.chipOn]}
            >
              <Text style={[styles.chipText, notify && styles.chipTextOn]}>새 후기 알림 배지 받기</Text>
            </Pressable>
          </View>
        </Field>
        {error ? <Text style={styles.error}>{error}</Text> : null}
        <Pressable accessibilityRole="button" onPress={save} disabled={saving} style={[styles.primary, saving && { opacity: 0.85 }]}>
          <Text style={styles.primaryText}>{saving ? '저장 중…' : '저장'}</Text>
        </Pressable>
        {profile?.ready ? (
          <View style={styles.dangerZone}>
            <Text style={styles.meta}>
              내 나눔·채팅·찜·후기와 나눔 프로필을 모두 지워요. 냉장고·식사 기록은 그대로예요. 되돌릴 수 없어요.
            </Text>
            <Pressable
              accessibilityRole="button"
              onPress={async () => {
                if (!confirmDelete) return setConfirmDelete(true);
                try {
                  await api.deleteShareData(token);
                  onDeleted(await api.shareProfile(token));
                } catch (e) {
                  if (e instanceof ApiError && e.status === 401) onUnauthorized();
                  else setError(errorText(e, '지우지 못했어요.'));
                }
              }}
              style={styles.ghost}
            >
              <Text style={styles.dangerText}>{confirmDelete ? '한 번 더 누르면 모두 지워요' : '나눔 기록 모두 지우기'}</Text>
            </Pressable>
          </View>
        ) : null}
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
  const { wide, tablet } = useLayout(); // PC 웹 폭 단계 (FINAL-1)
  const [name, setName] = useState(item?.custom_name ?? '');
  const [expiry, setExpiry] = useState(item?.expiry_date ?? '');
  const [trade, setTrade] = useState<TradeType>('SHARE');
  const [place, setPlace] = useState('');
  const [description, setDescription] = useState('');
  const [photo, setPhoto] = useState<PhotoInput | null>(null);
  const [weight, setWeight] = useState('');
  const [allergens, setAllergens] = useState<string[]>([]);
  const [allergenOptions, setAllergenOptions] = useState<{ code: string; label: string }[]>([]);
  const [here, setHere] = useState<{ latitude: number; longitude: number } | null>(null);
  const [reading, setReading] = useState(false);
  const [labelNote, setLabelNote] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canLocate = typeof navigator !== 'undefined' && !!navigator.geolocation;

  useEffect(() => {
    api.allergenOptions().then(setAllergenOptions).catch(() => undefined);
  }, []);

  // 포장지 사진 → 이름·소비기한·내용량·알레르기 표시 (칸만 채우고, 올리기는 사용자가 확인한 뒤)
  async function readLabel() {
    setError(null);
    setLabelNote(null);
    try {
      const picked = await pickPhoto();
      if (!picked) return;
      setReading(true);
      const r = await api.readShareLabel(token, picked);
      const filled: string[] = [];
      if (r.item_name) {
        setName(r.item_name);
        filled.push('이름');
      }
      if (r.expiry_date) {
        setExpiry(r.expiry_date);
        filled.push('소비기한');
      }
      if (r.weight_grams) {
        setWeight(String(r.weight_grams));
        filled.push(`내용량 ${r.weight_text}`);
      }
      if (r.allergens.length) setAllergens(r.allergens);
      const allergenText = r.allergen_label_found
        ? r.allergen_labels.length
          ? `알레르기 표시: ${r.allergen_labels.join(', ')}`
          : '알레르기 표시는 읽었지만 해당 성분을 찾지 못했어요'
        : '알레르기 표시를 못 찾았어요. 포장을 확인해 주세요.';
      setLabelNote(
        `${filled.length ? `채운 칸: ${filled.join(', ')}.` : '읽어 낸 값이 없어요.'} ${allergenText}. 올리기 전에 꼭 확인해 주세요.`,
      );
    } catch (e) {
      setLabelNote(errorText(e, '사진을 읽지 못했어요. 직접 입력해 주세요.'));
    } finally {
      setReading(false);
    }
  }

  function locateHere() {
    if (!canLocate) return;
    navigator.geolocation.getCurrentPosition(
      (pos) => setHere({ latitude: pos.coords.latitude, longitude: pos.coords.longitude }),
      () => setError('위치를 확인하지 못했어요. 내 동네 위치로 올려요.'),
      { enableHighAccuracy: false, timeout: 10000 },
    );
  }

  async function choosePhoto() {
    setError(null);
    try {
      const picked = await pickPhoto();
      if (picked) setPhoto(picked);
    } catch (e) {
      setError(errorText(e, '사진을 고르지 못했어요.'));
    }
  }

  async function submit() {
    if (!name.trim()) return setError('음식 이름을 입력해 주세요.');
    if (!isValidIsoDate(expiry)) return setError('소비기한을 2026-11-30 처럼 입력하거나 아래에서 골라 주세요.');
    if (expiry < daysFromToday(0)) return setError('소비기한이 지난 음식은 나눌 수 없어요.');
    const grams = weight.trim() ? Number(weight.trim()) : null;
    if (grams !== null && (!Number.isInteger(grams) || grams < 1 || grams > 100000)) {
      return setError('무게는 g 단위 숫자로 입력해 주세요. 예: 300');
    }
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
        ...(grams !== null ? { weight_grams: grams } : {}),
        ...(allergens.length ? { allergens } : {}),
        ...(here ?? {}),
      });
      let done = post;
      if (photo) {
        try {
          done = await api.uploadSharePhoto(token, post.id, photo);
        } catch (e) {
          // 글은 올라갔으니 사진만 실패를 알린다 (내 나눔에서 다시 올릴 수 있다)
          setError(`글은 올렸지만 사진은 못 올렸어요: ${errorText(e, '다시 시도해 주세요.')}`);
        }
      }
      onDone(done);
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
      <ScrollView contentContainerStyle={[styles.content, frame(WIDTH.reading, wide, tablet)]} keyboardShouldPersistTaps="handled">
        {item ? <Text style={styles.help}>냉장고의 “{item.custom_name}”{objectParticle(item.custom_name)} 이웃에게 올려요.</Text> : null}
        <Pressable accessibilityRole="button" onPress={readLabel} disabled={reading} style={[styles.secondary, reading && { opacity: 0.85 }]}>
          <Text style={styles.secondaryText}>{reading ? '포장지 읽는 중…' : '포장지 사진으로 채우기'}</Text>
        </Pressable>
        {labelNote ? (
          <View style={styles.toast} accessibilityLiveRegion="polite">
            <Text style={styles.toastText}>{labelNote}</Text>
          </View>
        ) : null}
        <Field label="음식 이름">
          <TextInput value={name} onChangeText={setName} maxLength={60} style={styles.input} placeholder="예: 두부 반 모" />
        </Field>
        <Field label="소비기한">
          <TextInput value={expiry} onChangeText={setExpiry} maxLength={10} style={styles.input} placeholder="2026-11-30" />
          <ChipRow
            label="소비기한 빠르게 고르기"
            options={EXPIRY_PRESETS.map((p) => {
              const value = daysFromToday(p.offset);
              return { key: p.label, label: p.label, on: expiry === value, press: () => setExpiry(value) };
            })}
          />
        </Field>
        <Field label="종류">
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
        {canLocate ? (
          <Field label="거리 기준 (선택)" hint="켜면 이번 나눔만 지금 있는 곳에서 거리를 재요 (약 100m 단위)">
            <View style={styles.buttonRow}>
              <Pressable
                accessibilityRole="checkbox"
                accessibilityState={{ checked: here !== null }}
                aria-checked={here !== null}
                onPress={() => (here ? setHere(null) : locateHere())}
                style={[styles.chip, here !== null && styles.chipOn]}
              >
                <Text style={[styles.chipText, here !== null && styles.chipTextOn]}>이번엔 지금 위치 기준으로</Text>
              </Pressable>
            </View>
          </Field>
        ) : null}
        <Field label="무게 (선택, g)">
          <TextInput value={weight} onChangeText={setWeight} maxLength={6} keyboardType="number-pad" style={styles.input} placeholder="예: 300" />
        </Field>
        {allergenOptions.length > 0 && (
          <Field label="알레르기 표시 (선택)" hint="포장지에 적힌 성분을 골라 주세요. 받는 이웃이 확인해요">
            <View style={styles.chips}>
              {allergenOptions.map((o) => {
                const on = allergens.includes(o.code);
                return (
                  <Pressable
                    key={o.code}
                    accessibilityRole="checkbox"
                    accessibilityState={{ checked: on }}
                    aria-checked={on}
                    onPress={() => setAllergens((prev) => (on ? prev.filter((x) => x !== o.code) : [...prev, o.code]))}
                    style={[styles.chip, on && styles.chipOn]}
                  >
                    <Text style={[styles.chipText, on && styles.chipTextOn]}>{o.label}</Text>
                  </Pressable>
                );
              })}
            </View>
          </Field>
        )}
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
        <Field label="사진 (선택)" hint="사진 속 위치 정보는 지우고 저장해요">
          <View style={styles.buttonRow}>
            {photo ? <Image source={{ uri: photo.uri }} style={styles.thumb} accessibilityLabel="고른 사진" /> : null}
            <Pressable accessibilityRole="button" onPress={choosePhoto} style={[styles.secondary, styles.flex]}>
              <Text style={styles.secondaryText}>{photo ? '사진 바꾸기' : '사진 고르기'}</Text>
            </Pressable>
            {photo ? (
              <Pressable accessibilityRole="button" onPress={() => setPhoto(null)} style={styles.ghost}>
                <Text style={styles.ghostText}>빼기</Text>
              </Pressable>
            ) : null}
          </View>
        </Field>
        {error ? <Text style={styles.error}>{error}</Text> : null}
        <Pressable accessibilityRole="button" onPress={submit} disabled={saving} style={[styles.primary, saving && { opacity: 0.85 }]}>
          <Text style={styles.primaryText}>{saving ? '올리는 중…' : '이웃에게 올리기'}</Text>
        </Pressable>
      </ScrollView>
    </View>
  );
}

// --- 거래 후기 ---

function ReviewForm({
  token,
  pending,
  onCancel,
  onDone,
  onUnauthorized,
}: {
  token: string;
  pending: PendingReview;
  onCancel: () => void;
  onDone: (p: PendingReview) => void;
  onUnauthorized: () => void;
}) {
  const { wide, tablet } = useLayout(); // PC 웹 폭 단계 (FINAL-1)
  const [options, setOptions] = useState<ReviewOptions | null>(null);
  const [rating, setRating] = useState<number | null>(null);
  const [praises, setPraises] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.reviewOptions(token).then(setOptions).catch((e) => setError(errorText(e, '후기 항목을 불러오지 못했어요.')));
  }, [token]);

  const choices = rating === null || !options ? [] : rating > 0 ? options.positive : options.negative;

  async function submit() {
    if (rating === null) return setError('평가를 골라 주세요.');
    setSaving(true);
    setError(null);
    try {
      onDone(await api.createReview(token, pending.post_id, rating, praises));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) onUnauthorized();
      else setError(errorText(e, '후기를 남기지 못했어요.'));
    } finally {
      setSaving(false);
    }
  }

  return (
    <View style={styles.screen}>
      <TopBar title="거래 후기" left="취소" onLeft={onCancel} />
      <ScrollView contentContainerStyle={[styles.content, frame(WIDTH.reading, wide, tablet)]}>
        <Text style={styles.help}>
          {pending.partner_nickname}님과의 “{pending.item_name}” 거래는 어땠나요?
        </Text>
        {options ? (
          <ChipRow
            label="평가"
            options={[2, 1, -1].map((value) => ({
              key: String(value),
              label: options.ratings[String(value)],
              on: rating === value,
              press: () => {
                setRating(value);
                setPraises([]);
              },
            }))}
          />
        ) : (
          <ActivityIndicator color={colors.primary} accessibilityLabel="불러오는 중" />
        )}
        {choices.length > 0 && (
          <Field label={rating !== null && rating > 0 ? '좋았던 점 (여러 개 가능)' : '아쉬웠던 점 (여러 개 가능)'}>
            <View style={styles.chips}>
              {choices.map((c) => {
                const on = praises.includes(c);
                return (
                  <Pressable
                    key={c}
                    accessibilityRole="checkbox"
                    accessibilityState={{ checked: on }}
                    aria-checked={on}
                    onPress={() => setPraises((prev) => (on ? prev.filter((x) => x !== c) : [...prev, c]))}
                    style={[styles.chip, on && styles.chipOn]}
                  >
                    <Text style={[styles.chipText, on && styles.chipTextOn]}>{c}</Text>
                  </Pressable>
                );
              })}
            </View>
          </Field>
        )}
        {error ? <Text style={styles.error}>{error}</Text> : null}
        <Pressable accessibilityRole="button" onPress={submit} disabled={saving} style={[styles.primary, saving && { opacity: 0.85 }]}>
          <Text style={styles.primaryText}>{saving ? '남기는 중…' : '후기 남기기'}</Text>
        </Pressable>
      </ScrollView>
    </View>
  );
}

// --- 이웃 프로필 (나 포함) ---

function NeighborView({
  token,
  userId,
  onBack,
  onUnauthorized,
}: {
  token: string;
  userId: string;
  onBack: () => void;
  onUnauthorized: () => void;
}) {
  const { wide, tablet } = useLayout(); // PC 웹 폭 단계 (FINAL-1)
  const [profile, setProfile] = useState<NeighborProfile | null>(null);
  const [reviews, setReviews] = useState<ReceivedReview[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.neighborProfile(token, userId), api.receivedReviews(token, userId)])
      .then(([p, r]) => {
        setProfile(p);
        setReviews(r);
        // 내 프로필을 열었으면 새 후기를 본 것으로 표시 (화면의 "새 후기" 표시는 이번엔 그대로 보여 준다)
        if (p.is_me && r.some((x) => x.is_new)) api.markReviewsSeen(token).catch(() => undefined);
      })
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) onUnauthorized();
        else setError(errorText(e, '프로필을 불러오지 못했어요.'));
      });
  }, [token, userId, onUnauthorized]);

  return (
    <View style={styles.screen}>
      <TopBar title={profile ? (profile.is_me ? '내 매너 온도' : `${profile.nickname}님`) : '이웃'} left="뒤로" onLeft={onBack} />
      <ScrollView contentContainerStyle={[styles.content, frame(WIDTH.wide, wide, tablet)]}>
        {error ? <Text style={styles.error}>{error}</Text> : null}
        {!profile && !error ? <ActivityIndicator color={colors.primary} accessibilityLabel="불러오는 중" /> : null}
        {profile && (
          <>
            <View style={styles.card}>
              <Text style={styles.detailName}>{profile.nickname}</Text>
              <Text style={styles.meta}>{profile.neighborhood_name ?? '동네 미정'}</Text>
              <View style={styles.statRow}>
                <Stat label="매너 온도" value={`${profile.manner_temperature}°`} />
                <Stat label="받은 후기" value={`${profile.review_count}`} />
                <Stat label="나눔 완료" value={`${profile.completed_count}`} />
                <Stat label="나눔 중" value={`${profile.active_count}`} />
              </View>
              <Text style={styles.meta}>
                대화한 이웃 {profile.chat_partner_count}명
                {profile.shared_kg > 0 ? ` · 나눈 음식 약 ${profile.shared_kg}kg · 줄인 탄소 약 ${profile.carbon_saved_kg}kg(추정)` : ''}
              </Text>
            </View>
            {profile.praises.length > 0 && (
              <View style={styles.card}>
                <Text style={styles.label}>받은 칭찬</Text>
                {profile.praises.map((p) => (
                  <Text key={p.praise} style={styles.body}>
                    {p.praise} <Text style={styles.meta}>{p.count}</Text>
                  </Text>
                ))}
              </View>
            )}
            <Text style={styles.label}>받은 후기</Text>
            {reviews.length === 0 ? <Text style={styles.empty}>아직 받은 후기가 없어요.</Text> : null}
            {reviews.map((r, i) => (
              <View key={`${r.created_at}-${i}`} style={styles.card}>
                <View style={styles.rowHead}>
                  <Text style={styles.rowName}>
                    {r.rating_label} · {r.item_name}
                  </Text>
                  {r.is_new ? <Text style={styles.badge}>새 후기</Text> : null}
                </View>
                <Text style={styles.meta}>
                  {r.reviewer_nickname} · {formatMonthDayTime(r.created_at)}
                </Text>
                {r.praises.length > 0 ? <Text style={styles.body}>{r.praises.join(', ')}</Text> : null}
              </View>
            ))}
          </>
        )}
      </ScrollView>
    </View>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.stat}>
      <Text style={styles.statValue}>{value}</Text>
      <Text style={styles.statLabel}>{label}</Text>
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
  flex: { flex: 1, minWidth: 0 }, // 웹 입력칸의 기본 최소 폭 때문에 옆 버튼이 밀리지 않게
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
  barButton: { ...pillBase, minHeight: 38, minWidth: 56, paddingHorizontal: space.md },
  barText: { fontSize: font.sm, fontWeight: '700', color: colors.text },
  barSpacer: { minWidth: 56 },
  safety: { backgroundColor: colors.warnSoft, borderRadius: radius.md, padding: space.md, borderWidth: stroke.thin, borderColor: colors.warn },
  safetyText: { fontSize: font.sm, color: colors.warn, lineHeight: 21, fontWeight: '600' },
  title: { fontSize: font.lg + 1, fontWeight: '800', color: colors.text, letterSpacing: -0.3 },
  content: { paddingHorizontal: space.lg, gap: space.md, maxWidth: 560, width: '100%', alignSelf: 'center', paddingBottom: space.lg },
  help: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  tabs: {
    flexDirection: 'row',
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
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
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    backgroundColor: colors.surface,
    justifyContent: 'center',
  },
  chipOn: { borderColor: colors.outline, backgroundColor: colors.primary },
  chipText: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  chipTextOn: { color: colors.primaryText },
  // 동네 게시판에 붙인 쪽지
  card: {
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    padding: space.md,
    gap: space.xs,
    ...pop,
  },
  rowHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: space.md },
  rowName: { fontSize: font.base, fontWeight: '800', color: colors.text, flex: 1 },
  detailName: { fontSize: font.xl, fontWeight: '700', color: colors.text, flex: 1 },
  meta: { fontSize: font.sm, color: colors.sub, lineHeight: 20 },
  body: { fontSize: font.base, color: colors.text, lineHeight: 23 },
  statusText: { fontSize: font.xs, fontWeight: '600', color: colors.primary },
  badge: {
    fontSize: font.xs,
    fontWeight: '700',
    color: colors.primaryText,
    backgroundColor: colors.primary,
    borderRadius: radius.pill,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    ...pop,
    paddingHorizontal: space.sm,
    paddingVertical: 2,
    overflow: 'hidden',
  },
  toast: { backgroundColor: colors.soft, borderRadius: radius.md, padding: space.md, borderWidth: stroke.thin, borderColor: colors.outline },
  toastText: { fontSize: font.sm, color: colors.primary },
  error: { fontSize: font.sm, color: colors.danger },
  empty: { fontSize: font.sm, color: colors.sub, lineHeight: 21, paddingVertical: space.lg },
  note: { fontSize: font.xs, color: colors.sub, lineHeight: 18 },
  source: { fontSize: font.xs, color: colors.sub, textAlign: 'center', paddingTop: space.sm },
  buttonRow: { flexDirection: 'row', gap: space.sm, alignItems: 'center' },
  primary: {
    minHeight: 48,
    borderRadius: radius.pill,
    backgroundColor: colors.primary,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    ...pop,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.lg,
  },
  smallPrimary: {
    minHeight: 44,
    borderRadius: radius.pill,
    backgroundColor: colors.primary,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    ...pop,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.lg,
  },
  primaryText: { color: colors.primaryText, fontSize: font.base, fontWeight: '700' },
  secondary: {
    minHeight: 48,
    borderRadius: radius.md,
    backgroundColor: colors.surface,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.md,
  },
  secondaryText: { color: colors.primary, fontSize: font.base, fontWeight: '700' },
  ghost: { minHeight: 44, justifyContent: 'center', paddingHorizontal: space.md },
  ghostText: { fontSize: font.sm, fontWeight: '600', color: colors.sub },
  dangerZone: { gap: space.xs, paddingTop: space.lg, borderTopWidth: 1, borderTopColor: colors.line },
  warnBox: { backgroundColor: colors.warnSoft, borderRadius: radius.md, padding: space.md },
  warnText: { fontSize: font.sm, color: colors.warn, lineHeight: 20 },
  warnLine: { fontSize: font.xs, fontWeight: '600', color: colors.warn },
  dangerText: { fontSize: font.sm, fontWeight: '600', color: colors.danger },
  field: { gap: space.xs },
  label: { fontSize: font.sm, fontWeight: '600', color: colors.text },
  hint: { fontSize: font.sm, color: colors.text, lineHeight: 20 },
  input: {
    minHeight: 44,
    borderWidth: stroke.thin,
    borderColor: colors.outline,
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
  bubbleOther: { alignSelf: 'flex-start', backgroundColor: colors.surface, borderWidth: stroke.thin, borderColor: colors.outline },
  bubbleText: { fontSize: font.base, color: colors.text, lineHeight: 22 },
  bubbleTime: { fontSize: font.xs, color: colors.sub },
  photo: { width: '100%', aspectRatio: 1, borderRadius: radius.md, backgroundColor: colors.interior },
  thumb: { width: 56, height: 56, borderRadius: radius.sm, backgroundColor: colors.interior },
  cardRow: { flexDirection: 'row', gap: space.md, alignItems: 'center' },
  linkButton: { minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' },
  link: { fontSize: font.sm, fontWeight: '600', color: colors.primary, textDecorationLine: 'underline' },
  likeButton: { minWidth: 96 },
  likeOn: { backgroundColor: colors.soft },
  likeOnText: { color: colors.primary },
  todoCard: { borderColor: colors.primary, backgroundColor: colors.soft },
  statRow: { flexDirection: 'row', gap: space.sm, paddingVertical: space.sm },
  stat: { flex: 1, alignItems: 'center', gap: 2 },
  statValue: { fontSize: font.lg, fontWeight: '700', color: colors.text, fontVariant: ['tabular-nums'] },
  statLabel: { fontSize: font.xs, color: colors.sub },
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
