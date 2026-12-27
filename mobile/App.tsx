// SoloSafe 앱 진입점. 화면은 홈 ↔ 음식 추가 / 성적표 / 정보뿐이라 상태로 전환한다.
// 로그인 화면 없음 (2026-09-30): 기기 키로 계정을 자동으로 받는다.
import { StatusBar } from 'expo-status-bar';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Platform, Pressable, StyleSheet, Text, View } from 'react-native';

import { ApiError, InventoryItem, api } from './src/api';
import { AddItemScreen } from './src/screens/AddItemScreen';
import { CookScreen } from './src/screens/CookScreen';
import { HomeScreen } from './src/screens/HomeScreen';
import { ShareScreen } from './src/screens/ShareScreen';
import { InfoScreen } from './src/screens/InfoScreen';
import { LicensesScreen } from './src/screens/LicensesScreen';
import { MealScreen } from './src/screens/MealScreen';
import { StatsScreen } from './src/screens/StatsScreen';
import { SymptomScreen } from './src/screens/SymptomScreen';
import { colors, radius, space } from './src/theme';
import { clearToken, getOrCreateDeviceKey, loadToken, saveToken } from './src/tokenStore';

type Screen = 'home' | 'add' | 'info' | 'licenses' | 'stats' | 'symptom' | 'cook' | 'meal' | 'share';

// 웹: 키보드로 이동할 때 지금 위치가 보이도록 포커스 링을 그린다 (마우스·터치 클릭에는 안 보임).
if (Platform.OS === 'web' && typeof document !== 'undefined') {
  const focusStyle = document.createElement('style');
  focusStyle.textContent =
    '[role="button"]:focus-visible,[role="radio"]:focus-visible,[role="checkbox"]:focus-visible,' +
    '[role="tab"]:focus-visible,[role="link"]:focus-visible,input:focus-visible,textarea:focus-visible' +
    `{outline:2px solid ${colors.primary} !important;outline-offset:2px}`;
  document.head.appendChild(focusStyle);
  // 글꼴: Wanted Sans 가변 글꼴(OFL-1.1, public/fonts). 상대 경로라 체험판(/bapgyeongchal/)에서도 같은 파일을 찾는다.
  // :not(#_) 로 react-native-web 의 기본 글꼴 클래스보다 우선한다. 시트(Modal)는 #root 밖에 그려져 body 전체에 건다. 폰 앱(iOS·Android)은 시스템 글꼴 그대로.
  const fontStyle = document.createElement('style');
  fontStyle.textContent =
    "@font-face{font-family:'Wanted Sans';src:url('fonts/WantedSansVariable.ttf') format('truetype');" +
    'font-weight:100 1000;font-display:swap}' +
    "html body *:not(#_){font-family:'Wanted Sans',system-ui,-apple-system,'Apple SD Gothic Neo','Malgun Gothic',sans-serif}";
  document.head.appendChild(fontStyle);
}

export default function App() {
  const [token, setToken] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [screen, setScreen] = useState<Screen>('home');
  // 등록 후 홈을 새로 불러오기 위한 key
  const [homeKey, setHomeKey] = useState(0);
  // 이웃 나눔을 냉장고 음식 시트에서 열었을 때 그 음식
  const [shareItem, setShareItem] = useState<InventoryItem | null>(null);

  // 기기 키로 새 토큰을 받는다 (첫 실행이면 서버가 계정을 만든다).
  const connectDevice = useCallback(async () => {
    setReady(false);
    setStartError(null);
    try {
      const { access_token } = await api.device(await getOrCreateDeviceKey());
      await saveToken(access_token);
      setToken(access_token);
    } catch (e) {
      setStartError(e instanceof ApiError ? e.message : '시작하지 못했어요.');
    } finally {
      setReady(true);
    }
  }, []);

  useEffect(() => {
    loadToken().then((saved) => {
      if (saved) {
        setToken(saved);
        setReady(true);
      } else {
        connectDevice();
      }
    });
  }, [connectDevice]);

  // 토큰 만료(7일) 등으로 401 이 나면 같은 기기 키로 다시 받는다. 데이터는 그대로다.
  const reconnect = useCallback(async () => {
    await clearToken();
    setToken(null);
    await connectDevice();
  }, [connectDevice]);

  let content;
  if (!ready) {
    content = <ActivityIndicator style={{ flex: 1 }} color={colors.primary} />;
  } else if (!token) {
    content = (
      <View style={styles.center}>
        <Text style={styles.errorText}>{startError ?? '시작하지 못했어요.'}</Text>
        <Pressable accessibilityRole="button" onPress={connectDevice} style={styles.retry}>
          <Text style={styles.retryText}>다시 시도</Text>
        </Pressable>
      </View>
    );
  } else if (screen === 'cook') {
    content = (
      <CookScreen
        token={token}
        onClose={() => {
          setHomeKey((k) => k + 1); // 요리했어요로 재료가 바뀌었을 수 있어 홈을 새로 불러온다
          setScreen('home');
        }}
        onUnauthorized={reconnect}
      />
    );
  } else if (screen === 'symptom') {
    content = (
      <SymptomScreen
        token={token}
        onClose={() => setScreen('home')}
        onUnauthorized={reconnect}
        onMeal={() => setScreen('meal')}
      />
    );
  } else if (screen === 'share') {
    content = (
      <ShareScreen
        token={token}
        fromItem={shareItem}
        onClose={() => {
          setShareItem(null);
          setScreen('home');
        }}
        onUnauthorized={reconnect}
      />
    );
  } else if (screen === 'meal') {
    content = <MealScreen token={token} onClose={() => setScreen('home')} onUnauthorized={reconnect} />;
  } else if (screen === 'stats') {
    content = <StatsScreen token={token} onClose={() => setScreen('home')} onUnauthorized={reconnect} />;
  } else if (screen === 'licenses') {
    content = <LicensesScreen onClose={() => setScreen('info')} />;
  } else if (screen === 'info') {
    content = (
      <InfoScreen
        token={token}
        onClose={() => setScreen('home')}
        onLicenses={() => setScreen('licenses')}
        onRecovered={(next) => {
          // 복구 코드로 옮겨 온 계정으로 바꾸고 홈을 새로 불러온다
          setToken(next);
          setHomeKey((k) => k + 1);
          setScreen('home');
        }}
      />
    );
  } else if (screen === 'add') {
    content = (
      <AddItemScreen
        token={token}
        onCancel={() => setScreen('home')}
        onDone={() => {
          setHomeKey((k) => k + 1);
          setScreen('home');
        }}
      />
    );
  } else {
    content = (
      <HomeScreen
        key={homeKey}
        token={token}
        onAdd={() => setScreen('add')}
        onCook={() => setScreen('cook')}
        onInfo={() => setScreen('info')}
        onStats={() => setScreen('stats')}
        onSymptom={() => setScreen('symptom')}
        onMeal={() => setScreen('meal')}
        onShare={(item) => {
          setShareItem(item);
          setScreen('share');
        }}
        onUnauthorized={reconnect}
      />
    );
  }

  return (
    <View style={styles.root}>
      {content}
      <StatusBar style="dark" />
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: space.lg, gap: space.md },
  errorText: { fontSize: 15, color: colors.text, textAlign: 'center' },
  retry: { paddingHorizontal: space.lg, paddingVertical: space.sm, borderRadius: radius.sm, backgroundColor: colors.primary },
  retryText: { color: colors.primaryText, fontSize: 15, fontWeight: '600' },
});
