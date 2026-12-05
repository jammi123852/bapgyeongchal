// 매일 아침 알림: 서버가 만든 문구(/reminders/upcoming)를 폰 로컬 알림으로 예약한다. 서버 푸시는 쓰지 않는다.
// 기본은 꺼짐 — 기획서(v0.1)는 알림 없이 매일 여는지를 먼저 보기로 했으므로 사용자가 켤 때만 동작한다.
// 앱을 열거나 냉장고가 바뀔 때마다 예약을 모두 지우고 앞으로 7일 치를 다시 만든다 (기록이 바뀌면 문구도 바뀌므로).
import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';

import { api } from './api';
import { loadSetting, saveSetting } from './tokenStore';

export const REMINDER_HOUR = 9;
const SETTING = 'reminders';

export const remindersSupported = Platform.OS !== 'web';

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: false,
    shouldSetBadge: false,
  }),
});

export async function remindersEnabled(): Promise<boolean> {
  return (await loadSetting(SETTING)) === 'on';
}

// 켜기: 권한을 묻고, 거절하면 켜지 않는다. 반환값은 실제로 켜졌는지.
export async function enableReminders(token: string): Promise<boolean> {
  if (!remindersSupported) return false;
  const current = await Notifications.getPermissionsAsync();
  const granted = current.granted || (await Notifications.requestPermissionsAsync()).granted;
  if (!granted) return false;
  await saveSetting(SETTING, 'on');
  await rescheduleReminders(token);
  return true;
}

export async function disableReminders(): Promise<void> {
  await saveSetting(SETTING, 'off');
  if (remindersSupported) await Notifications.cancelAllScheduledNotificationsAsync();
}

// 예약 개수를 돌려준다 (꺼져 있거나 웹이면 0).
export async function rescheduleReminders(token: string): Promise<number> {
  if (!remindersSupported || !(await remindersEnabled())) return 0;
  if (Platform.OS === 'android') {
    await Notifications.setNotificationChannelAsync('daily', {
      name: '매일 아침 알림',
      importance: Notifications.AndroidImportance.DEFAULT,
    });
  }
  const upcoming = await api.upcomingReminders(token);
  await Notifications.cancelAllScheduledNotificationsAsync();
  const now = Date.now();
  let count = 0;
  for (const r of upcoming) {
    const [y, m, d] = r.date.split('-').map(Number);
    const at = new Date(y, m - 1, d, REMINDER_HOUR, 0, 0);
    if (at.getTime() <= now) continue; // 오늘 9시가 지났으면 오늘 것은 건너뛴다
    await Notifications.scheduleNotificationAsync({
      content: { title: r.title, body: r.body },
      trigger: { type: Notifications.SchedulableTriggerInputTypes.DATE, date: at, channelId: 'daily' },
    });
    count += 1;
  }
  return count;
}
