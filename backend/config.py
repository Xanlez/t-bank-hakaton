import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "frontend/dist"
SESSION_SECONDS = 7 * 24 * 60 * 60
AUTH_WINDOW_SECONDS = 600
COOKIE_NAME = "marshrut_session"
SECURE_COOKIE = os.environ.get("SESSION_COOKIE_SECURE", "true").lower() != "false"
CONSENT_VERSION = "prototype-v1"
