from typing import Annotated, Literal
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.security import normalize_allergens


Diet = Literal["veg", "nonveg", "jain", "eggetarian"]


class ProfileInput(BaseModel):
    diet: Diet = "veg"
    allergens: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(default_factory=list, max_length=30)
    city: str = Field(min_length=1, max_length=100)
    budget: int = Field(default=500, ge=1, le=100000)

    @field_validator("city")
    @classmethod
    def clean_city(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("City must not be blank")
        return value

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value):
            raise ValueError("Allergen names must not be blank")
        return normalize_allergens(value)


class RegisterInput(ProfileInput):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=10, max_length=128)


class LoginInput(BaseModel):
    email: str
    password: str


class AddressInput(BaseModel):
    label: str = Field(default="Home", max_length=60)
    line: str = Field(min_length=3, max_length=400)
    city: str = Field(min_length=1, max_length=100)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    is_default: bool = False

    @model_validator(mode="after")
    def coordinate_pair(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Latitude and longitude must be supplied together")
        return self


class SearchInput(BaseModel):
    city: str | None = None
    cuisine: str | None = None
    vegetarian: bool = False
    max_price: int | None = Field(default=None, ge=1, le=100000)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    max_eta: int | None = Field(default=None, ge=1, le=240)
    query: str | None = Field(default=None, max_length=120)
    limit: int = Field(default=20, ge=1, le=50)


class AddCartInput(BaseModel):
    dish_id: str = Field(pattern=r"^D\d{4}$")
    quantity: int = Field(default=1, ge=1, le=99)
    replace_quantity: bool = False


class PreviewInput(BaseModel):
    address_id: int | None = None
    user_reconfirmed_over_2000: bool = False
    reconfirmation_id: str | None = Field(default=None, min_length=20, max_length=200)


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=6000)


class AgentToolContext(BaseModel):
    name: Literal[
        "search_restaurants", "get_menu", "add_to_cart", "view_cart",
        "preview_order", "place_order", "track_order", "cancel_order",
    ]
    arguments: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    error: str | None = Field(default=None, max_length=1000)


class ChatInput(BaseModel):
    message: str = Field(min_length=1, max_length=6000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=16)
    tool_context: list[AgentToolContext] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def limit_tool_context_size(self):
        size = len(json.dumps([call.model_dump() for call in self.tool_context], default=str))
        if size > 60000:
            raise ValueError("Recent tool context must be at most 60,000 characters")
        return self


class PlaceOrderInput(BaseModel):
    confirmation_id: str = Field(min_length=20, max_length=200)


class MCPToolError(BaseModel):
    error: str


class OutputModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)
