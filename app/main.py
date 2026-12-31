"""SoloSafe FastAPI 애플리케이션 (v0.1 Step 1).

이 단계에는 바코드/OCR/레시피/알림/ML/회수/건강 기능이 없다.
백엔드와 DB 연결을 검증하는 최소 구성만 포함한다.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import auth as auth_routes
from app.api.routes import demo as demo_routes
from app.api.routes import symptom_overview as symptom_overview_routes
from app.api.routes import recovery as recovery_routes  # EXP-RECOVERY-02
from app.api.routes import eat_first as eat_first_routes
from app.api.routes import foods as food_routes
from app.api.routes import health as health_routes
from app.api.routes import inventory as inventory_routes
from app.api.routes import m11 as m11_routes
from app.api.routes import m12 as m12_routes
from app.api.routes import m13 as m13_routes
from app.api.routes import m14 as m14_routes
from app.api.routes import m15 as m15_routes
from app.api.routes import m2 as m2_routes
from app.api.routes import m3 as m3_routes
from app.api.routes import m4 as m4_routes
from app.api.routes import m5 as m5_routes
from app.api.routes import m6_storage as m6_storage_routes
from app.api.routes import m6_mechanism as m6_mechanism_routes
from app.api.routes import meals as meal_routes
from app.api.routes import share as share_routes
from app.api.routes import ocr as ocr_routes
from app.api.routes import recipes as recipe_routes
from app.api.routes import reminders as reminder_routes
from app.api.routes import stats as stats_routes
from app.api.routes import symptoms as symptom_routes
from app.core.config import get_settings
from app.db.session import SessionLocal, check_database_connection

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """기동 시 DB 연결을 한 번 확인하고 로그로만 남긴다.

    연결 실패로 프로세스를 죽이지는 않는다. DB 가 늦게 뜨는 로컬 환경에서
    앱이 계속 재시작되는 것을 막기 위해서다. 상태는 /health/db 로 확인한다.
    """
    with SessionLocal() as db:
        if check_database_connection(db):
            logger.info("database connection: ok")
        else:
            logger.warning("database connection: failed (see /health/db)")
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],  # M1.4: 같은 저장 요청 키
    )
    app.include_router(health_routes.router)
    app.include_router(auth_routes.router)
    app.include_router(inventory_routes.router)
    app.include_router(eat_first_routes.router)
    app.include_router(ocr_routes.router)
    app.include_router(recipe_routes.router)
    app.include_router(food_routes.router)
    app.include_router(stats_routes.router)
    app.include_router(reminder_routes.router)
    app.include_router(m11_routes.router)
    app.include_router(m12_routes.router)
    app.include_router(m13_routes.router)
    app.include_router(m14_routes.router)
    app.include_router(m15_routes.router)
    app.include_router(m2_routes.router)
    app.include_router(m3_routes.router)
    app.include_router(m4_routes.router)
    app.include_router(m5_routes.router)
    app.include_router(m6_storage_routes.router)
    app.include_router(m6_mechanism_routes.router)
    app.include_router(symptom_routes.router)
    app.include_router(meal_routes.router)
    app.include_router(share_routes.router)
    app.include_router(demo_routes.router)  # FINAL-1 데모 모드
    app.include_router(symptom_overview_routes.router)  # FINAL-2 배 아파요 종합 결과
    app.include_router(recovery_routes.router)  # EXP-RECOVERY-02 경과 기록·상태별 식사 안내
    return app


app = create_app()
