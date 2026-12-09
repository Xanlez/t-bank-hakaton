#!/usr/bin/env python3
"""Scraper for Lomonosov Moscow State University (MSU) admission and programs data."""

import io
import json
import os
import re
from pathlib import Path
from urllib.parse import urljoin

import pdfplumber
import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader

from .config import DATA_DIR

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "Mozilla/5.0 (compatible; UniDataCollector/1.0)"})


def fetch_soup(url: str) -> BeautifulSoup:
    resp = SESSION.get(url, timeout=30)
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "lxml")


def clean_text(s: str | None) -> str:
    if not s:
        return ""
    return re.sub(r"\s+", " ", s).strip()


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


def parse_exams_cell(cell: str) -> list[dict]:
    if not cell:
        return []
    exams = []
    for line in cell.splitlines():
        line = clean_text(line)
        if not line:
            continue
        # e.g. "математика (ДВИ, письменно) (1)" or "русский язык (ЕГЭ) (4)"
        m = re.match(r"^(.+?)\s*(?:\(([^)]+)\))?\s*(?:\((\d+)\))?$", line)
        if m:
            exams.append({
                "raw": line,
                "subject": clean_text(m.group(1)),
                "format": clean_text(m.group(2)) if m.group(2) else None,
                "priority": int(m.group(3)) if m.group(3) else None,
            })
        else:
            exams.append({"raw": line})
    return exams


def parse_kcp_pdf(pdf_bytes: bytes, level_group: str) -> list[dict]:
    programs = []
    current_faculty = None
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for row in table:
                    cells = [c.strip() if isinstance(c, str) else "" for c in row]
                    if not any(cells):
                        continue
                    first = clean_text(cells[0])
                    # Skip title / header rows
                    if (
                        "Перечень направлений" in first
                        or "Факультет," in first
                        or first.startswith("Количество")
                    ):
                        continue
                    # Faculty header row: first cell non-empty, others empty
                    if first and not any(clean_text(c) for c in cells[1:]):
                        if not re.match(r"^\d{2}\.\d{2}\.\d{2}", first):
                            current_faculty = first
                            continue
                    # Program row: usually col0=code, col1=description, col2=budget, col3=paid, col4=exams
                    code_match = re.match(r"^(\d{2}\.\d{2}\.\d{2})$", first)
                    if code_match or (len(cells) >= 4 and (clean_text(cells[2]).isdigit() or clean_text(cells[3]).isdigit())):
                        desc = clean_text(cells[1]) if len(cells) > 1 else ""
                        budget_str = clean_text(cells[2]) if len(cells) > 2 else ""
                        paid_str = clean_text(cells[3]) if len(cells) > 3 else ""
                        exams_raw = cells[4] if len(cells) > 4 else ""

                        budget = int(budget_str) if budget_str.isdigit() else budget_str or None
                        paid = int(paid_str) if paid_str.isdigit() else paid_str or None

                        prog_type = level_group
                        if "Специальность" in desc:
                            prog_type = "Специалитет"
                        elif "бакалавриат" in desc.lower() or "Направление подготовки" in desc:
                            prog_type = "Бакалавриат" if level_group == "bachelor_specialist" else "Магистратура"
                        elif "Укрупненная группа" in desc:
                            prog_type = "Укрупненная группа"

                        programs.append({
                            "university": "МГУ имени М.В. Ломоносова",
                            "faculty": current_faculty,
                            "code": first if code_match else None,
                            "level": prog_type,
                            "description": desc,
                            "budget_seats": budget,
                            "paid_seats": paid,
                            "exams": parse_exams_cell(exams_raw),
                        })
    return programs


def scrape_passing_scores() -> dict:
    scores = {}
    for year in [2026, 2025, 2024]:
        url = f"https://msu.ru/parser/entrance/pr-b-{year}.php"
        try:
            soup = fetch_soup(url)
            table = soup.find("table")
            if not table:
                continue
            rows_data = []
            current_faculty = None
            for tr in table.find_all("tr")[1:]:
                tds = [clean_text(td.get_text(" ", strip=True)) for td in tr.find_all(["th", "td"])]
                if len(tds) == 3:
                    current_faculty = tds[0]
                    prog, score = tds[1], tds[2]
                elif len(tds) == 2:
                    prog, score = tds[0], tds[1]
                elif len(tds) == 1:
                    current_faculty = tds[0]
                    continue
                else:
                    continue
                rows_data.append({
                    "faculty": current_faculty,
                    "program": prog,
                    "passing_score": score,
                })
            scores[str(year)] = {"source_url": f"https://msu.ru/entrance/pr-b-{year}.php", "items": rows_data}
        except Exception as e:
            scores[str(year)] = {"error": str(e)}
    return scores


