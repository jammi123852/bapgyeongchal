"""애플리케이션 설정.

secret 은 코드에 넣지 않는다. 모든 값은 환경변수 또는 .env 에서 읽는다.
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """환경변수 기반 설정.

    DATABASE_URL 은 필수이며 기본값을 코드에 두지 않는다.
    (기본값을 두면 잘못된 DB 에 조용히 연결될 수 있다.)
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "SoloSafe"
    app_version: str = "0.1.0"

    database_url: str
    test_database_url: str | None = None

    # SQLAlchemy echo. 로컬 디버깅용이며 기본은 꺼둔다.
    sql_echo: bool = False

    # 인증 (Step 3). JWT_SECRET 은 필수이며 기본값을 두지 않는다.
    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    # 모바일 앱 v0.1 은 refresh token 없이 access token 하나로 운영한다.
    access_token_expire_minutes: int = 60 * 24 * 7

    # Eat-First 기본 알고리즘 (baseline0 | baseline1). algorithm_version 으로 행마다 기록된다.
    eat_first_algorithm: str = "policy1"  # FINAL-3: 개봉 후 3일 일괄 규칙(baseline1) 대신 식품별 공식 보관 정책

    # OCR 서버 (ocr_service/, 별도 venv). 사진 → 소비기한 후보.
    ocr_service_url: str = "http://127.0.0.1:8001"
    ocr_timeout_seconds: float = 60.0
    # 이웃 나눔 사진 저장 폴더 (git 제외 data/ 아래). 비우면 프로젝트 루트의 data/share_photos
    share_photo_dir: str = ""
    # M5 공동 식사 웹 확인 링크(앱 설치 없이 참여). 보안 검토 전에는 실제 서비스에서 켜지 않는다(기본 꺼짐).
    guest_web_enabled: bool = False
    # M6: 공동 섭취자 기능 전체(공동 식사·초대·참여자 증상 공유·웹 참여) — 사용자 요청으로 활성 기능에서 제외(기본 꺼짐, 코드 보존)
    shared_meal_enabled: bool = False
    # FINAL-1 데모 모드: 회원가입 없이 가상 기록으로 체험. 공개 배포 전에는 별도 승인 필요.
    demo_mode_enabled: bool = True
    demo_starts_per_ip_hour: int = 20  # 한 주소에서 1시간에 만들 수 있는 데모 수
    demo_starts_per_hour: int = 300  # 전체 1시간 상한(서버 자원 보호)

    # 레시피 수집 (scripts/import_recipes_*.py 만 사용, 앱 요청 경로에서는 부르지 않는다).
    # 둘 다 무료 키. 값은 .env 에만 둔다.
    foodsafety_api_key: str | None = None  # 식품안전나라 인증키 (COOKRCP01)
    youtube_api_key: str | None = None  # YouTube Data API v3

    # 브라우저(Expo web) 개발용 허용 origin. 네이티브 앱은 CORS 와 무관하다.
    cors_origins: list[str] = ["http://localhost:8081", "http://127.0.0.1:8081"]


@lru_cache
def get_settings() -> Settings:
    """설정 싱글턴. 테스트에서 환경변수를 바꾼 경우 cache_clear() 로 초기화한다."""
    return Settings()  # type: ignore[call-arg]
