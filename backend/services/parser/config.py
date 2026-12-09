import os
from pathlib import Path

from ...config import ROOT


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
