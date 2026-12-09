#!/usr/bin/env python3
"""Scraper for Saint Petersburg State University (SPbU) admission and programs data."""

import io
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urljoin

import pdfplumber
import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader

from .config import DATA_DIR

SESSION = requests.Session()


def clean_text(s: str | None) -> str:
    if not s:
        return ""
    return re.sub(r"\s+", " ", s).strip()


def norm_name(s: str) -> str:
    s = clean_text(s).lower().replace("ё", "е")
    s = re.sub(r"[^a-zа-я0-9]+", " ", s)
    return s.strip()


def fetch_soup(url: str) -> BeautifulSoup:
    resp = SESSION.get(url, timeout=30)
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "lxml")


def download_and_extract_pdf_text(url: str, out_name: str, pdf_text_dir: Path) -> tuple[bytes, str]:
    resp = SESSION.get(url, timeout=60)
    resp.raise_for_status()
    reader = PdfReader(io.BytesIO(resp.content))
    pages = []
    for i, page in enumerate(reader.pages, 1):
        txt = page.extract_text() or ""
        pages.append(f"--- Page {i} ---\n{txt}")
    full_text = "\n\n".join(pages)
    (pdf_text_dir / out_name).write_text(full_text, encoding="utf-8")
    return resp.content, full_text


def parse_cost_pdf(pdf_bytes: bytes) -> dict[str, dict]:
    costs = {}
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for row in table:
                    cells = [clean_text(c) if isinstance(c, str) else "" for c in row]
                    if len(cells) < 7:
                        continue
                    cipher = cells[0]
                    if not re.match(r"^[A-ZА-Я]{2}\.\d+\.\d{4}$", cipher):
                        continue
                    code = cells[1]
                    direction = cells[2]
                    level = cells[3]
                    prog_name = cells[4]
                    form = cells[5]
                    cost_rf = cells[6]
                    cost_foreign = cells[7] if len(cells) > 7 else ""
                    costs[norm_name(prog_name)] = {
                        "cipher": cipher,
                        "code": code,
                        "direction": direction,
                        "level": level,
                        "program_name": prog_name,
                        "form": form,
                        "tuition_rf_rub": cost_rf,
                        "tuition_foreign_rub": cost_foreign,
                    }
    return costs


def parse_bak_prog_vi_pdf(pdf_bytes: bytes) -> list[dict]:
    programs = []
    current_group = None
    current_prog = None

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for row in table:
                    cells = [clean_text(c) if isinstance(c, str) else "" for c in row]
                    if not any(cells):
                        continue
                    c0 = cells[0]
                    if "Наименование направления" in c0:
                        continue
                    # Group header
                    if c0 and not any(cells[1:]):
                        current_group = c0
                        continue

                    # New program row if c0 or c1 is populated
                    if c0 or cells[1]:
                        code_m = re.match(r"^(\d{2}\.\d{2}\.\d{2})\s+(.+)$", c0)
                        code = code_m.group(1) if code_m else None
                        direction = code_m.group(2) if code_m else c0
                        budget = int(cells[3]) if cells[3].isdigit() else (cells[3] or None)
                        paid = int(cells[4]) if cells[4].isdigit() else (cells[4] or None)

                        current_prog = {
                            "university": "СПбГУ",
                            "group": current_group,
                            "code": code,
                            "direction": direction,
                            "program_name": cells[1],
                            "study_form": cells[2],
                            "budget_seats": budget,
                            "paid_seats": paid,
                            "exams": [],
                        }
                        programs.append(current_prog)

                    if current_prog and len(cells) >= 12 and cells[6]:
                        current_prog["exams"].append({
                            "priority": cells[5] or None,
                            "subject": cells[6],
                            "format": cells[7] or None,
                            "min_score_budget": cells[8] or None,
                            "min_score_paid": cells[9] or None,
                            "min_score_special_right": cells[10] or None,
                            "max_score": cells[11] or None,
                        })
    return programs


