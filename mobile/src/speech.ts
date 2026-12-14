// 말로 입력: 폰·브라우저에 들어 있는 음성 인식만 쓴다 (외부 STT 서비스 없음, 2026-10-02).
// 웹(사파리·크롬): Web Speech API. 폰 앱(Expo Go): 내장 음성 인식 모듈이 없어 키보드 마이크 버튼을 안내한다.
import { Platform } from 'react-native';

type Recognition = {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((e: { results: { 0: { transcript: string } }[] }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
};

function recognitionClass(): (new () => Recognition) | null {
  if (Platform.OS !== 'web' || typeof window === 'undefined') return null;
  const w = window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function speechSupported(): boolean {
  return recognitionClass() !== null;
}

// 한 번 듣고 글자로. 권한 거부·소리 없음은 오류 문구로 알려준다.
export function listenOnce(): Promise<string> {
  const Cls = recognitionClass();
  if (!Cls) return Promise.reject(new Error('이 화면에서는 음성 인식을 쓸 수 없어요.'));
  return new Promise((resolve, reject) => {
    const rec = new Cls();
    rec.lang = 'ko-KR';
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    let done = false;
    rec.onresult = (e) => {
      done = true;
      resolve(e.results[0]?.[0]?.transcript ?? '');
    };
    rec.onerror = (e) => {
      done = true;
      reject(
        new Error(
          e.error === 'not-allowed' ? '마이크 권한이 필요해요. 브라우저 설정에서 허용해 주세요.' : '잘 듣지 못했어요. 다시 말해 주세요.',
        ),
      );
    };
    rec.onend = () => {
      if (!done) reject(new Error('잘 듣지 못했어요. 다시 말해 주세요.'));
    };
    rec.start();
  });
}
