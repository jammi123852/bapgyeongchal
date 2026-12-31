"""임박 재료 요리 추천 라우트."""

from __future__ import annotations

import math
import re
import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.enums import RecipeSource, UserActionType
from app.db.session import get_db
from app.models import IngredientPrice, Recipe, User
from app.schemas.recipes import (
    CookedRequest,
    CookedResponse,
    MissingIngredient,
    PriceInfo,
    RecipeBatch,
    RecipeEventRequest,
    RecipeSuggestion,
    RecipeUse,
    StyleCount,
)
from app.services.actions import ActionError, record_action
from app.services.buy_units import BUY_UNIT_GRAMS, buy_hint_for, parse_grams, use_fraction
from app.services.inventory import get_item
from app.services.price_map import price_key
from app.services.recipe_tags import STYLES
from app.services.recipe_recommendations import (
    PricedCount,
    create_batch,
    get_own,
    mark_shown,
    record_event,
)
from app.services.recipes import (
    ALGORITHM_BY_MODE,
    MODES,
    Suggestion,
    is_easy,
    leftover_map,
    style_counts,
    style_counts_mode,
    suggest,
    suggest_mode,
)

router = APIRouter(prefix="/recipes", tags=["recipes"])

ATTRIBUTION = {
    RecipeSource.FOODSAFETY: "식품의약품안전처 식품안전나라 조리식품 레시피",
    RecipeSource.YOUTUBE: "YouTube",
    RecipeSource.OWN: "밥경찰 자체 레시피 (팀 작성)",
}


def _check_style(style: str | None) -> None:
    if style is not None and style not in STYLES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="알 수 없는 분류입니다.")


LEFTOVER_NAMES_MAX = 3
LEFTOVER_MAX_USE = 0.5  # 산 것의 절반 이하만 쓸 때 '남는 재료' 로 본다


