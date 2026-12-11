import json
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StrictBool, StrictInt, StringConstraints, model_validator


from ..config import ROOT


def shared(name: str):
    return json.loads((ROOT / "shared" / name).read_text(encoding="utf-8"))


questions = shared("questions.json")
education_options = {key for group in questions["education"].values() for key in group}
city_names = {city["code"]: city["name"] for city in shared("cities.json")["cities"]}
specialty_codes = {specialty["code"] for specialty in shared("spo_specialties.json")["specialties"]}
goal_groups = {goal["id"]: goal["group"] for goal in questions["goals"]}
direction_ids = {option["id"] for group in questions["directions"] for option in group["options"]}
skills = {skill["id"]: skill for skill in questions["skills"]}
# The exam decides which mathematics papers exist.
exam_subjects = {
    "oge": set(questions["exam_subjects"]) - {"math_profile", "math_base"},
    "ege": set(questions["exam_subjects"]) - {"math"},
}


def unique(values: list) -> bool:
    return len(set(values)) == len(values)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExamResult(StrictModel):
    """A passed exam. Mock exams and plans are not stored."""

    exam_type: Literal["oge", "ege"]
    subject: str
    score: Annotated[StrictInt, Field(ge=0, le=100)]

    @model_validator(mode="after")
    def check_subject(self):
        if self.subject not in exam_subjects[self.exam_type]:
            raise ValueError("Выбери предмет экзамена из списка.")
        return self


def check_exams(exams: list[ExamResult]) -> None:
    if not unique([(exam.exam_type, exam.subject) for exam in exams]):
        raise ValueError("Один и тот же экзамен указан дважды.")


SelfAssessment = Annotated[StrictInt, Field(ge=0, le=2)]


class RoutePreferences(StrictModel):
    """The short questionnaire. Skills and exams are filled later in the profile."""

    education: str
    spo_specialty_code: str | None = None
    city_code: str
    city_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)] | None = None
    format: Literal["online", "offline", "any"]
    relocation: StrictBool
    paid_ok: StrictBool
    weekly_time: Literal["0-2", "3-5", "6-10", "10+"]
    # An empty list of goals or directions means "not decided yet".
    goals: Annotated[list[str], Field(max_length=2)]
    deadline: Literal["summer", "school_year", "1-2_years", "none"] | None = None
    directions: Annotated[list[str], Field(max_length=5)]

    @model_validator(mode="after")
    def check_answers(self):
        if self.education not in education_options:
            raise ValueError("Выбери класс или курс СПО.")
        student = self.education.startswith("spo_")
        if student and self.spo_specialty_code not in specialty_codes:
            raise ValueError("Выбери специальность в колледже.")
        if not student and self.spo_specialty_code is not None:
            raise ValueError("Специальность указывается только для студентов СПО.")

        if self.city_code not in city_names:
            raise ValueError("Выбери город из списка.")
        if self.city_code != "other":
            self.city_name = city_names[self.city_code]
        elif self.city_name is None:
            raise ValueError("Укажи название города.")

        groups = [goal_groups.get(goal) for goal in self.goals]
        if None in groups or not unique(groups):
            raise ValueError("Выбери не больше одной цели про учёбу и одной про работу.")
        if student and "admission_college" in self.goals:
            raise ValueError("Поступление в колледж доступно только школьникам.")
        if bool(self.goals) != (self.deadline is not None):
            raise ValueError("Укажи срок, если выбрал цель." if self.goals else "Срок указывается только вместе с целью.")

        if not unique(self.directions) or set(self.directions) - direction_ids:
            raise ValueError("Выбери до пяти направлений из списка.")
        return self


class Questionnaire(RoutePreferences):
    age_group: Literal["under_18", "adult"]
    consent_processing: Literal[True]
    consent_parent: StrictBool = False

    @model_validator(mode="after")
    def check_parent(self):
        if self.age_group == "under_18" and not self.consent_parent:
            raise ValueError("Нужно согласие родителя или законного представителя.")
        if self.age_group == "adult" and self.consent_parent:
            raise ValueError("Подтверждение родителя предусмотрено для несовершеннолетних.")
        return self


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
    routes: Annotated[list[Route], Field(min_length=2, max_length=4)]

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
