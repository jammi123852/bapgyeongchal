"""모델 패키지.

alembic autogenerate 와 metadata 등록을 위해 모든 모델을 여기서 import 한다.
"""

from app.models.cook_contact import CookContact
from app.models.ingredient_price import IngredientPrice
from app.models.item_use import CookTime, ItemUse
from app.models.leftover import Leftover, LeftoverEvent
from app.models.meal_check import MealCheck, RequestKey
from app.models.meal_fact import MealFact
from app.models.meal_log import MealLog
from app.models.inventory_item import InventoryItem
from app.models.inventory_item_event import InventoryItemEvent
from app.models.product import Product
from app.models.recall import RecallFetch, RecallNotice
from app.models.recipe import Recipe
from app.models.recipe_recommendation import RecipeRecommendation, RecipeRecommendationEvent
from app.models.recommendation import Recommendation
from app.models.recovery_code_attempt import RecoveryCodeAttempt
from app.models.shared_meal import (SharedMeal, SharedMealGuestLink, SharedMealGuestResponse, SharedMealIntake, SharedMealInvite,
                                    SharedMealItem, SharedMealMember)
from app.models.share import ChatMessage, ChatRoom, SharePost, SharePostLike, ShareReview
from app.models.storage_event import MechanismAnswer, StorageEvent, StorageHotAnswer
from app.models.symptom_log import SymptomLog
from app.models.symptom_observation import SymptomObservation
from app.models.user import User
from app.models.user_action import UserAction

__all__ = [
    "SymptomObservation",
    "ChatMessage",
    "ChatRoom",
    "CookContact",
    "SharePost",
    "SharedMeal",
    "SharedMealIntake",
    "SharedMealInvite",
    "SharedMealItem",
    "SharedMealMember",
    "SharedMealGuestLink",
    "SharedMealGuestResponse",
    "SharePostLike",
    "ShareReview",
    "CookTime",
    "IngredientPrice",
    "ItemUse",
    "InventoryItem",
    "InventoryItemEvent",
    "Leftover",
    "LeftoverEvent",
    "MealCheck",
    "MealFact",
    "RequestKey",
    "MealLog",
    "Product",
    "RecallFetch",
    "RecallNotice",
    "Recipe",
    "RecipeRecommendation",
    "RecipeRecommendationEvent",
    "Recommendation",
    "RecoveryCodeAttempt",
    "SymptomLog",
    "StorageEvent",
    "MechanismAnswer",
    "StorageHotAnswer",
    "User",
    "UserAction",
]
