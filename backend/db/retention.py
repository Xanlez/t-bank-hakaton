"""Retention rules for short-lived records in the application database."""

from time import time

from sqlalchemy import Connection, delete, func

from ..config import AUTH_WINDOW_SECONDS
from .models.accounts import AuthAttempt, LoginSession
from .models.onboarding import TemporaryOnboarding


def purge_expired_records(connection: Connection) -> None:
    connection.execute(delete(TemporaryOnboarding).where(
        TemporaryOnboarding.expires_at <= func.clock_timestamp()
    ))
    connection.execute(delete(LoginSession).where(LoginSession.expires_at <= func.now()))
    current_window = int(time()) // AUTH_WINDOW_SECONDS
    connection.execute(delete(AuthAttempt).where(AuthAttempt.window_start < current_window))
