// 토큰·기기 키 보관. 폰에서는 SecureStore(키체인/키스토어), 웹 개발 화면에서는 localStorage.
// 로그인 화면은 없다 (2026-09-30). 앱이 처음 켜질 때 기기 키를 만들고 그 키로 계정을 받는다.
import * as Crypto from 'expo-crypto';
import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';

const KEY = 'solosafe.access_token';
const DEVICE_KEY = 'solosafe.device_key';

async function readItem(key: string): Promise<string | null> {
  if (Platform.OS === 'web') {
    try {
      return window.localStorage.getItem(key);
    } catch {
      return null;
    }
  }
  return SecureStore.getItemAsync(key);
}

async function writeItem(key: string, value: string): Promise<void> {
  if (Platform.OS === 'web') {
    try {
      window.localStorage.setItem(key, value);
    } catch {
      // 저장 불가(사생활 보호 모드 등)면 이번 실행 동안만 유지
    }
    return;
  }
  await SecureStore.setItemAsync(key, value);
}

// 무작위 기기 키 (32바이트 hex 64자). 저장하지 않는다.
export function newDeviceKey(): string {
  const bytes = Crypto.getRandomBytes(32);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

// 기기 키 = 이 기기의 계정. 지우면 새 계정이 생기고 기존 냉장고 목록은 이 기기에서 볼 수 없다
// (예전 기기에서 만든 복구 코드로 되찾을 수 있다: 정보 화면 '기기 옮기기').
export async function getOrCreateDeviceKey(): Promise<string> {
  const existing = await readItem(DEVICE_KEY);
  if (existing) return existing;
  const key = newDeviceKey();
  await writeItem(DEVICE_KEY, key);
  return key;
}

// 복구 코드로 옮겨 온 계정의 새 기기 키를 이 기기의 키로 저장한다.
export async function saveDeviceKey(key: string): Promise<void> {
  await writeItem(DEVICE_KEY, key);
}

export async function loadToken(): Promise<string | null> {
  if (Platform.OS === 'web') {
    try {
      return window.localStorage.getItem(KEY);
    } catch {
      return null;
    }
  }
  return SecureStore.getItemAsync(KEY);
}

export async function saveToken(token: string): Promise<void> {
  if (Platform.OS === 'web') {
    try {
      window.localStorage.setItem(KEY, token);
    } catch {
      // 저장 불가(사생활 보호 모드 등)면 이번 실행 동안만 로그인 유지
    }
    return;
  }
  await SecureStore.setItemAsync(KEY, token);
}

export async function clearToken(): Promise<void> {
  if (Platform.OS === 'web') {
    try {
      window.localStorage.removeItem(KEY);
    } catch {
      // 무시
    }
    return;
  }
  await SecureStore.deleteItemAsync(KEY);
}

// 앱 설정 (예: 알림 켬/끔). 비밀값이 아니지만 같은 저장소를 쓴다.
export async function loadSetting(key: string): Promise<string | null> {
  return readItem(`solosafe.setting.${key}`);
}

export async function saveSetting(key: string, value: string): Promise<void> {
  await writeItem(`solosafe.setting.${key}`, value);
}

// FINAL-1 데모 모드: 일반 계정 키(solosafe.device_key·access_token)와 따로 둔다. 데모를 끝내면 지운다.
const DEMO_KEY = 'solosafe.demo_device_key';
const DEMO_TOKEN = 'solosafe.demo_access_token';
const MODE = 'solosafe.mode';

async function removeItem(key: string): Promise<void> {
  if (Platform.OS === 'web') {
    try {
      window.localStorage.removeItem(key);
    } catch {
      // 저장소를 못 쓰는 브라우저: 무시
    }
    return;
  }
  await SecureStore.deleteItemAsync(key);
}

export async function loadDemo(): Promise<{ deviceKey: string; token: string } | null> {
  if ((await readItem(MODE)) !== 'demo') return null;
  const deviceKey = await readItem(DEMO_KEY);
  const token = await readItem(DEMO_TOKEN);
  return deviceKey && token ? { deviceKey, token } : null;
}

export async function saveDemo(deviceKey: string, token: string): Promise<void> {
  await writeItem(DEMO_KEY, deviceKey);
  await writeItem(DEMO_TOKEN, token);
  await writeItem(MODE, 'demo');
}

export async function clearDemo(): Promise<void> {
  await removeItem(DEMO_KEY);
  await removeItem(DEMO_TOKEN);
  await writeItem(MODE, 'normal');
}
