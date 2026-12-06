"""Проверка SSOT-экспорта и полноты кликабельных цитат из литературы на интерактивном сайте."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SITE_DIR = REPO_ROOT / "site"
DATA_JS = SITE_DIR / "data.js"
INDEX_HTML = SITE_DIR / "index.html"
EXPORT_SCRIPT = REPO_ROOT / "scripts" / "export_site_data.py"
FORBIDDEN_TYPO_RE = re.compile(r"[—–«»“”→…ёЁ]")


def _load_site_data() -> dict:
    raw = DATA_JS.read_text(encoding="utf-8").strip()
    prefix = "window.ABM_SITE_DATA = "
    assert raw.startswith(prefix) and raw.endswith(";"), "Неожиданный формат site/data.js"
    return json.loads(raw[len(prefix) : -1])


def test_export_site_data_and_all_pdf_badges_resolve_to_citations() -> None:
    proc = subprocess.run(
        [sys.executable, str(EXPORT_SCRIPT)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"export_site_data.py завершился с ошибкой:\n{proc.stdout}\n{proc.stderr}"

    payload = _load_site_data()
    rp = payload["reference_params"]
    citations = rp.get("pdf_citations")
    assert isinstance(citations, dict) and len(citations) >= 8

    # 1. Каждая запись в pdf_citations полна и не содержит запрещенной типографики
    for cid, cit in citations.items():
        assert cit.get("id") == cid
        assert cit.get("source_type") in {"Книга", "Статья"}
        assert isinstance(cit.get("bibliographic"), str) and cit["bibliographic"].strip()
        assert isinstance(cit.get("location"), str) and cit["location"].strip()
        assert isinstance(cit.get("url"), str) and cit["url"].startswith("https://doi.org/")
        assert isinstance(cit.get("scholar_url"), str) and cit["scholar_url"].startswith(
            "https://scholar.google.com/scholar?q="
        )
        quotes = cit.get("quotes") or []
        table = cit.get("table_excerpt")
        has_quotes = isinstance(quotes, list) and len(quotes) > 0 and all(
            isinstance(q, dict) and isinstance(q.get("text"), str) and q["text"].strip() for q in quotes
        )
        has_table = (
            isinstance(table, dict)
            and bool(str(table.get("title") or "").strip())
            and isinstance(table.get("columns"), list)
            and len(table["columns"]) >= 2
            and isinstance(table.get("rows"), list)
            and len(table["rows"]) >= 2
            and all(len(r) == len(table["columns"]) for r in table["rows"])
        )
        assert has_quotes or has_table, f"Цитата {cid!r} должна иметь непустые quotes или table_excerpt"
        serialized = json.dumps(cit, ensure_ascii=False)
        assert not FORBIDDEN_TYPO_RE.findall(serialized), f"Запрещенные символы в цитате {cid!r}"

    # 2. Каждый бейдж Литература на всем сайте привязан к существующей цитате
    referenced_ids: set[str] = set()
    lit_items_checked = 0

    for block_id, items in rp["producer_blocks"].items():
        for item in items:
            if "Литература" in (item.get("badges") or []):
                cid = item.get("citation_id")
                assert cid in citations, f"Блок {block_id!r}, параметр {item.get('key')!r}: нет цитаты {cid!r}"
                referenced_ids.add(cid)
                lit_items_checked += 1

    for row in rp["global_market_params"]:
        if "Литература" in (row.get("badges") or []):
            cid = row.get("citation_id")
            assert cid in citations, f"Глобальный параметр {row.get('param')!r}: нет цитаты {cid!r}"
            referenced_ids.add(cid)
            lit_items_checked += 1

    for row in rp["v1_stub_params"]:
        if "Литература" in (row.get("badges") or []):
            cid = row.get("citation_id")
            assert cid in citations, f"Параметр заглушки {row.get('key')!r}: нет цитаты {cid!r}"
            referenced_ids.add(cid)
            lit_items_checked += 1

    milestones_cid = rp["meta"].get("vogel_milestones_citation_id")
    assert milestones_cid in citations, f"Сводная таблица вех Vogel: нет цитаты {milestones_cid!r}"
    referenced_ids.add(milestones_cid)
    lit_items_checked += 1

    assert lit_items_checked == 14, f"Ожидалось 14 бейджей Литература на сайте, проверено {lit_items_checked}"
    assert referenced_ids == set(citations.keys()), (
        f"Неиспользуемые цитаты в pdf_citations: {sorted(set(citations.keys()) - referenced_ids)!r}"
    )

    legend_badges = {row["badge"] for row in rp["verification_legend"]}
    assert legend_badges == {"Литература", "Код", "Подбор по данным", "Допущение"}

    # 3. Автоматический cache-busting в site/index.html совпадает с SHA-256 файлов
    html_text = INDEX_HTML.read_text(encoding="utf-8")
    for asset in ("styles.css", "data.js", "app.js"):
        expected_hash = hashlib.sha256((SITE_DIR / asset).read_bytes()).hexdigest()[:8]
        assert f"./{asset}?v={expected_hash}" in html_text, (
            f"Устаревший cache-busting хэш для {asset} в site/index.html (ожидался {expected_hash})"
        )