def parse_mag_prog_vi_pdf(pdf_bytes: bytes) -> list[dict]:
    programs = []
    current_group = None
    current_prog = None

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for row in table:
                    cells = [clean_text(c) if isinstance(c, str) else "" for c in row]
                    if not any(cells):
                        continue
                    c0 = cells[0]
                    if "Наименование направления" in c0:
                        continue
                    if c0 and not any(cells[1:]):
                        current_group = c0
                        continue

                    if c0 or cells[1]:
                        code_m = re.match(r"^(\d{2}\.\d{2}\.\d{2})\s+(.+)$", c0)
                        code = code_m.group(1) if code_m else None
                        direction = code_m.group(2) if code_m else c0
                        budget = int(cells[3]) if cells[3].isdigit() else (cells[3] or None)
                        paid = int(cells[4]) if cells[4].isdigit() else (cells[4] or None)

                        current_prog = {
                            "university": "СПбГУ",
                            "group": current_group,
                            "code": code,
                            "direction": direction,
                            "program_name": cells[1],
                            "study_form": cells[2],
                            "budget_seats": budget,
                            "paid_seats": paid,
                            "exams": [],
                        }
                        programs.append(current_prog)

                    if current_prog and len(cells) >= 8 and cells[6]:
                        current_prog["exams"].append({
                            "priority": cells[5] or None,
                            "subject": cells[6],
                            "language": cells[7] or None,
                            "min_score_budget": cells[8] if len(cells) > 8 else None,
                            "min_score_special_right": cells[9] if len(cells) > 9 else None,
                            "max_score": cells[10] if len(cells) > 10 else None,
                            "format": cells[11] if len(cells) > 11 else None,
                        })
    return programs


def scrape_catalog_page(catalog_url: str, prefix: str) -> list[str]:
    soup = fetch_soup(catalog_url)
    urls = []
    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if prefix in href and href != prefix.rstrip("/"):
            full = urljoin("https://spbu.ru", href)
            if full not in seen:
                seen.add(full)
                urls.append(full)
    return urls


def scrape_program_detail(url: str) -> dict:
    try:
        soup = fetch_soup(url)
        main = soup.find("main") or soup.body
        h1 = main.find("h1")
        title = clean_text(h1.get_text()) if h1 else ""
        lines = [clean_text(x) for x in main.get_text("\n").splitlines() if clean_text(x)]

        # Extract key-value fields like Уровень обучения, Форма обучения, Продолжительность обучения
        meta = {}
        for idx, line in enumerate(lines[:-1]):
            if line in ("Уровень обучения", "Форма обучения", "Продолжительность обучения", "Язык обучения"):
                meta[line] = lines[idx + 1]

        # Extract code if present near top
        code = None
        for line in lines[:10]:
            if re.match(r"^\d{2}\.\d{2}\.\d{2}$", line):
                code = line
                break

        # Extract sections
        text_full = "\n".join(lines)
        # Cut off "Похожие программы" footer if present
        if "Похожие программы" in text_full:
            text_full = text_full.split("Похожие программы")[0].strip()

        return {
            "url": url,
            "title": title,
            "code": code,
            "level": meta.get("Уровень обучения"),
            "form": meta.get("Форма обучения"),
            "duration": meta.get("Продолжительность обучения"),
            "details_text": text_full[:8000],
        }
    except Exception as e:
        return {"url": url, "error": str(e)}


def scrape_catalog_details(catalog_url: str, prefix: str) -> list[dict]:
    urls = scrape_catalog_page(catalog_url, prefix)
    print(f"  Found {len(urls)} program pages at {catalog_url}")
    results = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(scrape_program_detail, u): u for u in urls}
        for fut in as_completed(futs):
            results.append(fut.result())
    results.sort(key=lambda x: x.get("title", ""))
    return results


def merge_programs(vi_list: list[dict], costs: dict[str, dict], details: list[dict]) -> list[dict]:
    details_by_norm = {norm_name(d.get("title", "")): d for d in details if d.get("title")}
    matched_details = set()
    merged = []

    for p in vi_list:
        pname = p.get("program_name", "")
        n = norm_name(pname)

        # Match cost
        cost_info = costs.get(n)
        if not cost_info:
            for k, v in costs.items():
                if k and (k in n or n in k):
                    cost_info = v
                    break
        if cost_info:
            p["cipher"] = cost_info["cipher"]
            p["tuition_rf_rub"] = cost_info["tuition_rf_rub"]
            p["tuition_foreign_rub"] = cost_info["tuition_foreign_rub"]

        # Match detail page
        det = details_by_norm.get(n)
        if not det:
            for k, v in details_by_norm.items():
                if k and len(k) > 8 and (k in n or n in k):
                    det = v
                    break
        if det:
            matched_details.add(det["url"])
            p["url"] = det.get("url")
            p["duration"] = det.get("duration")
            p["details_text"] = det.get("details_text")

        merged.append(p)

    # Append any catalog detail pages not in VI table
    for d in details:
        if d.get("url") and d["url"] not in matched_details:
            merged.append({
                "university": "СПбГУ",
                "code": d.get("code"),
                "program_name": d.get("title"),
                "study_form": d.get("form"),
                "duration": d.get("duration"),
                "url": d.get("url"),
                "details_text": d.get("details_text"),
            })
    return merged


