from typing import Annotated

from pydantic import BaseModel, EmailStr, Field

from .routes import OnboardingSelection


class Credentials(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=128)]
    onboarding: OnboardingSelection | None = None
