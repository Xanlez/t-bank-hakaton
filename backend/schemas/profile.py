from typing import Annotated, Literal

from pydantic import Field, HttpUrl, StrictInt, StringConstraints, model_validator

from .routes import ExamResult, SelfAssessment, StrictModel, check_exams, questions, skills, unique


LINK_HOSTS = {
    "link_github": ("GitHub", "github.com"),
    "link_codeforces": ("Codeforces", "codeforces.com"),
    "link_stepik": ("Stepik", "stepik.org"),
    "link_portfolio": ("Портфолио", None),
}
Link = Annotated[HttpUrl, Field(max_length=300)]


def short_text(maximum: int, minimum: int = 1):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=minimum, max_length=maximum)]


class AchievementInput(StrictModel):
    type: Literal["olympiad", "course", "certificate", "hackathon", "other"]
    title: short_text(120, 2)
    year: Annotated[StrictInt, Field(ge=2010, le=2100)] | None = None
    result: short_text(120) | None = None
    url: Link | None = None
    level: Literal["school", "municipal", "regional", "national", "international"] | None = None
    award: Literal["participant", "prize", "winner"] | None = None
    skills: Annotated[list[str], Field(max_length=3)] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_achievement(self):
        if self.type not in {"olympiad", "hackathon"} and (self.level or self.award):
            raise ValueError("Уровень и результат участия указываются только для олимпиад и хакатонов.")
        if not unique(self.skills) or set(self.skills) - skills.keys():
            raise ValueError("Выбери до трёх навыков из списка.")
        return self


class ProfileUpdate(StrictModel):
    """The whole editable profile. The list of fields is closed: no names, documents or health data (see security.md)."""

    display_name: short_text(40) | None = None
    school_profile: str | None = None
    target_institutions: Annotated[list[short_text(120, 2)], Field(max_length=5)] = Field(default_factory=list)
    programming_languages: list[str] = Field(default_factory=list)
    link_github: Link | None = None
    link_codeforces: Link | None = None
    link_stepik: Link | None = None
    link_portfolio: Link | None = None
    # Self-assessment of the base skills; None means "not answered yet".
    skill_math: SelfAssessment | None = None
    skill_algorithms: SelfAssessment | None = None
    skill_programming: SelfAssessment | None = None
    skill_english: SelfAssessment | None = None
    direction_skills: dict[str, SelfAssessment] = Field(default_factory=dict)
    achievements: Annotated[list[AchievementInput], Field(max_length=30)] = Field(default_factory=list)
    exams: Annotated[list[ExamResult], Field(max_length=15)] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_profile(self):
        if self.school_profile is not None and self.school_profile not in questions["school_profiles"]:
            raise ValueError("Выбери профиль класса из списка.")
        if not unique(self.programming_languages) or set(self.programming_languages) - questions["programming_languages"].keys():
            raise ValueError("Выбери языки программирования из списка.")
        for name, (title, host) in LINK_HOSTS.items():
            url = getattr(self, name)
            if url is not None and (url.scheme != "https" or (host and url.host not in {host, "www." + host})):
                raise ValueError(f"Проверь ссылку «{title}»: нужен адрес вида https://{host or 'example.ru'}/…")
        if any(skills.get(skill, {}).get("layer") != "direction" for skill in self.direction_skills):
            raise ValueError("Оценить можно только навыки направлений.")
        check_exams(self.exams)
        return self