def scrape_admission_info() -> dict:
    info = {"university": "СПбГУ", "sources": []}
    pages = {
        "bachelor_page": "https://abiturient.spbu.ru/programs/bakalavriat/",
        "master_page": "https://abiturient.spbu.ru/programs/magistratura/",
        "calendar_bachelor": "https://spbu.ru/postupayushchim/calendar/bakalavriat",
        "calendar_master": "https://spbu.ru/postupayushchim/calendar/magistratura",
        "general_info": "https://abiturient.spbu.ru/info/general-info/",
        "contacts": "https://abiturient.spbu.ru/page-contacts/",
        "olympiads": "https://abiturient.spbu.ru/info/olympiady-konkursy/",
        "targeted_education": "https://abiturient.spbu.ru/page-tselevoe-obuchenie-/",
        "foreign_applicants": "https://abiturient.spbu.ru/reception-foreign/",
    }
    for key, url in pages.items():
        print(f"Scraping {key} ({url})...")
        try:
            soup = fetch_soup(url)
            info["sources"].append(url)
            main = soup.find("main") or soup.select_one(".content") or soup.body
            text = "\n".join(
                clean_text(el.get_text(" ", strip=True))
                for el in main.find_all(["h1", "h2", "h3", "h4", "p", "li", "td"])
                if clean_text(el.get_text(" ", strip=True))
            )
            links = [
                {"title": clean_text(a.get_text()), "url": urljoin(url, a["href"])}
                for a in main.find_all("a", href=True)
                if clean_text(a.get_text()) and not a["href"].startswith("#")
            ]
            info[key] = {"url": url, "text": text[:25000], "links": links[:120]}
        except Exception as e:
            info[key] = {"url": url, "error": str(e)}
    return info


def scrape_other_levels() -> dict:
    other = {}
    for key, url in {
        "aspirantura": "https://abiturient.spbu.ru/programs/aspirantura/",
        "ordinatura": "https://abiturient.spbu.ru/programs/ordinatura/",
        "spo": "https://abiturient.spbu.ru/programs/professional-education/",
    }.items():
        try:
            soup = fetch_soup(url)
            main = soup.find("main") or soup.body
            other[key] = {
                "url": url,
                "text": "\n".join(
                    clean_text(el.get_text(" ", strip=True))
                    for el in main.find_all(["h1", "h2", "h3", "p", "li"])
                    if clean_text(el.get_text(" ", strip=True))
                )[:15000],
            }
        except Exception as e:
            other[key] = {"url": url, "error": str(e)}
    return other


