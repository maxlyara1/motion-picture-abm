"""Проверка чистоты кода: параметризация доменных констант и верификация литературы."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

SRC_DIR = Path(__file__).resolve().parents[1] / "src" / "media_abm"
SRC_FILES = sorted(SRC_DIR.rglob("*.py"))
ALLOWED_NUMERIC_LITERALS = {-1, 0, 1, 2, 0.5, 100, 1_000_000, -1.0, 0.0, 0.5, 1.0, 2.0, 100.0, 1_000_000.0}


def _find_disallowed_numeric_literals(py_file: Path) -> list[tuple[int, int, object]]:
    source = py_file.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(py_file))

    module_const_nodes = set()
    for stmt in tree.body:
        target_names = []
        if isinstance(stmt, ast.Assign):
            for t in stmt.targets:
                if isinstance(t, ast.Name):
                    target_names.append(t.id)
        elif isinstance(stmt, ast.AnnAssign):
            if isinstance(stmt.target, ast.Name):
                target_names.append(stmt.target.id)
        if any(name.isupper() for name in target_names):
            for child in ast.walk(stmt):
                module_const_nodes.add(child)

    offenders: list[tuple[int, int, object]] = []
    for node in ast.walk(tree):
        if node in module_const_nodes:
            continue
        if isinstance(node, ast.Constant):
            value = node.value
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float, complex)) and value not in ALLOWED_NUMERIC_LITERALS:
                offenders.append((node.lineno, node.col_offset, value))
    return offenders


def test_source_modules_exist() -> None:
    assert SRC_DIR.is_dir(), f"Не найдена директория исходников {SRC_DIR}"
    assert len(SRC_FILES) > 0, f"Не найдены .py файлы в {SRC_DIR}"


@pytest.mark.parametrize("py_file", SRC_FILES, ids=lambda p: str(p.relative_to(SRC_DIR)))
def test_no_magic_numbers(py_file: Path) -> None:
    offenders = _find_disallowed_numeric_literals(py_file)
    assert not offenders, (
        f"Обнаружены непараметризованные числовые литералы в {py_file.name}: {offenders}. "
        f"Допустимы только {sorted(ALLOWED_NUMERIC_LITERALS)} или константы уровня модуля."
    )


def test_peer_reviewed_literature_and_continuous_portfolio_profiles() -> None:
    root = Path(__file__).resolve().parents[1]
    lit = json.loads((root / "data" / "reference" / "literature_params.json").read_text(encoding="utf-8"))
    sources = lit["sources"]
    assert isinstance(sources, dict) and len(sources) > 0
    for src_id, citation in sources.items():
        assert (
            "https://doi.org/" in citation or "https://www.filmratings.com/" in citation
        ), f"Источник {src_id!r} должен иметь DOI рецензируемой публикации или официальный реестр MPA"

    def _walk_refs(node: object) -> None:
        if isinstance(node, dict):
            if "source" in node:
                assert node["source"] in sources, f"Неизвестный ключ источника {node['source']!r}"
                assert node.get("verified") in {"page", "code", "derived", "stylized", "page+code", "code+stylized"}
            if "corroborated_by" in node:
                corr = node["corroborated_by"]
                corr_list = [corr] if isinstance(corr, str) else list(corr)
                for cid in corr_list:
                    assert cid in sources, f"Неизвестный ключ подтверждающего источника {cid!r}"
            for val in node.values():
                _walk_refs(val)
        elif isinstance(node, list):
            for item in node:
                _walk_refs(item)

    for key, section in lit.items():
        if key not in {"_about", "sources"}:
            _walk_refs(section)

    enum_classes: set[str] = set()
    group_profile_fields: set[str] = set()
    for py_file in SRC_FILES:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                base_names = {
                    b.id if isinstance(b, ast.Name) else b.attr
                    for b in node.bases
                    if isinstance(b, (ast.Name, ast.Attribute))
                }
                if "Enum" in base_names:
                    enum_classes.add(node.name)
                if node.name == "GroupProfile":
                    group_profile_fields = {
                        stmt.target.id
                        for stmt in node.body
                        if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name)
                    }

    assert enum_classes == {"Role", "Stage"}
    assert {
        "n_top100",
        "budget_ln_mean",
        "budget_ln_sd",
        "budget_median",
        "genre_hhi",
        "attribute_counts",
    } <= group_profile_fields
