import os
from pathlib import Path

from dotenv import load_dotenv

from ...config import ROOT


load_dotenv(ROOT / ".env")

HADES_MODEL = os.getenv("HADES_MODEL") or "Hades-5.0.0"
HADES_MODE = os.getenv("HADES_MODE") or "auto"
HADES_PROXY_URL = os.getenv("HADES_PROXY_URL") or None
HADES_WEB_CHAT_URL = os.getenv("HADES_WEB_CHAT_URL") or None
MODEL_ENDPOINT_NAMES = {"Hades-5.0.0": "HADES_500_URL", "Hades-5.1.0": "HADES_510_URL"}
MODEL_BACKENDS = {model: os.getenv(name) or None for model, name in MODEL_ENDPOINT_NAMES.items()}

SNAPSHOT_DIR = Path(__file__).resolve().parent / "data"
DATA_DIR = Path(os.environ.get("PARSER_DATA_DIR", ROOT / ".parser-data"))
KB_DIR = DATA_DIR / "knowledge_base"
REQUIRED_FILES = {
    "msu": ("admission_info.json", "programs_bachelor.json", "programs_master.json", "passing_scores.json"),
    "spbu": ("admission_info.json", "programs_bachelor.json", "programs_master.json"),
}


def stored_source_dir(slug: str) -> Path:
    path = DATA_DIR / slug
    if all((path / name).is_file() for name in REQUIRED_FILES[slug]):
        return path
    return SNAPSHOT_DIR / slug
