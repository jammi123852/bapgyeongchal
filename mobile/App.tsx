// SoloSafe 앱 진입점. 화면은 홈 ↔ 음식 추가 / 성적표 / 정보뿐이라 상태로 전환한다.
// 로그인 화면 없음 (2026-09-30): 기기 키로 계정을 자동으로 받는다.
import { StatusBar } from 'expo-status-bar';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Platform, Pressable, StyleSheet, Text, View } from 'react-native';

import { ApiError, DemoStart, InventoryItem, api } from './src/api';
import { DemoBar, DemoDest, DemoMenu } from './src/components/DemoMode';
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
import { clearDemo, clearToken, getOrCreateDeviceKey, loadDemo, loadToken, saveDemo, saveToken } from './src/tokenStore';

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
  // QA-01: 먹은 것 화면을 어디서 열었는지(닫으면 그 화면으로 돌아간다) · 배 아파요 결과 다시 불러오기 신호
  const [mealFrom, setMealFrom] = useState<Screen>('home');
  const [symptomRefresh, setSymptomRefresh] = useState(0);
  const openMeal = (from: Screen) => {
    setMealFrom(from);
    setScreen('meal');
  };
  // 등록 후 홈을 새로 불러오기 위한 key
  const [homeKey, setHomeKey] = useState(0);
  // 이웃 나눔을 냉장고 음식 시트에서 열었을 때 그 음식
  const [shareItem, setShareItem] = useState<InventoryItem | null>(null);
  // FINAL-1 데모 모드: 서버 데모 세션 계정(가상 기록). 일반 계정 토큰·기기 키는 그대로 두고 따로 보관한다
  const [demo, setDemo] = useState<{ scenario: string; label: string } | null>(null);
  const [demoBusy, setDemoBusy] = useState(false);
  const [demoMenu, setDemoMenu] = useState(false);
  const [demoError, setDemoError] = useState<string | null>(null);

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

  const startNormal = useCallback(() => {
    loadToken().then((saved) => {
      if (saved) {
        setToken(saved);
        setReady(true);
      } else {
        connectDevice();
      }
    });
  }, [connectDevice]);

  // 데모 계정으로 바꾼다 (서버가 새 데모 세션을 만들고 가상 기록을 채운 뒤)
  const enterDemo = useCallback(async (d: DemoStart, dest: Screen = 'home') => {
    await saveDemo(d.device_key, d.access_token);
    setToken(d.access_token);
    setDemo({ scenario: d.scenario, label: d.scenario_label });
    setHomeKey((k) => k + 1);
    setScreen(dest);
  }, []);

  const startDemo = useCallback(async (scenario = 'full', dest: Screen = 'home') => {
    setDemoBusy(true);
    setDemoError(null);
    try {
      if (demo && token) await api.demoEnd(token).catch(() => undefined); // 지금 데모는 끝내고 새 데모로
      await enterDemo(await api.demoStart(scenario), dest);
    } catch (e) {
      setDemoError(e instanceof ApiError ? e.message : '데모를 시작하지 못했어요.');
    } finally {
      setDemoBusy(false);
    }
  }, [demo, token, enterDemo]);

  const exitDemo = useCallback(async () => {
    if (token && demo) await api.demoEnd(token).catch(() => undefined);
    await clearDemo();
    setDemo(null);
    setToken(null);
    setScreen('home');
    setHomeKey((k) => k + 1);
    startNormal(); // 일반 계정(기존 기기 키)으로 돌아간다 — 데모에서 바꾼 내용은 옮겨지지 않는다
  }, [token, demo, startNormal]);

  const resetDemo = useCallback(async () => {
    if (!token) return;
    setDemoBusy(true);
    try {
      await enterDemo(await api.demoReset(token));
    } catch (e) {
      setDemoError(e instanceof ApiError ? e.message : '초기화하지 못했어요.');
    } finally {
      setDemoBusy(false);
    }
  }, [token, enterDemo]);

  useEffect(() => {
    (async () => {
      const saved = await loadDemo();
      if (saved) {
        try {
          const me = await api.demoMe(saved.token);
          if (me.is_demo && me.scenario) {
            setToken(saved.token);
            setDemo({ scenario: me.scenario, label: me.scenario_label ?? '데모' });
            setReady(true);
            return;
          }
        } catch {
          // 끝났거나 만료된 데모: 일반 모드로
        }
        await clearDemo();
      }
      // 평가자용 주소: ?demo=1 (또는 ?demo=<시나리오>) 로 열면 바로 데모를 만든다
      if (Platform.OS === 'web' && typeof window !== 'undefined') {
        const q = new URLSearchParams(window.location.search).get('demo');
        if (q) {
          try {
            const d = await api.demoStart(q === '1' ? 'full' : q);
            await saveDemo(d.device_key, d.access_token);
            setToken(d.access_token);
            setDemo({ scenario: d.scenario, label: d.scenario_label });
            setReady(true);
            window.history.replaceState(null, '', window.location.pathname);
            return;
          } catch {
            // 실패하면 일반 모드로 연다
          }
        }
      }
      startNormal();
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 토큰 만료(7일) 등으로 401 이 나면 같은 기기 키로 다시 받는다. 데이터는 그대로다.
  const reconnect = useCallback(async () => {
    if (demo) {
      // 데모 토큰이 끝났으면(초기화·종료·만료) 데모를 닫고 일반 모드로. 일반 계정에는 손대지 않는다
      await exitDemo();
      return;
    }
    await clearToken();
    setToken(null);
    await connectDevice();
  }, [connectDevice, demo, exitDemo]);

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
    content = null; // QA-01: 배 아파요는 아래에서 따로 그린다(먹은 것 화면을 위에 띄우는 동안 입력 상태를 지키려고)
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
    content = (
      <MealScreen
        token={token}
        onClose={() => {
          // QA-01: 연 화면으로 돌아간다. 배 아파요에서 열었으면 그 화면(입력 그대로) + 결과 다시 불러오기
          if (mealFrom === 'symptom') setSymptomRefresh((k) => k + 1);
          setScreen(mealFrom === 'meal' ? 'home' : mealFrom);
          setMealFrom('home');
        }}
        onUnauthorized={reconnect}
        onSymptom={() => setScreen('symptom')}
      />
    );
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
        demo={!!demo}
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
        onMeal={() => openMeal('home')}
        onShare={(item) => {
          setShareItem(item);
          setScreen('share');
        }}
        onUnauthorized={reconnect}
        onStartDemo={demo ? undefined : () => startDemo('full')}
        demoBusy={demoBusy}
      />
    );
  }

  return (
    <View style={styles.root}>
      {demo && (
        <DemoBar label={demo.label} busy={demoBusy} onMenu={() => setDemoMenu(true)} onReset={resetDemo} onEnd={exitDemo} />
      )}
      {demoError && (
        <Pressable accessibilityRole="alert" onPress={() => setDemoError(null)} style={styles.demoError}>
          <Text style={styles.errorText}>{demoError} (눌러서 닫기)</Text>
        </Pressable>
      )}
      {/* QA-01: 배 아파요 화면은 먹은 것 화면을 위에 띄우는 동안에도 숨겨 둔 채 유지한다(증상 선택·입력 중 내용·답한 질문 보존) */}
      {ready && token && (screen === 'symptom' || (screen === 'meal' && mealFrom === 'symptom')) && (
        <View style={screen === 'symptom' ? styles.fill : styles.hidden}>
          <SymptomScreen
            key={token}
            token={token}
            onClose={() => setScreen('home')}
            onUnauthorized={reconnect}
            onMeal={() => openMeal('symptom')}
            refreshKey={symptomRefresh}
          />
        </View>
      )}
      {content}
      <DemoMenu
        visible={demoMenu}
        current={demo?.scenario ?? null}
        onClose={() => setDemoMenu(false)}
        onGo={(d: DemoDest) => { setDemoMenu(false); if (d === 'meal') setMealFrom('home'); setScreen(d); }}
        onCase={(key) => { setDemoMenu(false); startDemo(key, key === 'full' ? 'home' : 'symptom'); }}
      />
      <StatusBar style="dark" />
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  fill: { flex: 1 },
  hidden: { display: 'none' },
  demoError: { backgroundColor: colors.dangerSoft, padding: space.sm, alignItems: 'center' },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: space.lg, gap: space.md },
  errorText: { fontSize: 15, color: colors.text, textAlign: 'center' },
  retry: { paddingHorizontal: space.lg, paddingVertical: space.sm, borderRadius: radius.sm, backgroundColor: colors.primary },
  retryText: { color: colors.primaryText, fontSize: 15, fontWeight: '600' },
});
