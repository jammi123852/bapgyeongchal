"""모델 패키지.

alembic autogenerate 와 metadata 등록을 위해 모든 모델을 여기서 import 한다.
"""

from app.models.ingredient_price import IngredientPrice
from app.models.meal_log import MealLog
from app.models.inventory_item import InventoryItem
from app.models.inventory_item_event import InventoryItemEvent
from app.models.product import Product
from app.models.recipe import Recipe
from app.models.recipe_recommendation import RecipeRecommendation, RecipeRecommendationEvent
from app.models.recommendation import Recommendation
from app.models.recovery_code_attempt import RecoveryCodeAttempt
from app.models.share import ChatMessage, ChatRoom, SharePost, SharePostLike, ShareReview
from app.models.symptom_log import SymptomLog
from app.models.user import User
from app.models.user_action import UserAction

__all__ = [
    "ChatMessage",
    "ChatRoom",
    "SharePost",
    "SharePostLike",
    "ShareReview",
    "IngredientPrice",
    "InventoryItem",
    "InventoryItemEvent",
    "MealLog",
    "Product",
    "Recipe",
    "RecipeRecommendation",
    "RecipeRecommendationEvent",
    "Recommendation",
    "RecoveryCodeAttempt",
    "SymptomLog",
    "User",
    "UserAction",
]
