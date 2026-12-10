from __future__ import annotations

import os
from pathlib import Path

from ...config import ROOT
from ...db.models.gosuslugi import SPO_SCHEMA as SPO_DB_SCHEMA
from ...db.models.gosuslugi import VUZ_SCHEMA as DB_SCHEMA

try:
    from dotenv import load_dotenv
except ModuleNotFoundError:
    def load_dotenv(path: Path) -> None:
        if not path.is_file():
            return
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key.startswith("export "):
                key = key[len("export "):].strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if key and key not in os.environ:
                os.environ[key] = value

    load_dotenv(ROOT / ".env")
else:
    load_dotenv(ROOT / ".env")


ADVISORY_LOCK_KEY = 84730222

SPO_ADVISORY_LOCK_KEY = 84730223

DATA_DIR = Path(os.environ.get("PARSER_DATA_DIR", ROOT / ".parser-data")) / "vuznavigator"
DEFAULT_JSON = DATA_DIR / "universities.json"

API_HOST = "https://www.gosuslugi.ru"
LIST_PATH = "/api/vuz-navigator/public/v1/{year}/find-organizations"
CARD_PATH = "/api/vuz-navigator/public/v1/{year}/organization/{org_id}"
CARD_URL = "https://www.gosuslugi.ru/vuznavigator/universities/{org_id}"

# Образовательные программы (специальности) с местами и ценами.
PROGRAMS_PATH = "/api/vuz-navigator/public/v1/{year}/educational-programs/items"
# Календарь приёма: сроки этапов зачисления.
ADMISSION_EVENTS_PATH = "/api/vuz-navigator/public/v1/{year}/admission_events"
# Ссылки карточки вуза: правила приёма, олимпиады, достижения, VK.
USEFUL_LINKS_PATH = "/api/vuz-navigator/public/v1/{year}/organization-useful-links/{org_id}"

# Тело POST для educational-programs/items: пустые фильтры + orgId.
PROGRAM_FILTER = {
    "educationLevelsIds": [],
    "oksoCodes": [],
    "educationFormsIds": [],
    "subjectsEgeIds": [],
}

PROGRAM_PAGE_SIZE = 500
ADMISSION_EVENT_PAGE_SIZE = 500

# Ключи organization-useful-links, которые не являются ссылками.
USEFUL_LINKS_SKIP = {"organizationId", "id"}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Referer": "https://www.gosuslugi.ru/vuznavigator/universities",
    "Accept-Language": "ru",
}

FILTERS = {
    "educationLevels": [],
    "cityNames": [],
    "oksoCodes": [],
    "withoutAEE": False,
    "withoutPortfolio": False,
    "withoutMedicalExamination": False,
    "onlyForSpo": False,
    "onlyForVo": False,
    "forForeigners": False,
    "onlyCitizensRf": False,
    "withoutPreviewTours": False,
}

FLAGS = [
    "hostel",
    "militaryDepartment",
    "internship",
    "scientificLaboratory",
    "specialScholarships",
    "partnerProjects",
    "haveNecessaryEquipment",
    "havePracticEmpliyers",
    "haveAdditionalQualifications",
    "haveFinancialSocialSupport",
    "haveClubAssociation",
]

LEVEL_ORDER = [
    "Среднее профессиональное",
    "Базовое высшее образование",
    "Специализированное высшее образование",
    "Бакалавриат",
    "Специалитет",
    "Магистратура",
    "Аспирантура",
    "Ординатура",
    "Ассистентура-стажировка",
]

SPO_ORGS_PATH = "/api/spo-navigator/public/v1/spoOrganizations"
SPO_SPECS_PATH = "/api/spo-navigator/public/v2/spoSpecialties"

SPO_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Referer": "https://www.gosuslugi.ru/sponavigator/organizations",
    "Accept-Language": "ru",
}

SPO_ORG_FIELDS = [
    "id", "oktmo", "okpo", "shortTitle", "fullTitle", "city", "address", "addressNormalized",
    "phone", "hostelProvided", "hasBudgetPlaces", "regionTitle", "visuallyImpaired",
    "blindAccessible", "hearingAccessible", "speechAccessible", "mobilityAccessible",
]

SPO_SPEC_FIELDS = [
    "id", "okpo", "specialtyId", "specialtyCode", "specialtyName", "educationLevelCode",
    "numberPlaces", "formEducationCode", "formPaymentCode", "termStudy", "entranceTest",
    "medicalCertificate", "hasTargetEducation", "eduOrgOktmo", "eduOrgOgrn", "eduOrgShortTitle",
    "eduOrgFullTitle", "eduOrgCity", "eduOrgHostelProvided", "eduOrgFilial", "hasMeasure",
    "subjectNames", "eduRegionTitle", "levelId", "eduOrgPhone", "professionalitet",
    "passingScore", "availabilityOfAccreditation", "inDemand", "levelBudgetCode",
    "qualificationNames", "costOfStudy", "eduHostelCapacity", "oksoId",
]

SPO_FORMS_EDUCATION = {
    1: "очная",
    2: "заочная",
    3: "очно-заочная",
}

SPO_FORMS_PAYMENT = {
    1: "бюджет",
    2: "платно",
}

SPO_ADMISSION_BASES = {
    1: "после 9 класса",
    2: "после 11 класса",
    3: "после СПО",
}

SPO_EDUCATION_LEVELS = {
    1: "профессия (ППКРС)",
    2: "специальность (ППССЗ)",
    3: "укрупнённая группа (код 3)",
}

SPO_BUDGET_LEVELS = {
    0: "платно",
    1: "федеральный бюджет",
    2: "бюджет субъекта РФ",
    3: "местный бюджет",
}

SPO_ORGANIZATION_UPDATE_COLUMNS = [
    "gos_id",
    "oktmo",
    "short_title",
    "full_title",
    "city_id",
    "region_id",
    "phone",
    "address",
    "address_normalized",
    "hostel_provided",
    "has_budget_places",
    "visually_impaired",
    "blind_accessible",
    "hearing_accessible",
    "speech_accessible",
    "mobility_accessible",
]