def _to_responses(
    db: Session, suggestions: list[Suggestion], leftovers: dict[str, list[str]] | None = None,
) -> list[RecipeSuggestion]:
    prices = {p.key: p for p in db.scalars(sa.select(IngredientPrice))}

    def price_of(key: str) -> PriceInfo | None:
        mapped = price_key(key)
        row = prices.get(mapped) if mapped else None
        if row is None:
            return None
        return PriceInfo(unit=row.unit, low=row.price_low, high=row.price_high, survey_month=row.survey_month)

    def cost_of(price: PriceInfo | None, amount: str) -> tuple[int | None, int | None]:
        # 무게당 가격('100g' 처럼 숫자+g 만 있는 단위)일 때만 필요한 양에 비례. 나머지는 사는 단위 한 개 값
        if price is None:
            return None, None
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*g\s*", price.unit)
        grams = parse_grams(amount) if m else None
        if m and grams:
            per = float(m.group(1))
            factor = grams / per
            return (math.ceil(price.low * factor / 10) * 10, math.ceil(price.high * factor / 10) * 10)
        return price.low, price.high

    def use_of(price: PriceInfo | None, key: str, amount: str, low: int | None, high: int | None,
               ) -> tuple[int | None, int | None]:
        # 사는 값(low~high) 중 이 요리에 쓰는 양만큼. 묶음 단위도 쓰는 비율로 나눈다. 비율을 모르면 사는 값 그대로,
        # 사는 값보다 커지지는 않게 한다 (한 단위보다 많이 쓰는 경우)
        if price is None or low is None or high is None:
            return None, None
        frac = use_fraction(key, price.unit, amount)
        if frac is None:
            return low, high
        use_low = min(low, math.ceil(price.low * frac[0] / 10) * 10)
        use_high = min(high, math.ceil(price.high * frac[1] / 10) * 10)
        return use_low, max(use_low, use_high)

    def leaves_rest(price: PriceInfo | None, key: str, amount: str) -> bool:
        # 사면 절반 넘게 남는가: 가격 단위 기준 쓰는 비율, 없으면 무게표(1개 약 Ng) 기준
        frac = use_fraction(key, price.unit, amount) if price is not None else None
        if frac is not None:
            return frac[1] <= LEFTOVER_MAX_USE
        grams = parse_grams(amount)
        return grams is not None and key in BUY_UNIT_GRAMS and grams <= BUY_UNIT_GRAMS[key][0] * LEFTOVER_MAX_USE

    out = []
    for s in suggestions:
        recipe = s.recipe
        is_youtube = recipe.source == RecipeSource.YOUTUBE
        missing = []
        for m in s.missing:
            price = price_of(m.key)
            low, high = cost_of(price, m.amount)
            use_low, use_high = use_of(price, m.key, m.amount, low, high)
            others: list[str] = []
            if leftovers is not None and not m.optional and leaves_rest(price, m.key, m.amount):
                others = [n for n in leftovers.get(m.key, []) if n != recipe.name]
            missing.append(MissingIngredient(name=m.name, amount=m.amount, price=price, optional=m.optional,
                                             buy_hint=buy_hint_for(m.key, m.amount), cost_low=low, cost_high=high,
                                             use_low=use_low, use_high=use_high,
                                             leftover_count=len(others),
                                             leftover_names=others[:LEFTOVER_NAMES_MAX]))
        priced = [(m.cost_low, m.cost_high) for m in missing if m.cost_low is not None]
        used = [(m.use_low, m.use_high) for m in missing if m.use_low is not None]
        # '가격 모르는 재료' 는 빼도 되는 양념(optional)은 세지 않는다 (사지 않아도 되므로).
        unpriced = sum(1 for m in missing if m.price is None and not m.optional)
        out.append(RecipeSuggestion(
            recipe_id=recipe.id,
            source=recipe.source,
            name=recipe.name,
            category=recipe.category,
            image_url=recipe.image_url,
            url=f"https://www.youtube.com/watch?v={recipe.external_id}" if is_youtube else None,
            video_id=recipe.external_id if is_youtube else None,
            channel_title=recipe.channel_title,
            steps=recipe.steps,
            uses=[_recipe_use(db, u) for u in s.uses],
            missing=missing,
            missing_price_low=sum(lo for lo, _ in priced) if priced else None,
            missing_price_high=sum(hi for _, hi in priced) if priced else None,
            missing_use_low=sum(lo for lo, _ in used) if used else None,
            missing_use_high=sum(hi for _, hi in used) if used else None,
            missing_unpriced=unpriced,
            tags=recipe.tags or [],
            easy=is_easy(recipe),
            attribution=ATTRIBUTION[recipe.source],
        ))
    return out


