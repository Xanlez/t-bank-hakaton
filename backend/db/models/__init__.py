"""Application ORM mappings. Importing the package registers all application tables."""

from .accounts import Account, AuthAttempt, LoginSession
from .base import Base
from .catalog import CatalogImport, ManualOrganization
from .ege import EgeLookupCache
from .onboarding import Onboarding, TemporaryOnboarding, UserOnboarding
from .profile import Achievement, Exam, ProfileDetails, SkillNode, SkillTestResult

__all__ = [
    "Account", "Achievement", "AuthAttempt", "Base", "CatalogImport", "EgeLookupCache", "Exam",
    "LoginSession", "ManualOrganization", "Onboarding", "ProfileDetails", "SkillNode",
    "SkillTestResult", "TemporaryOnboarding", "UserOnboarding",
]
