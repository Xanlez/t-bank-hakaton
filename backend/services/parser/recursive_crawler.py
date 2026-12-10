#!/usr/bin/env python3
"""Deterministic recursive web crawler (HTML + PDF) for MSU and SPbU admission sites."""

import argparse
import hashlib
import heapq
import io
import json
import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader

from . import db as pg_db
from .config import DATA_DIR, MODEL_BACKENDS

SKIP_EXTENSIONS = (
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico", ".bmp",
    ".zip", ".rar", ".7z", ".tar", ".gz", ".exe", ".dmg",
    ".mp3", ".mp4", ".avi", ".mkv", ".mov", ".wav",
    ".css", ".js", ".woff", ".woff2", ".ttf", ".eot", ".xml", ".rss",
)

TOP_KEYWORDS = (
    "bakalavriat", "magistratura", "prog_vi", "kcp", "cost", "stoimost",
    "rules", "pravila", "contacts", "pk", "minimum", "quota", "schedule",
)
PRIORITY_KEYWORDS = (
    "program", "exam", "calendar", "olymp",
)

DEFAULT_TARGETS = {
    "msu": "https://cpk.msu.ru/",
    "spbu": "https://abiturient.spbu.ru/",
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.7",
}


def compute_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_url(base_url: str, href: str) -> str | None:
    if not href:
        return None
    href = href.strip()
    if href.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
        return None
    abs_url = urljoin(base_url, href)
    p = urlparse(abs_url)
    if p.scheme not in ("http", "https"):
        return None
    path_lower = p.path.lower()
    if any(path_lower.endswith(ext) for ext in SKIP_EXTENSIONS):
        return None
    # Deterministic query ordering & normalized path
    sorted_q = urlencode(sorted(parse_qsl(p.query, keep_blank_values=True)))
    path = p.path or "/"
    if len(path) > 1 and path.endswith("/") and not path.endswith(".php/"):
        path = path.rstrip("/")
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, "", sorted_q, ""))


def same_domain(url_a: str, url_b: str, allowed_domains: list[str] | None = None) -> bool:
    ha = urlparse(url_a).netloc.lower().removeprefix("www.")
    hb = urlparse(url_b).netloc.lower().removeprefix("www.")
    if not hb:
        return False
    if ha and ha == hb:
        return True
    if allowed_domains:
        allowed = {d.lower().removeprefix("www.") for d in allowed_domains if d}
        return hb in allowed
    return False


def link_priority(url: str) -> tuple[int, str]:
    p = urlparse(url)
    path_q = f"{p.path}?{p.query}".lower() if p.query else p.path.lower()
    # Deprioritize old archive years (2010..2023), priem-old, and SPO compliance tables
    if re.search(r"(?:^|[^0-9])20(?:1\d|2[0-3])(?:[^0-9]|$)", path_q) or "priem-old" in path_q or "compliance_spo" in path_q:
        return (5, url)
    if "/news/" in path_q or "/events/" in path_q:
        return (3, url)
    if any(kw in path_q for kw in TOP_KEYWORDS):
        return (0, url)
    if any(kw in path_q for kw in PRIORITY_KEYWORDS):
        return (1, url)
    if p.path.lower().endswith(".pdf"):
        return (2, url)
    return (4, url)