@router.get("/suggest", response_model=list[RecipeSuggestion])
def suggest_recipes(
    limit: int = Query(default=5, ge=1, le=20),
    style: str | None = Query(default=None, description="분류 칩 (예: 조림). 없으면 전체"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RecipeSuggestion]:
    """곧 기한이 끝나는 냉장고 음식이 들어가는 요리. 임박 음식이 없으면 빈 목록.

    기록하지 않는 조회용. 앱 화면에는 기록이 남는 POST /recipes/suggest 를 쓴다.
    """
    _check_style(style)
    return _to_responses(db, suggest(db, user, limit, style))


def _shop_key(sort: str):  # noqa: ANN202
    """조금만 사면: count = 살 재료 수 → 가격 모르는 재료 수 → 가격 / price = 가격 모르는 재료 적은 것 먼저 → 가격 → 수.

    price 는 '가격 모르는 재료 수'를 먼저 본다: 아는 값만 더한 합계는 모르는 재료가 많을수록 작아져서
    ('전복내장밥 약 80원 + 가격 모르는 재료 8개') 합계만으로 줄 세우면 싼 요리처럼 보인다.
    """
    def key(r: RecipeSuggestion) -> tuple:
        low = r.missing_price_low if r.missing_price_low is not None else 10**9
        if sort == "price":
            return (r.missing_unpriced, low, len(r.missing), r.name)
        return (len(r.missing), r.missing_unpriced, low, r.name)
    return key


@router.post("/suggest", response_model=RecipeBatch, status_code=status.HTTP_201_CREATED)
def suggest_recipes_logged(
    limit: int = Query(default=5, ge=1, le=20),
    style: str | None = Query(default=None, description="분류 칩 (예: 조림). 없으면 전체"),
    mode: str = Query(default="urgent", description="urgent 임박 재료로 / fridge 냉장고 재료로 / shop 조금만 사면"),
    sort: str = Query(
        default="count",
        description="shop 정렬: count 적게 사는 순 / price 싸게 사는 순. easy 는 모드와 무관하게 쉬운 요리 순",
    ),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecipeBatch:
    """요리 추천 + 카드마다 순위·feature_snapshot 기록. 화면에 그린 뒤 /batches/{id}/shown 을 부른다."""
    _check_style(style)
    if mode not in MODES or sort not in ("count", "price", "easy"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="알 수 없는 추천 방식입니다.")
    # sort=easy 는 suggest_mode 가 이미 조리 단계·재료 적은 순으로 정렬해 준다 (모드 공통).
    found, context = suggest_mode(db, user, mode, style, sort=sort if sort == "easy" else None)
    leftovers = leftover_map(db, user)
    if mode == "shop" and sort != "easy":
        # 가격은 라우트의 가격표로 알 수 있어 후보 전부를 변환한 뒤 정렬
        paired = sorted(zip(_to_responses(db, found, leftovers), found, strict=True),
                        key=lambda p: _shop_key(sort)(p[0]))
        responses = [r for r, _ in paired[:limit]]
        suggestions = [s for _, s in paired[:limit]]
        algorithm = f"{ALGORITHM_BY_MODE[mode]}_{sort}"
    else:
        suggestions = found[:limit]
        responses = _to_responses(db, suggestions, leftovers)
        algorithm = f"{ALGORITHM_BY_MODE[mode]}_easy" if sort == "easy" else ALGORITHM_BY_MODE[mode]
    context = {**context, "mode": mode, "sort": sort if (mode == "shop" or sort == "easy") else None}
    priced = [
        PricedCount(
            priced=sum(1 for m in r.missing if m.price is not None),
            low=r.missing_price_low,
            high=r.missing_price_high,
        )
        for r in responses
    ]
    batch_id, rows = create_batch(db, user, suggestions, priced, style, context, algorithm_version=algorithm)
    db.commit()
    for response, row in zip(responses, rows, strict=True):
        response.recommendation_id = row.id
    return RecipeBatch(batch_id=batch_id, algorithm_version=algorithm, suggestions=responses)


@router.post("/batches/{batch_id}/shown", status_code=status.HTTP_204_NO_CONTENT)
def recipes_shown(
    batch_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """요리 추천 카드가 화면에 실제로 그려졌다 (처음 한 번만 기록)."""
    if mark_shown(db, user, batch_id) == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="추천을 찾을 수 없습니다.")
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/recommendations/{recommendation_id}/events", status_code=status.HTTP_204_NO_CONTENT)
def recipe_event(
    recommendation_id: uuid.UUID,
    body: RecipeEventRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """카드 펼침(EXPANDED) · 유튜브 버튼(YOUTUBE_OPENED) 기록."""
    row = get_own(db, user, recommendation_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="추천을 찾을 수 없습니다.")
    record_event(db, user, row, body.event_type)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/styles", response_model=list[StyleCount])
def styles(
    mode: str | None = Query(default=None, description="없으면 urgent (기존 동작)"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[StyleCount]:
    """분류 칩 목록과 칩마다 지금 만들 수 있는 요리 수 (앱에 보이는 순서)."""
    if mode is not None and mode not in MODES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="알 수 없는 추천 방식입니다.")
    counts = style_counts(db, user) if mode in (None, "urgent") else style_counts_mode(db, user, mode)
    return [StyleCount(style=style, count=count) for style, count in counts.items()]


@router.post("/{recipe_id}/cooked", response_model=CookedResponse, status_code=status.HTTP_201_CREATED)
def cooked(
    recipe_id: uuid.UUID,
    body: CookedRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None),
) -> CookedResponse:
    """'이 요리 했어요': 고른 냉장고 음식을 한 번에 '다 먹음' 으로 기록한다.

    하나라도 실패하면(남의 음식·없는 음식·이미 처리된 음식) 전부 취소한다.
    """
    if db.get(Recipe, recipe_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="레시피를 찾을 수 없습니다.")
    if body.recommendation_id is not None:
        card = get_own(db, user, body.recommendation_id)
        if card is None or card.recipe_id != recipe_id:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                                detail="이 요리에 대한 추천이 아닙니다.")
    from app.schemas.recipes import ItemUseIn, UseOut
    from app.services.idempotency import claim
    from app.services.item_use import apply_use, lock_item

    cl = claim(db, user, idempotency_key, f"cooked:{recipe_id}")  # M1.5: 두 번 누름·재시도 → 한 번만 차감
    if cl.replay is not None:
        return CookedResponse(**{k: v for k, v in cl.replay.items() if k != "replayed"})
    # M1.5: item_ids 만 오면 예전처럼 '모두 씀'. uses 가 오면 재료별 사용량(같은 구매분을 여러 요리에 나눠 쓸 수 있음)
    uses = list(body.uses) + [ItemUseIn(item_id=i, mode="ALL") for i in dict.fromkeys(body.item_ids)]
    first_action = None
    out_uses: list[UseOut] = []
    pending = []
    try:
        # 잠금 순서를 id 순으로 고정해 동시 요청끼리 교착하지 않게 한다
        for u in sorted(uses, key=lambda x: str(x.item_id)):
            item = lock_item(db, user, u.item_id)
            action, use = apply_use(db, user, item, u.mode, u.amount, u.unit, u.from_recipe, recipe_id, body.recommendation_id)
            pending.append((u, item, action, use))
        order = {u.item_id: i for i, u in enumerate(uses)}
        pending.sort(key=lambda x: order[x[0].item_id])
        first_action = min((p[2] for p in pending), key=lambda a: a.seq)
        for u, item, action, use in pending:
            use.cook_ref = str(first_action.id)
            lo_hi = _use_cost(db, item.custom_name, use.amount, use.unit) if use.mode == "AMOUNT" else (None, None)
            out_uses.append(UseOut(item_id=item.id, name=item.custom_name, mode=use.mode, amount=use.amount, unit=use.unit,
                                   remaining=item.quantity_remaining, status=item.status.value, cost_low=lo_hi[0], cost_high=lo_hi[1]))
    except ActionError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    res = CookedResponse(recipe_id=recipe_id, consumed_item_ids=[p[1].id for p in pending if p[3].mode == "ALL"
                                                                 or p[1].status.value == "CONSUMED"],
                         cook_ref=str(first_action.id) if first_action else None, uses=out_uses)
    cl.done(res.model_dump(mode="json"))
    db.commit()
    return res


def _recipe_use(db: Session, u) -> RecipeUse:
    """M1.5: 남은 수량과 레시피 양 초안을 함께 준다(초안은 화면에서 확인해야 저장)."""
    from app.services.item_use import draft_amount, remaining_of
    d = draft_amount(u.item, u.amount)
    return RecipeUse(item_id=u.item.id, name=u.item.custom_name, days_left=u.days_left, urgent=u.urgent, amount=u.amount,
                     remaining=remaining_of(db, u.item), unit=u.item.quantity_unit, draft_amount=d[0] if d else None)


def _use_cost(db: Session, name: str, amount, unit) -> tuple[int | None, int | None]:
    """쓴 양만큼 가격(참가격 범위, 추정). 기존 '이 요리에 쓰는 만큼' 계산(use_fraction)을 그대로 쓴다. 모르면 (None, None)."""
    from app.services.ingredients import normalize
    key = price_key(normalize(name))
    row = db.scalar(sa.select(IngredientPrice).where(IngredientPrice.key == key)) if key else None
    if row is None or amount is None or not unit:
        return None, None
    amt = f"{amount.normalize():f}{'개' if unit in ('개', '알') else unit}"
    frac = use_fraction(normalize(name), row.unit, amt)
    if frac is None:
        return None, None
    return math.ceil(row.price_low * frac[0] / 10) * 10, math.ceil(row.price_high * frac[1] / 10) * 10


# ───────────────────────── QA-01: 조리 기록 되돌리기(후속 기록이 없을 때만) ─────────────────────────

@router.post("/cooks/{cook_ref}/undo")
def undo_cook(cook_ref: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """'이 요리 했어요' 한 번을 통째로 되돌린다. 재료마다 기존 undo_action(10분·가장 최근 기록만·사용량 기록 삭제·남은 수량 복원)을
    한 트랜잭션에서 적용하고, 하나라도 안 되면 전부 취소한다.
    이미 먹은 기록·남은 음식·조리도구 접촉 기록이 이 조리에 붙어 있으면 자동으로 지우지 않고 거절한다(기록을 조용히 바꾸지 않음)."""
    from datetime import UTC, datetime as _dt

    from app.models import CookContact, CookTime, ItemUse, Leftover, MealFact
    from app.services.actions import ActionError, undo_action
    from app.services.item_use import lock_item

    uses = list(db.scalars(sa.select(ItemUse).where(ItemUse.user_id == user.id, ItemUse.cook_ref == cook_ref)))
    if not uses:
        raise HTTPException(status_code=404, detail="되돌릴 조리 기록을 찾을 수 없어요(이미 되돌렸을 수 있어요).")
    follow = []
    if db.scalar(sa.select(sa.func.count()).select_from(MealFact).where(
            MealFact.user_id == user.id, MealFact.record_kind == "cook", MealFact.record_ref == cook_ref, MealFact.superseded_at.is_(None))):
        follow.append("먹은 기록")
    if db.scalar(sa.select(sa.func.count()).select_from(Leftover).where(Leftover.user_id == user.id, Leftover.cook_ref == cook_ref)):
        follow.append("남은 음식")
    if db.scalar(sa.select(sa.func.count()).select_from(CookContact).where(
            CookContact.user_id == user.id, sa.or_(CookContact.source_cook_ref == cook_ref, CookContact.target_cook_ref == cook_ref))):
        follow.append("조리도구 기록")
    if follow:
        raise HTTPException(status_code=409, detail=f"이 요리에 {'·'.join(follow)}이 이미 있어 통째로 되돌리지 않아요. "
                                                    "'먹은 것' 화면에서 그 기록을 고치거나, 냉장고에서 재료 남은 양을 고쳐 주세요.")
    now = _dt.now(UTC)
    restored = []
    try:
        for use in sorted(uses, key=lambda u: str(u.inventory_item_id)):  # 잠금 순서 고정(교착 방지)
            item = lock_item(db, user, use.inventory_item_id)
            undo_action(db, item, use.user_action_id, now)
            restored.append({"item_id": str(item.id), "name": item.custom_name,
                             "remaining": None if item.quantity_remaining is None else float(item.quantity_remaining), "unit": item.quantity_unit})
    except ActionError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=f"되돌리지 못했어요: {exc.detail}") from None
    db.execute(sa.update(CookTime).where(CookTime.user_id == user.id, CookTime.cook_ref == cook_ref, CookTime.superseded_at.is_(None))
               .values(superseded_at=now))
    db.commit()
    return {"cook_ref": cook_ref, "restored": restored}
