from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, HttpUrl, StringConstraints


CatalogKind = Literal["vuz", "spo"]
CatalogSource = Literal["gosuslugi", "manual"]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]


class RoleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=254)]
    role: Literal["user", "admin"]


class OrganizationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Label
    city: Label
    region: Label
    website: HttpUrl | None = None