def main(output_dir: Path = DATA_DIR / "spbu") -> None:
    pdf_text_dir = output_dir / "pdf_texts"
    pdf_text_dir.mkdir(parents=True, exist_ok=True)

    print("Scraping SPbU admission info pages...")
    admission_info = scrape_admission_info()

    pdfs = {
        "pravila_priema_2026.pdf": "https://abiturient.spbu.ru/medialibrary/ru/2026/pravila_priema_2026.pdf",
        "bak_spec_prog_VI_2026.pdf": "https://abiturient.spbu.ru/medialibrary/ru/2026/bac/bak_spec_prog_VI_2026.pdf",
        "cost_bac_spec_2026.pdf": "https://abiturient.spbu.ru/medialibrary/ru/2026/bac/cost_bac_spec_2026.pdf",
        "quotas_bac_2026.pdf": "https://abiturient.spbu.ru/medialibrary/ru/2026/bac/quotas_bac_2026.pdf",
        "bac_spec_olymp_1_2026.pdf": "https://abiturient.spbu.ru/medialibrary/ru/2026/bac/bac_spec_olymp_1_2026.pdf",
        "mag_prog_VI.PDF": "https://abiturient.spbu.ru/medialibrary/ru/2026/mag/mag_prog_VI.PDF",
        "cost_mag_2026.pdf": "https://abiturient.spbu.ru/medialibrary/ru/2026/mag/cost_mag_2026.pdf",
        "quotas_mag_2026.pdf": "https://abiturient.spbu.ru/medialibrary/ru/2026/mag/quotas_mag_2026.pdf",
    }

    pdf_bytes_map = {}
    for fname, url in pdfs.items():
        print(f"Downloading & extracting {fname}...")
        try:
            raw, _ = download_and_extract_pdf_text(url, fname.rsplit(".", 1)[0] + ".txt", pdf_text_dir)
            pdf_bytes_map[fname] = raw
        except Exception as e:
            print(f"  Error {fname}: {e}")

    missing_pdfs = pdfs.keys() - pdf_bytes_map.keys()
    if missing_pdfs:
        raise RuntimeError("Не удалось получить PDF: " + ", ".join(sorted(missing_pdfs)))

    admission_info["key_pdfs"] = pdfs
    (output_dir / "admission_info.json").write_text(json.dumps(admission_info, ensure_ascii=False, indent=2), encoding="utf-8")

    print("Parsing SPbU bachelor/specialist PDFs & catalog...")
    bac_vi = parse_bak_prog_vi_pdf(pdf_bytes_map["bak_spec_prog_VI_2026.pdf"]) if "bak_spec_prog_VI_2026.pdf" in pdf_bytes_map else []
    bac_cost = parse_cost_pdf(pdf_bytes_map["cost_bac_spec_2026.pdf"]) if "cost_bac_spec_2026.pdf" in pdf_bytes_map else {}
    bac_details = scrape_catalog_details("https://spbu.ru/postupayushchim/programms/bakalavriat", "/postupayushchim/programms/bakalavriat/")
    bac_merged = merge_programs(bac_vi, bac_cost, bac_details)
    (output_dir / "programs_bachelor.json").write_text(json.dumps(bac_merged, ensure_ascii=False, indent=2), encoding="utf-8")

    print("Parsing SPbU master PDFs & catalog...")
    mag_vi = parse_mag_prog_vi_pdf(pdf_bytes_map["mag_prog_VI.PDF"]) if "mag_prog_VI.PDF" in pdf_bytes_map else []
    mag_cost = parse_cost_pdf(pdf_bytes_map["cost_mag_2026.pdf"]) if "cost_mag_2026.pdf" in pdf_bytes_map else {}
    mag_details = scrape_catalog_details("https://spbu.ru/postupayushchim/programms/magistratura", "/postupayushchim/programms/magistratura/")
    mag_merged = merge_programs(mag_vi, mag_cost, mag_details)
    (output_dir / "programs_master.json").write_text(json.dumps(mag_merged, ensure_ascii=False, indent=2), encoding="utf-8")

    print("Scraping SPbU other levels (aspirantura, ordinatura, SPO)...")
    other = scrape_other_levels()
    (output_dir / "programs_other.json").write_text(json.dumps(other, ensure_ascii=False, indent=2), encoding="utf-8")

    bac_budget = sum(p["budget_seats"] for p in bac_merged if isinstance(p.get("budget_seats"), int))
    bac_paid = sum(p["paid_seats"] for p in bac_merged if isinstance(p.get("paid_seats"), int))
    mag_budget = sum(p["budget_seats"] for p in mag_merged if isinstance(p.get("budget_seats"), int))
    mag_paid = sum(p["paid_seats"] for p in mag_merged if isinstance(p.get("paid_seats"), int))

    summary = f"""# СПбГУ — Сводка данных о поступлении и направлениях (2026)

## Источники
- Приёмная комиссия СПбГУ: https://abiturient.spbu.ru/
- Каталог образовательных программ: https://spbu.ru/postupayushchim/programms/bakalavriat и https://spbu.ru/postupayushchim/programms/magistratura
- Календарь приёма: https://spbu.ru/postupayushchim/calendar/bakalavriat

## Статистика собранных данных
- Программ бакалавриата и специалитета: **{len(bac_merged)}** (бюджетных мест: {bac_budget}, платных мест: {bac_paid}, страниц каталога: {len(bac_details)})
- Программ магистратуры: **{len(mag_merged)}** (бюджетных мест: {mag_budget}, платных мест: {mag_paid}, страниц каталога: {len(mag_details)})
- Извлечено PDF-документов: **{len(pdf_bytes_map)}** (см. `pdf_texts/`)

## Файлы
- `admission_info.json` — правила, календарь приёма, контакты, олимпиады, целевое обучение, ссылки
- `programs_bachelor.json` — направления бакалавриата и специалитета (код, бюджет/договор, ВИ, мин. баллы, стоимость, описания)
- `programs_master.json` — направления магистратуры (код, бюджет/договор, ВИ, стоимость, описания)
- `programs_other.json` — информация об аспирантуре, ординатуре и СПО
- `pdf_texts/` — полные тексты официальных PDF-документов приёмной комиссии 2026 года
"""
    (output_dir / "summary.md").write_text(summary, encoding="utf-8")
    print("SPbU scraping complete!")
    print(f"Bachelor/Specialist: {len(bac_merged)}, Master: {len(mag_merged)}")


if __name__ == "__main__":
    main()