def extract_entities(text: str) -> dict:
    # Normalize non-breaking hyphens (U+2011) and dashes for reliable phone matching
    norm = text.replace("\u2011", "-").replace("\u2013", "-").replace("\u00a0", " ")
    emails = sorted(set(re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", norm)))
    phones = sorted(set(re.findall(r"(?:\+7|8)\s*\(?\d{3,4}\)?[\s\-]?\d{2,3}[\s\-]?\d{2}[\s\-]?\d{2}", norm)))
    codes = sorted(set(re.findall(r"(?<!\d)\d{2}\.\d{2}\.\d{2}(?!\d)", norm)))
    prices = sorted(set(re.findall(r"\b\d{2,3}[\s ]?\d{3}\s*(?:руб(?:\.|лей)?|₽)", norm, flags=re.IGNORECASE)))
    dates = sorted(
        set(
            re.findall(
                r"\b\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)(?:\s+20\d{2})?\b",
                norm,
                flags=re.IGNORECASE,
            )
        )
    )
    return {
        "emails": emails,
        "phones": phones,
        "codes": codes,
        "prices": prices,
        "dates": dates,
    }


def parse_html_node(
    url: str, html: str, allowed_domains: list[str] | None = None, *, text_blocks: bool = False,
) -> tuple[str, str, list[str]]:
    soup = BeautifulSoup(html, "lxml")
    title = re.sub(r"\s+", " ", soup.title.get_text(" ", strip=True)) if soup.title else url

    child_urls_set = set()
    for a in soup.find_all("a", href=True):
        norm = normalize_url(url, a["href"])
        if norm and norm != url and same_domain(url, norm, allowed_domains):
            child_urls_set.add(norm)
    child_urls = sorted(child_urls_set, key=link_priority)

    for tag in soup(["script", "style", "noscript", "iframe", "svg", "canvas"]):
        tag.decompose()

    tags = ["h1", "h2", "h3", "p", "li", "tr"]
    if text_blocks:
        for tag in soup(["nav", "footer"]):
            tag.decompose()
        tags += ["h4", "h5", "div", "summary", "button"]

    lines = []
    for el in soup.find_all(tags):
        if el.name == "div" and el.find_parent(["p", "li", "tr", "button"]):
            continue
        if el.name == "tr":
            cells = [re.sub(r"\s+", " ", td.get_text(" ", strip=True)) for td in el.find_all(["th", "td"])]
            row = " | ".join(c for c in cells if c)
            if row:
                lines.append(row)
        else:
            text = el.get_text(" ", strip=True)
            if el.name == "div" and el.find(tags):
                text = " ".join(el.find_all(string=True, recursive=False)).strip()
            t = re.sub(r"\s+", " ", text)
            if t and len(t) > 1:
                lines.append(f"## {t}" if el.name in ("h1", "h2", "h3") else t)

    dedup = []
    for line in lines:
        if not dedup or dedup[-1] != line:
            dedup.append(line)
    text = "\n".join(dedup).strip()
    return title, text, child_urls


def parse_pdf_node(url: str, content: bytes) -> tuple[str, str, list[str]]:
    reader = PdfReader(io.BytesIO(content))
    pages = []
    for i, page in enumerate(reader.pages[:40], 1):
        txt = re.sub(r"\s+", " ", page.extract_text() or "").strip()
        if txt:
            pages.append(f"[p.{i}] {txt}")
    title = f"PDF: {Path(urlparse(url).path).name}"
    return title, "\n".join(pages), []


def crawl_recursive(
    start_url: str,
    max_depth: int = 3,
    max_pages: int = 30,
    timeout_sec: int = 25,
    allowed_domains: list[str] | None = None,
    url_allowed: Callable[[str], bool] | None = None,
    ca_bundle: str | None = None,
    text_blocks: bool = False,
    excerpt_limit: int = 3000,
    extra_html_text: Callable[[str, str], str] | None = None,
) -> dict:
    """Deterministically crawl start_url using priority-ordered recursive BFS."""
    start = normalize_url(start_url, start_url) or start_url
    visited: set[str] = set()
    queued: set[str] = {start}
    pages: list[dict] = []
    session = requests.Session()
    session.headers.update(HEADERS)

    # Heap items: (priority, depth, url) — 100% deterministic order
    heap: list[tuple[int, int, str]] = [(0, 0, start)]

    def _step() -> None:
        if not heap or len(pages) >= max_pages:
            return
        _, depth, url = heapq.heappop(heap)
        if url in visited or depth > max_depth:
            _step()
            return
        visited.add(url)

        try:
            if url_allowed is None:
                resp = session.get(url, timeout=timeout_sec, allow_redirects=True)
                page_url = url
            else:
                page_url = url
                for _ in range(6):
                    if not url_allowed(page_url):
                        raise ValueError(f"URL outside crawl scope: {page_url}")
                    with session.get(page_url, timeout=timeout_sec, allow_redirects=False, verify=ca_bundle) as response:
                        if not response.is_redirect:
                            resp = response
                            break
                        page_url = urljoin(page_url, response.headers["Location"])
                else:
                    raise ValueError("Too many redirects")
            resp.raise_for_status()
        except Exception as exc:
            pages.append({
                "url": url,
                "depth": depth,
                "status": "error",
                "error": str(exc),
                "content_hash": compute_sha256(f"error:{url}:{exc}"),
            })
            _step()
            return

        ctype = resp.headers.get("Content-Type", "").lower()
        if url.lower().endswith(".pdf") or "application/pdf" in ctype:
            title, text, children = parse_pdf_node(url, resp.content)
        else:
            html = resp.text
            if text_blocks and "charset=" not in ctype:
                # Requests defaults text/html without an HTTP charset to ISO-8859-1.
                try:
                    html = resp.content.decode("utf-8-sig")
                except UnicodeDecodeError:
                    pass
            title, text, children = parse_html_node(page_url, html, allowed_domains, text_blocks=text_blocks)
            if extra_html_text:
                text = "\n".join(filter(None, (text, extra_html_text(page_url, html))))

        entities = extract_entities(text)
        page_hash = compute_sha256(f"{title}\n{text}")
        pages.append({
            "url": url,
            "depth": depth,
            "status": "ok",
            "title": title,
            "content_hash": page_hash,
            "text_length": len(text),
            "excerpt": text[:excerpt_limit],
            "entities": entities,
            "child_links_count": len(children),
        })

        if depth < max_depth:
            for child in children:
                if child not in visited and child not in queued and (url_allowed is None or url_allowed(child)):
                    queued.add(child)
                    prio, _ = link_priority(child)
                    heapq.heappush(heap, (prio, depth + 1, child))

        _step()

    _step()

    overall_entities = {
        key: sorted({val for p in pages if p.get("status") == "ok" for val in p.get("entities", {}).get(key, [])})
        for key in ("emails", "phones", "codes", "prices", "dates")
    }
    run_hash = compute_sha256(
        json.dumps([{"url": p["url"], "hash": p["content_hash"]} for p in pages], sort_keys=True)
    )
    return {
        "start_url": start,
        "max_depth": max_depth,
        "max_pages": max_pages,
        "pages_count": len(pages),
        "run_hash": run_hash,
        "entities": overall_entities,
        "pages": pages,
    }


def summarize_with_hades(crawl_result: dict) -> str | None:
    backend = MODEL_BACKENDS.get("Hades-5.1.0")
    if not backend:
        return None
    facts = "\n\n".join(
        f"[{i + 1}] {p.get('title')} ({p['url']}):\n{p.get('excerpt', '')[:600]}"
        for i, p in enumerate(crawl_result["pages"])
        if p.get("status") == "ok"
    )[:3000]
    prompt = (
        f"Подтверждённые сущности: {json.dumps(crawl_result['entities'], ensure_ascii=False)}\n\n"
        f"Фрагменты страниц:\n{facts}\n\n"
        "Сделай краткую структурированную сводку строго по фактам выше без выдумывания чисел:"
    )
    resp = requests.post(
        f"{backend.rstrip('/')}/v1/chat/completions",
        headers={"Content-Type": "application/json"},
        json={
            "model": "Hades-5.1.0",
            "messages": [
                {"role": "system", "content": "Ты — Hades-5.1.0. Отвечай строго по фактам из текста."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.0,
            "seed": 42,
            "max_tokens": 700,
            "stream": False,
        },
        timeout=120,
    )
    resp.raise_for_status()
    raw = resp.json()["choices"][0]["message"]["content"]
    return re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()


def run_for_universities(
    max_depth: int | None = None,
    max_pages: int | None = None,
    save_to_db: bool = True,
    summarize: bool = False,
    slugs: list[str] | None = None,
) -> dict[str, dict]:
    out_dir = DATA_DIR / "crawler"
    out_dir.mkdir(parents=True, exist_ok=True)
    results = {}

    with pg_db.get_conn() as conn:
        sources = pg_db.list_crawl_sources(conn, enabled_only=True)
    if slugs:
        wanted = {s.lower() for s in slugs}
        sources = [s for s in sources if s["slug"] in wanted]
    if not sources:
        sources = [
            {"slug": k, "name": k.upper(), "city": None, "start_url": v, "allowed_domains": [], "max_depth": 3, "max_pages": 30}
            for k, v in DEFAULT_TARGETS.items()
        ]

    for src in sources:
        slug = src["slug"]
        url = src["start_url"]
        eff_depth = max_depth if max_depth is not None else int(src.get("max_depth", 3))
        eff_pages = max_pages if max_pages is not None else int(src.get("max_pages", 30))
        allowed = src.get("allowed_domains") or []

        res = crawl_recursive(url, max_depth=eff_depth, max_pages=eff_pages, allowed_domains=allowed)
        if summarize:
            try:
                res["hades_summary"] = summarize_with_hades(res)
            except Exception as exc:
                res["hades_summary_error"] = str(exc)

        (out_dir / f"{slug}_recursive.json").write_text(
            json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        results[slug] = res

        if save_to_db:
            with pg_db.get_conn() as conn:
                pg_db.ensure_university_stub(conn, slug, src["name"], url, src.get("city"))
                pg_db.update_crawl_source_status(conn, slug, res["run_hash"], res["pages_count"], "ok")

            content_lines = [
                f"Рекурсивный обход {src['name']} ({url}, run_hash={res['run_hash']}, страниц={res['pages_count']}):",
                f"Emails: {', '.join(res['entities']['emails']) or '—'}",
                f"Телефоны: {', '.join(res['entities']['phones']) or '—'}",
                f"Коды направлений: {', '.join(res['entities']['codes']) or '—'}",
                "",
            ]
            for p in res["pages"]:
                if p.get("status") == "ok":
                    content_lines.append(f"[{p['depth']}] {p['title']} ({p['url']}) [hash={p['content_hash'][:12]}]")
                    content_lines.append(p.get("excerpt", "")[:500])
            section = {
                "university_slug": slug,
                "section_key": f"crawler_{slug}_recursive",
                "title": f"Рекурсивный обход сайта ({src['name']})",
                "content": "\n".join(content_lines),
                "source_url": url,
            }
            upsert_crawler_section(section)

    return results


def upsert_crawler_section(sec: dict) -> dict:
    """Upsert a single crawler section in admission_sections without deleting parser sections."""
    ts = pg_db.now_iso()
    h = pg_db.compute_hash(sec)
    with pg_db.get_conn() as conn:
        prev = conn.exec_driver_sql(
            "SELECT content_hash, last_changed_at FROM admission_sections WHERE university_slug = %s AND section_key = %s",
            (sec["university_slug"], sec["section_key"]),
        ).mappings().first()
        changed = (prev is None) or (prev["content_hash"] != h)
        last_changed = ts if changed else prev["last_changed_at"]
        conn.exec_driver_sql(
            """
            INSERT INTO admission_sections (
                university_slug, section_key, title, content, source_url,
                content_hash, data_changed, last_changed_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (university_slug, section_key) DO UPDATE SET
                title = EXCLUDED.title,
                content = EXCLUDED.content,
                source_url = EXCLUDED.source_url,
                content_hash = EXCLUDED.content_hash,
                data_changed = EXCLUDED.data_changed,
                last_changed_at = EXCLUDED.last_changed_at,
                updated_at = EXCLUDED.updated_at
            """,
            (
                sec["university_slug"],
                sec["section_key"],
                sec["title"],
                sec["content"],
                sec["source_url"],
                h,
                changed,
                last_changed,
                ts,
            ),
        )
    return {"section_key": sec["section_key"], "data_changed": changed}


def main() -> None:
    parser = argparse.ArgumentParser(description="Детерминированный рекурсивный краулер МГУ и СПбГУ.")
    parser.add_argument("--url", help="Конкретный стартовый URL (иначе — МГУ и СПбГУ)")
    parser.add_argument("--slug", action="append", help="Обойти только указанный slug из БД crawl_sources")
    parser.add_argument("--max-depth", type=int, default=None, help="Переопределить глубину рекурсии")
    parser.add_argument("--max-pages", type=int, default=None, help="Переопределить максимум страниц на сайт")
    parser.add_argument("--no-db", action="store_true", help="Не сохранять результат в PostgreSQL")
    parser.add_argument("--summarize", action="store_true", help="Добавить детерминированную сводку Hades-5.1.0 (seed=42)")
    args = parser.parse_args()

    if args.url:
        res = crawl_recursive(
            args.url,
            max_depth=args.max_depth if args.max_depth is not None else 3,
            max_pages=args.max_pages if args.max_pages is not None else 30,
        )
        print(json.dumps({"start_url": res["start_url"], "pages_count": res["pages_count"], "run_hash": res["run_hash"], "entities": res["entities"]}, ensure_ascii=False, indent=2))
        return

    results = run_for_universities(
        max_depth=args.max_depth,
        max_pages=args.max_pages,
        save_to_db=not args.no_db,
        summarize=args.summarize,
        slugs=args.slug,
    )
    for slug, res in results.items():
        print(f"{slug.upper()}: pages={res['pages_count']}, run_hash={res['run_hash']}, phones={res['entities']['phones']}, emails={res['entities']['emails']}")


if __name__ == "__main__":
    main()