def scrape_faculties_pk() -> list[dict]:
    soup = fetch_soup("https://cpk.msu.ru/pk")
    faculties = []
    # Extract faculty blocks from main content
    main = soup.select_one("main") or soup.select_one(".content") or soup.body
    for card in main.select(".card, .accordion-item, section, div.pk-item, tr"):
        txt = clean_text(card.get_text(" ", strip=True))
        if "факультет" in txt.lower() or "институт" in txt.lower() or "филиал" in txt.lower() or "школа" in txt.lower():
            if 20 < len(txt) < 1200:
                links = [a["href"] for a in card.find_all("a", href=True)]
                faculties.append({"text": txt, "links": links})
    # Fallback / structured extraction by headings or paragraphs
    if not faculties:
        text_blocks = [clean_text(p.get_text(" ", strip=True)) for p in main.find_all(["p", "li", "h3", "h4"])]
        faculties = [{"text": t} for t in text_blocks if t]
    # Deduplicate preserving order
    seen = set()
    unique = []
    for f in faculties:
        if f["text"] not in seen:
            seen.add(f["text"])
            unique.append(f)
    return unique


def scrape_cpk_main_and_pages() -> dict:
    info = {"university": "МГУ имени М.В. Ломоносова", "sources": []}

    # 1. Main page cpk.msu.ru
    soup = fetch_soup("https://cpk.msu.ru/")
    info["sources"].append("https://cpk.msu.ru/")
    links = []
    for a in soup.find_all("a", href=True):
        href = urljoin("https://cpk.msu.ru/", a["href"].strip())
        txt = clean_text(a.get_text(" ", strip=True))
        if txt and not href.startswith("#"):
            links.append({"title": txt, "url": href})
    info["main_links"] = links
    info["main_text"] = "\n".join(
        clean_text(el.get_text(" ", strip=True))
        for el in soup.find_all(["h1", "h2", "h3", "p", "li"])
        if clean_text(el.get_text(" ", strip=True))
    )

    # 2. FAQ
    try:
        faq_soup = fetch_soup("https://cpk.msu.ru/2026/faq")
        info["sources"].append("https://cpk.msu.ru/2026/faq")
        info["faq_text"] = "\n".join(
            clean_text(el.get_text(" ", strip=True))
            for el in faq_soup.find_all(["h1", "h2", "h3", "h4", "p", "li"])
            if clean_text(el.get_text(" ", strip=True))
        )
    except Exception as e:
        info["faq_error"] = str(e)

    # 3. Legal
    try:
        legal_soup = fetch_soup("https://cpk.msu.ru/legal")
        info["sources"].append("https://cpk.msu.ru/legal")
        info["legal_links"] = [
            {"title": clean_text(a.get_text()), "url": urljoin("https://cpk.msu.ru/", a["href"])}
            for a in legal_soup.find_all("a", href=True)
            if clean_text(a.get_text())
        ]
    except Exception as e:
        info["legal_error"] = str(e)

    # 4. Magister exam programs
    try:
        mag_soup = fetch_soup("https://cpk.msu.ru/magister_exams")
        info["sources"].append("https://cpk.msu.ru/magister_exams")
        info["magister_exam_programs"] = [
            {"title": clean_text(a.get_text()), "url": urljoin("https://cpk.msu.ru/", a["href"])}
            for a in mag_soup.find_all("a", href=True)
            if ".pdf" in a["href"].lower() or "exam" in a["href"].lower() or "program" in a["href"].lower()
        ]
    except Exception as e:
        info["magister_exams_error"] = str(e)

    # 5. Dormitories & Olympiads from msu.ru/parser
    for key, path in [("dormitories", "/depts/host/"), ("olympiads", "/entrance/olimp.html")]:
        try:
            s = fetch_soup("https://msu.ru/parser" + path)
            content = s.select_one(".msu-content") or s
            info[key] = {
                "url": "https://msu.ru" + path,
                "text": "\n".join(
                    clean_text(el.get_text(" ", strip=True))
                    for el in content.find_all(["h1", "h2", "h3", "p", "li"])
                    if clean_text(el.get_text(" ", strip=True))
                ),
            }
        except Exception as e:
            info[key] = {"error": str(e)}

    return info


