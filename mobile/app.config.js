// app.json 을 그대로 쓰고, 공개 체험판(GitHub Pages) 빌드일 때만 하위 경로를 붙인다.
//   EXPO_PUBLIC_DEMO=1 BAP_WEB_DEPLOY=1 npx expo export --platform web --output-dir dist-demo
// 개발 서버(npx expo start)에는 영향이 없다.
module.exports = ({ config }) =>
  process.env.BAP_WEB_DEPLOY === '1'
    ? { ...config, experiments: { ...(config.experiments ?? {}), baseUrl: '/bapgyeongchal' } }
    : config;
