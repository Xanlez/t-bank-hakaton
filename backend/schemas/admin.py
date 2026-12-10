from datetime import datetime
from uuid import UUID
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints


CatalogKind = Literal["vuz", "spo"]
ImportStatus = Literal["queued", "running", "succeeded", "warning", "failed", "interrupted"]
CatalogSource = Literal["gosuslugi", "manual"]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
CampaignYear = Annotated[int, Field(ge=2000, le=2100, strict=True)]


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_year: CampaignYear | None = None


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


class OrganizationResult(BaseModel):
    id: str
    name: str | None
    city: str | None
    region: str | None
    website: str | None
    source: CatalogSource


class CatalogPage(BaseModel):
    items: list[OrganizationResult]
    has_next: bool
    campaign_year: int | None = None


class ImportResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: ImportStatus
    campaign_year: int | None
    progress_percent: int | None
    requested_by: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    log: str | None


class ImportHistory(BaseModel):
    jobs: list[ImportResult]
