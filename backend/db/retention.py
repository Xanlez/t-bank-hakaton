"""Retention rules for short-lived records in the application database."""

from time import time

from sqlalchemy import Connection, delete, func, text

from ..config import AUTH_WINDOW_SECONDS
from .models.accounts import AuthAttempt, LoginSession
from .models.ege import EgeLookupCache
from .models.onboarding import TemporaryOnboarding


def purge_expired_records(connection: Connection) -> None:
    connection.execute(delete(TemporaryOnboarding).where(
        TemporaryOnboarding.expires_at <= func.clock_timestamp()
    ))
    connection.execute(delete(LoginSession).where(LoginSession.expires_at <= func.now()))
    connection.execute(delete(EgeLookupCache).where(
        EgeLookupCache.expires_at < func.now() - text("interval '30 days'")
    ))
    current_window = int(time()) // AUTH_WINDOW_SECONDS
    connection.execute(delete(AuthAttempt).where(AuthAttempt.window_start < current_window))
