import json
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StrictBool, StrictInt, StringConstraints, model_validator


from ..config import ROOT


questions = json.loads((ROOT / "shared/questions.json").read_text(encoding="utf-8"))
education_options = {key for group in questions["education"].values() for key in group}
interest_options = {pair["id"]: {option["id"] for option in pair["options"]} for pair in questions["interests"]}
target_ids = {option["id"] for option in questions["targets"]}


class Restrictions(BaseModel):
    online: StrictBool
    relocation: StrictBool
    budget: Annotated[StrictInt, Field(ge=0, le=10_000_000)]
    weekly_time: Literal["1-2", "3-5", "6+"] | None = None


class Goal(BaseModel):
    mode: Literal["known"]
    targets: Annotated[list[str], Field(max_length=4)] = Field(default_factory=list)
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)] | None = None
    deadline: date | None = None

    @model_validator(mode="after")
    def check_targets(self):
        if (not self.targets and not self.text) or len(set(self.targets)) != len(self.targets) or set(self.targets) - target_ids:
            raise ValueError("Укажи направления, которые хочешь сравнить.")
        return self


class Exploration(BaseModel):
    mode: Literal["explore"]
    interests: dict[str, str]

    @model_validator(mode="after")
    def check_choices(self):
        if self.interests.keys() != interest_options.keys() or any(
            answer not in interest_options[key] for key, answer in self.interests.items()
        ):
            raise ValueError("Выбери по одной карточке в каждой паре.")
        return self


class Consent(BaseModel):
    age: Literal["minor", "adult"]
    processing: Literal[True]
    parent: StrictBool = False

    @model_validator(mode="after")
    def check_parent(self):
        if self.age == "minor" and not self.parent:
            raise ValueError("Нужно согласие родителя или законного представителя.")
        if self.age == "adult" and self.parent:
            raise ValueError("Подтверждение родителя предусмотрено для несовершеннолетних.")
        return self


class RoutePreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    education: str
    city: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    restrictions: Restrictions
    preparation: Literal["start", "basics", "experience"] | None = None
    direction: Annotated[Goal | Exploration, Field(discriminator="mode")]

    @model_validator(mode="after")
    def check_education(self):
        if self.education not in education_options:
            raise ValueError("Выбери класс или курс СПО.")
        return self


class Questionnaire(RoutePreferences):
    consent: Consent


RouteId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]


class RouteStep(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=100)]
    description: Annotated[str, Field(min_length=1, max_length=500)]


class RouteSource(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=120)]
    url: HttpUrl


class Route(BaseModel):
    id: RouteId
    title: Annotated[str, Field(min_length=1, max_length=100)]
    summary: Annotated[str, Field(min_length=1, max_length=350)]
    steps: Annotated[list[RouteStep], Field(min_length=1, max_length=12)]
    format: Annotated[str, Field(max_length=120)] | None = None
    workload: Annotated[str, Field(max_length=120)] | None = None
    cost: Annotated[str, Field(max_length=120)] | None = None
    tradeoff: Annotated[str, Field(max_length=200)] | None = None
    sources: Annotated[list[RouteSource], Field(max_length=5)] = Field(default_factory=list)


class GenerationResult(BaseModel):
    routes: Annotated[list[Route], Field(min_length=4, max_length=4)]

    @model_validator(mode="after")
    def check_unique_routes(self):
        if len({route.id for route in self.routes}) != len(self.routes):
            raise ValueError("Маршруты должны иметь разные идентификаторы.")
        return self


RouteProgress = Annotated[dict[RouteId, Annotated[list[StrictInt], Field(max_length=12)]], Field(max_length=4)]


class OnboardingSelection(BaseModel):
    onboarding_id: UUID | None = None
    progress_by_route: Annotated[RouteProgress, Field(min_length=1, max_length=1)]


class SavedPlan(GenerationResult):
    progress_by_route: RouteProgress

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_plan(cls, value):
        if isinstance(value, dict) and "progress_by_route" not in value and isinstance(value.get("selected_route_id"), str):
            return {**value, "progress_by_route": {value["selected_route_id"]: value.get("completed_steps", [])}}
        return value

    @model_validator(mode="after")
    def check_selection(self):
        steps_by_route = {route.id: route.steps for route in self.routes}
        for route_id, completed in self.progress_by_route.items():
            if route_id not in steps_by_route:
                raise ValueError("Добавь маршруты из предложенных вариантов.")
            if len(set(completed)) != len(completed) or any(
                not 0 <= step < len(steps_by_route[route_id]) for step in completed
            ):
                raise ValueError("Проверь отметки о выполнении шагов.")
        return self