def main(output_dir: Path = DATA_DIR / "msu") -> None:
    pdf_text_dir = output_dir / "pdf_texts"
    pdf_text_dir.mkdir(parents=True, exist_ok=True)

    print("Scraping MSU main admission info...")
    admission_info = scrape_cpk_main_and_pages()

    print("Scraping MSU faculties/PK contacts...")
    faculties = scrape_faculties_pk()
    (output_dir / "faculties.json").write_text(json.dumps(faculties, ensure_ascii=False, indent=2), encoding="utf-8")

    print("Scraping MSU passing scores (2024-2026)...")
    passing_scores = scrape_passing_scores()
    (output_dir / "passing_scores.json").write_text(json.dumps(passing_scores, ensure_ascii=False, indent=2), encoding="utf-8")

    pdfs = {
        "kcp_bak.pdf": "https://cpk.msu.ru/files/2026/kcp_bak.pdf",
        "kcp_mag.pdf": "https://cpk.msu.ru/files/2026/kcp_mag.pdf",
        "bak_exams.pdf": "https://cpk.msu.ru/files/2026/bak_exams.pdf",
        "mag_exams.pdf": "https://cpk.msu.ru/files/2026/mag_exams.pdf",
        "minimum.pdf": "https://cpk.msu.ru/files/2026/minimum.pdf",
        "schedule.pdf": "https://cpk.msu.ru/files/2026/schedule.pdf",
        "olymp_benefits.pdf": "https://cpk.msu.ru/files/2026/olymp_benefits.pdf",
        "quota.pdf": "https://cpk.msu.ru/files/2026/quota.pdf",
        "rules.pdf": "https://cpk.msu.ru/files/2026/rules.pdf",
    }

    pdf_contents = {}
    for fname, url in pdfs.items():
        print(f"Downloading & extracting {fname}...")
        try:
            raw_bytes, txt = download_and_extract_pdf_text(url, fname.replace(".pdf", ".txt"), pdf_text_dir)
            pdf_contents[fname] = (raw_bytes, txt)
        except Exception as e:
            print(f"  Error {fname}: {e}")

    missing_pdfs = pdfs.keys() - pdf_contents.keys()
    if missing_pdfs:
        raise RuntimeError("Не удалось получить PDF: " + ", ".join(sorted(missing_pdfs)))

    admission_info["key_pdfs"] = {k: v for k, v in pdfs.items()}
    if "minimum.pdf" in pdf_contents:
        admission_info["minimum_scores_text"] = pdf_contents["minimum.pdf"][1]
    if "schedule.pdf" in pdf_contents:
        admission_info["schedule_text"] = pdf_contents["schedule.pdf"][1]
    if "bak_exams.pdf" in pdf_contents:
        admission_info["bachelor_exam_schedule_text"] = pdf_contents["bak_exams.pdf"][1]
    if "mag_exams.pdf" in pdf_contents:
        admission_info["master_exam_schedule_text"] = pdf_contents["mag_exams.pdf"][1]

    (output_dir / "admission_info.json").write_text(json.dumps(admission_info, ensure_ascii=False, indent=2), encoding="utf-8")

    bachelor_programs = []
    if "kcp_bak.pdf" in pdf_contents:
        print("Parsing kcp_bak.pdf table...")
        bachelor_programs = parse_kcp_pdf(pdf_contents["kcp_bak.pdf"][0], "bachelor_specialist")
        (output_dir / "programs_bachelor.json").write_text(
            json.dumps(bachelor_programs, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    master_programs = []
    if "kcp_mag.pdf" in pdf_contents:
        print("Parsing kcp_mag.pdf table...")
        master_programs = parse_kcp_pdf(pdf_contents["kcp_mag.pdf"][0], "master")
        (output_dir / "programs_master.json").write_text(
            json.dumps(master_programs, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    # Write summary.md
    bac_budget = sum(p["budget_seats"] for p in bachelor_programs if isinstance(p.get("budget_seats"), int))
    bac_paid = sum(p["paid_seats"] for p in bachelor_programs if isinstance(p.get("paid_seats"), int))
    mag_budget = sum(p["budget_seats"] for p in master_programs if isinstance(p.get("budget_seats"), int))
    mag_paid = sum(p["paid_seats"] for p in master_programs if isinstance(p.get("paid_seats"), int))

    summary = f"""# МГУ имени М.В. Ломоносова — Сводка данных о поступлении и направлениях (2026)

## Источники
- Центральная приёмная комиссия: https://cpk.msu.ru/
- Информация для поступающих: https://msu.ru/entrance/
- Проходные баллы 2024–2026: https://msu.ru/entrance/pr-b-2026.php

## Статистика собранных данных
- Программ бакалавриата и специалитета (строк КЦП): **{len(bachelor_programs)}** (бюджетных мест: {bac_budget}, платных мест: {bac_paid})
- Программ магистратуры (строк КЦП): **{len(master_programs)}** (бюджетных мест: {mag_budget}, платных мест: {mag_paid})
- Записей проходных баллов (2026): **{len(passing_scores.get('2026', {}).get('items', []))}**
- Записей проходных баллов (2025): **{len(passing_scores.get('2025', {}).get('items', []))}**
- Извлечено PDF-документов: **{len(pdf_contents)}** (см. `pdf_texts/`)

## Файлы
- `admission_info.json` — правила, расписание, FAQ, минимальные баллы, олимпиады, общежития, ссылки
- `faculties.json` — адреса и контакты приёмных комиссий факультетов и филиалов
- `programs_bachelor.json` — направления бакалавриата и специалитета (код, факультет, бюджет/договор, ЕГЭ и ДВИ)
- `programs_master.json` — направления магистратуры (код, факультет, бюджет/договор, вступительные испытания)
- `passing_scores.json` — проходные баллы на бюджет за 2024–2026 гг.
- `pdf_texts/` — полные тексты официальных PDF-документов приёмной комиссии 2026 года
"""
    (output_dir / "summary.md").write_text(summary, encoding="utf-8")
    print("MSU scraping complete!")
    print(f"Bachelor/Specialist rows: {len(bachelor_programs)}, Master rows: {len(master_programs)}")


if __name__ == "__main__":
    main()
