from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


OksoCode = Annotated[
    str,
    StringConstraints(strip_whitespace=True, pattern=r"^\d{1,2}\.\d{2}\.\d{2}\.\d{2}$"),
]


class EgeSubjectScore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Annotated[int, Field(ge=1, le=10_000, strict=True)]
    score: Annotated[int, Field(ge=0, le=100, strict=True)]


class EgeSelectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subjects: Annotated[list[EgeSubjectScore], Field(min_length=1, max_length=16)]
    points_type: Literal["min", "passing"] = "min"

    @model_validator(mode="after")
    def subjects_are_unique(self):
        ids = [item.id for item in self.subjects]
        if len(ids) != len(set(ids)):
            raise ValueError("Предметы не должны повторяться.")
        return self


class EgeSpecialtyRequest(EgeSelectionRequest):
    okso_code: OksoCode
    education_level: Annotated[int, Field(ge=1, le=10, strict=True)]
