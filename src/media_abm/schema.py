"""Рендерер архитектурных диаграмм модели производителя и методологии кинорынка V.1-V.3."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse, FancyArrowPatch, FancyBboxPatch
from matplotlib.path import Path as MplPath

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA_PATH = ROOT / "docs" / "figures" / "producer_agent_schema.png"
DEFAULT_SCHEMES_DIR = ROOT / "docs" / "schemes"

SCHEMA_DPI = 220
FIG_SIZE = (16.8, 11.0)
CANVAS_X_LIMIT = (0.0, 168.0)
CANVAS_Y_LIMIT = (0.0, 110.0)

DEFAULT_THEME = "light"

THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#0F172A",
        "ink_title": "#F8FAFC",
        "ink_body": "#CBD5E1",
        "ink_muted": "#94A3B8",
        "card_face": "#1E293B",
        "slate_face": "#162032",
        "slate_edge": "#64748B",
        "slate_title": "#CBD5E1",
        "sched_edge": "#94A3B8",
        "company_edge": "#818CF8",
        "emerald_face": "#0F2622",
        "emerald_edge": "#34D399",
        "emerald_title": "#34D399",
        "amber_face": "#261E11",
        "amber_edge": "#FBBF24",
        "amber_title": "#FBBF24",
        "blue_face": "#132238",
        "blue_edge": "#38BDF8",
        "blue_title": "#38BDF8",
        "sky_face": "#14243D",
        "sky_edge": "#60A5FA",
        "teal_edge": "#2DD4BF",
        "violet_face": "#1D1833",
        "violet_edge": "#C084FC",
        "violet_title": "#C084FC",
        "danger_face": "#2C161B",
        "danger_edge": "#F87171",
        "gov_face": "#2B1B12",
        "gov_edge": "#FB923C",
    },
    "light": {
        "bg": "#F8FAFC",
        "ink_title": "#0F172A",
        "ink_body": "#1E293B",
        "ink_muted": "#475569",
        "card_face": "#FFFFFF",
        "slate_face": "#F1F5F9",
        "slate_edge": "#64748B",
        "slate_title": "#334155",
        "sched_edge": "#475569",
        "company_edge": "#4F46E5",
        "emerald_face": "#ECFDF5",
        "emerald_edge": "#059669",
        "emerald_title": "#065F46",
        "amber_face": "#FFFBEB",
        "amber_edge": "#D97706",
        "amber_title": "#92400E",
        "blue_face": "#EFF6FF",
        "blue_edge": "#2563EB",
        "blue_title": "#1E40AF",
        "sky_face": "#F0F9FF",
        "sky_edge": "#0284C7",
        "teal_edge": "#0D9488",
        "violet_face": "#F5F3FF",
        "violet_edge": "#7C3AED",
        "violet_title": "#5B21B6",
        "danger_face": "#FEF2F2",
        "danger_edge": "#DC2626",
        "gov_face": "#FEE2E2",
        "gov_edge": "#991B1B",
    },
}

CARD_FACE = "card_face"
ARROW_LABEL_PAD = 0.3

HEADER_TITLE_X = 84.0
HEADER_TITLE_Y = 106.0
HEADER_SUBTITLE_X = 84.0
HEADER_SUBTITLE_Y = 102.2
HEADER_TITLE_SIZE = 18.5
HEADER_SUBTITLE_SIZE = 11.2
SECTION_TITLE_SIZE = 9.6
BOX_TITLE_SIZE = 11.0
BOX_BODY_SIZE = 9.2
ARROW_LABEL_SIZE = 9.2
PILL_TITLE_SIZE = 10.2
PILL_BODY_SIZE = 8.9

Z_CONTAINER = 1
Z_BOX = 2
Z_TEXT = 3
Z_ARROW = 4
Z_LABEL = 5

CONTAINER_ROUND = 1.6
BOX_ROUND = 1.2
PILL_ROUND = 1.0
CONTAINER_LW = 1.6
BOX_LW = 1.5
PILL_LW = 1.2
ARROW_LW = 2.0
MUTATION_SCALE = 15.0
PAD_ZERO = 0.0
HEADER_TITLE_OFFSET_Y = 2.4
BOX_TITLE_PAD_TOP = 1.5
BOX_BODY_PAD_GAP = 2.8
PILL_TITLE_PAD_TOP = 1.0
PILL_BODY_PAD_GAP = 2.4
TEXT_LINE_SPACING = 1.28

CONTAINERS = (
    {
        "x": 3.0,
        "y": 45.0,
        "w": 47.0,
        "h": 53.0,
        "title": "1. ВХОДЫ И РЕСУРСЫ КОМПАНИИ",
        "face": "slate_face",
        "edge": "slate_edge",
        "title_color": "slate_title",
        "linestyle": "--",
    },
    {
        "x": 58.0,
        "y": 45.0,
        "w": 52.0,
        "h": 53.0,
        "title": "2. ВНУТРЕННИЙ ЦИКЛ ПРОИЗВОДИТЕЛЯ",
        "face": "emerald_face",
        "edge": "emerald_edge",
        "title_color": "emerald_title",
        "linestyle": "-",
    },
    {
        "x": 118.0,
        "y": 45.0,
        "w": 47.0,
        "h": 53.0,
        "title": "3. РЕЛИЗ И ЭКОНОМИКА КОМПАНИИ",
        "face": "amber_face",
        "edge": "amber_edge",
        "title_color": "amber_title",
        "linestyle": "-",
    },
    {
        "x": 3.0,
        "y": 16.2,
        "w": 162.0,
        "h": 21.2,
        "title": "4. КОНТУР ОБРАТНОЙ СВЯЗИ ЗРИТЕЛЕЙ (ЭТАП V2)",
        "face": "blue_face",
        "edge": "blue_edge",
        "title_color": "blue_title",
        "linestyle": "--",
    },
    {
        "x": 3.0,
        "y": 2.0,
        "w": 162.0,
        "h": 11.6,
        "title": "ЗАДЕЛ ПОСЛЕ БАЗОВОГО ПРОТОТИПА V1: НАСТРОЙКА СРОКОВ ПРОИЗВОДСТВА И СЕТКИ РЕЛИЗА РАСШИРЯЕТ ЯДРО НА ТВ И СТРИМИНГИ",
        "face": "violet_face",
        "edge": "violet_edge",
        "title_color": "violet_title",
        "linestyle": "-",
    },
)

BOXES = (
    # Колонка 1: Входы и ресурсы
    {
        "x": 5.0,
        "y": 80.2,
        "w": 43.0,
        "h": 12.2,
        "title": "Капитал и бюджет",
        "body": "Собственный резерв компании и лимит\nзатрат на запуск новых проектов",
        "edge": "company_edge",
        "face": CARD_FACE,
    },
    {
        "x": 5.0,
        "y": 61.5,
        "w": 43.0,
        "h": 15.8,
        "title": "Пул талантов",
        "body": "Актеры (доверие зрителей), режиссер\n(жанровая репутация), опц. сценаристы\nОдин человек занят на одном проекте",
        "edge": "company_edge",
        "face": CARD_FACE,
    },
    {
        "x": 5.0,
        "y": 47.0,
        "w": 43.0,
        "h": 11.8,
        "title": "Ресурс съемочной группы",
        "body": "Масштаб проекта: операторы, свет,\nзвук, декорации и массовка",
        "edge": "company_edge",
        "face": CARD_FACE,
    },
    # Колонка 2: Внутренний цикл производителя
    {
        "x": 60.0,
        "y": 80.2,
        "w": 48.0,
        "h": 12.2,
        "title": "Отбор проекта и сборка команды",
        "body": "Заявка задает бюджет и жанры; наем свободной\nкоманды и подбор тропов под жанры и команду",
        "edge": "emerald_edge",
        "face": CARD_FACE,
    },
    {
        "x": 60.0,
        "y": 61.5,
        "w": 48.0,
        "h": 15.8,
        "title": "Вектор медиапродукта",
        "body": "Жанры, сюжетные тропы, возрастной рейтинг,\nсостав команды и бюджет проекта\n+ случайная составляющая восприятия",
        "edge": "emerald_edge",
        "face": CARD_FACE,
    },
    {
        "x": 60.0,
        "y": 47.0,
        "w": 48.0,
        "h": 11.8,
        "title": "Стадии производства",
        "body": "Подготовка -> съемки -> постпродакшн\nСроки съемок имеют случайный разброс",
        "edge": "emerald_edge",
        "face": CARD_FACE,
    },
    # Колонка 3: Релиз и экономика компании
    {
        "x": 120.0,
        "y": 80.2,
        "w": 43.0,
        "h": 12.2,
        "title": "Сетка релиза (52 недели)",
        "body": "Сезонные пики лета и праздников,\nвыбор окна с учетом конкуренции",
        "edge": "amber_edge",
        "face": CARD_FACE,
    },
    {
        "x": 120.0,
        "y": 61.5,
        "w": 43.0,
        "h": 15.8,
        "title": "Выход продукта и касса",
        "body": "(в v1 - заглушка проката)\nЕдиный ID для стыковки с дистрибуцией\nПервичный кинопрокат + отложенные\nокна домашнего видео и платного ТВ",
        "edge": "amber_edge",
        "face": CARD_FACE,
    },
    {
        "x": 120.0,
        "y": 47.0,
        "w": 43.0,
        "h": 11.8,
        "title": "Обновление капитала",
        "body": "Расходы на выпуск и приток выручки\nПри уходе в минус - банкротство\nи возврат талантов в общий пул",
        "edge": "danger_edge",
        "face": "danger_face",
    },
    # Контур 4: Обратная связь зрителей (справа налево)
    {
        "x": 114.5,
        "y": 18.2,
        "w": 48.5,
        "h": 14.4,
        "title": "1. Оценка медиапродукта",
        "body": "Зрители смотрят вышедший фильм и\nсначала оценивают сам продукт\n(жанр, сюжет, впечатления, сарафан)",
        "edge": "blue_edge",
        "face": CARD_FACE,
    },
    {
        "x": 59.7,
        "y": 18.2,
        "w": 48.6,
        "h": 14.4,
        "title": "2. Сдвиг отношения аудитории",
        "body": "От оценки продукта зрители обновляют\nдоверие и репутацию актеров,\nрежиссера и самой компании",
        "edge": "violet_edge",
        "face": CARD_FACE,
    },
    {
        "x": 5.0,
        "y": 18.2,
        "w": 48.5,
        "h": 14.4,
        "title": "3. Возврат на вход цикла",
        "body": "Обновленные оценки доверия и репутации\nвозвращаются в пул талантов и влияют\nна запуск следующих проектов",
        "edge": "violet_edge",
        "face": CARD_FACE,
    },
)

# Прямые стрелки внутри блоков и между контурами
STRAIGHT_ARROWS = (
    # Внутри колонки 2 (сверху вниз)
    {"p0": (84.0, 80.2), "p1": (84.0, 77.3), "color": "emerald_edge"},
    {"p0": (84.0, 61.5), "p1": (84.0, 58.8), "color": "emerald_edge"},
    # Внутри колонки 3 (сверху вниз)
    {"p0": (141.5, 80.2), "p1": (141.5, 77.3), "color": "amber_edge"},
    {"p0": (141.5, 61.5), "p1": (141.5, 58.8), "color": "amber_edge"},
    # Внутри контура 4 (справа налево)
    {"p0": (114.5, 25.4), "p1": (108.3, 25.4), "color": "blue_edge"},
    {"p0": (59.7, 25.4), "p1": (53.5, 25.4), "color": "violet_edge"},
    # Вертикальный выход из контура 3 в контур 4 (в чистом зазоре между рамками)
    {"p0": (141.5, 45.0), "p1": (141.5, 37.4), "color": "blue_edge"},
    # Вертикальный возврат из контура 4 в контур 1 (в чистом зазоре между рамками)
    {"p0": (26.5, 37.4), "p1": (26.5, 45.0), "color": "violet_edge"},
)

# Ортогональные шины в чистых коридорах между колонками
ORTHOGONAL_SEGMENTS = (
    # Сборная шина входов (Колонка 1 -> Колонка 2, ствол x=54.0)
    {"xs": (48.0, 54.0), "ys": (86.3, 86.3), "color": "company_edge"},
    {"xs": (48.0, 54.0), "ys": (69.4, 69.4), "color": "company_edge"},
    {"xs": (48.0, 54.0), "ys": (52.9, 52.9), "color": "company_edge"},
    {"xs": (54.0, 54.0), "ys": (52.9, 86.3), "color": "company_edge"},
    # Выход готового продукта (Колонка 2 низ -> Колонка 3 верх, ствол x=114.0)
    {"xs": (108.0, 114.0), "ys": (52.9, 52.9), "color": "emerald_edge"},
    {"xs": (114.0, 114.0), "ys": (52.9, 86.3), "color": "emerald_edge"},
)

ORTHOGONAL_HEADS = (
    {"p0": (54.0, 86.3), "p1": (60.0, 86.3), "color": "company_edge"},
    {"p0": (114.0, 86.3), "p1": (120.0, 86.3), "color": "emerald_edge"},
)

ARROW_LABELS = (
    {"x": 114.0, "y": 69.5, "text": "готовый\nпродукт", "color": "emerald_title", "ha": "center"},
    {"x": 139.0, "y": 41.2, "text": "релиз и прокат", "color": "blue_title", "ha": "right"},
    {"x": 29.0, "y": 41.2, "text": "обновленное доверие и репутация", "color": "violet_title", "ha": "left"},
)

BOTTOM_PILLS = (
    {
        "x": 5.0,
        "y": 3.1,
        "w": 50.0,
        "h": 6.2,
        "title": "Кинопроизводство (прототип v1)",
        "body": "Цикл ~9-12 мес., сетка 52 недели, прокат + видео/ТВ",
        "edge": "emerald_edge",
    },
    {
        "x": 59.0,
        "y": 3.1,
        "w": 50.0,
        "h": 6.2,
        "title": "Телесериалы",
        "body": "Эфирный сезон сентябрь-июнь и летняя пауза",
        "edge": "sky_edge",
    },
    {
        "x": 113.0,
        "y": 3.1,
        "w": 50.0,
        "h": 6.2,
        "title": "Стриминги и видеохостинги",
        "body": "Гибкий выпуск без залов, привязка к автору",
        "edge": "violet_edge",
    },
)


def _resolve_palette(theme: str) -> dict[str, str]:
    if theme not in THEMES:
        supported = ", ".join(sorted(THEMES))
        raise ValueError(f"Неизвестная тема диаграмм {theme!r}. Допустимы: {supported}")
    return THEMES[theme]


def _draw_box(
    ax: plt.Axes,
    spec: dict,
    palette: dict[str, str],
    title_size: float,
    body_size: float,
    round_pad: float,
    lw: float,
    title_pad_top: float,
    body_pad_gap: float,
) -> None:
    patch = FancyBboxPatch(
        (spec["x"], spec["y"]),
        spec["w"],
        spec["h"],
        boxstyle=f"round,pad={PAD_ZERO},rounding_size={round_pad}",
        facecolor=palette[spec["face"]],
        edgecolor=palette[spec["edge"]],
        linewidth=lw,
        zorder=Z_BOX,
    )
    ax.add_patch(patch)
    cx = spec["x"] + spec["w"] * 0.5
    ty = spec["y"] + spec["h"] - title_pad_top
    ax.text(
        cx,
        ty,
        spec["title"],
        ha="center",
        va="top",
        fontsize=title_size,
        fontweight="bold",
        color=palette["ink_title"],
        zorder=Z_TEXT,
    )
    by = ty - body_pad_gap
    ax.text(
        cx,
        by,
        spec["body"],
        ha="center",
        va="top",
        fontsize=body_size,
        color=palette["ink_body"],
        linespacing=TEXT_LINE_SPACING,
        zorder=Z_TEXT,
    )


def render_producer_schema(
    out_path: Path = DEFAULT_SCHEMA_PATH,
    theme: str = DEFAULT_THEME,
) -> Path:
    """Рендерит схему агента Производитель медиапродукта в PNG высокого разрешения."""
    palette = _resolve_palette(theme)
    bg_color = palette["bg"]

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=FIG_SIZE, dpi=SCHEMA_DPI)
    fig.patch.set_facecolor(bg_color)
    ax.set_facecolor(bg_color)
    ax.set_xlim(*CANVAS_X_LIMIT)
    ax.set_ylim(*CANVAS_Y_LIMIT)
    ax.axis("off")

    ax.text(
        HEADER_TITLE_X,
        HEADER_TITLE_Y,
        'Схема агента "Производитель медиапродукта"',
        ha="center",
        va="center",
        fontsize=HEADER_TITLE_SIZE,
        fontweight="bold",
        color=palette["ink_title"],
    )
    ax.text(
        HEADER_SUBTITLE_X,
        HEADER_SUBTITLE_Y,
        "Входы компании, внутренний цикл производства, сетка релиза и обратная связь зрителей",
        ha="center",
        va="center",
        fontsize=HEADER_SUBTITLE_SIZE,
        color=palette["ink_muted"],
    )

    for c in CONTAINERS:
        panel = FancyBboxPatch(
            (c["x"], c["y"]),
            c["w"],
            c["h"],
            boxstyle=f"round,pad={PAD_ZERO},rounding_size={CONTAINER_ROUND}",
            facecolor=palette[c["face"]],
            edgecolor=palette[c["edge"]],
            linewidth=CONTAINER_LW,
            linestyle=c["linestyle"],
            zorder=Z_CONTAINER,
        )
        ax.add_patch(panel)
        ax.text(
            c["x"] + c["w"] * 0.5,
            c["y"] + c["h"] - HEADER_TITLE_OFFSET_Y,
            c["title"],
            ha="center",
            va="center",
            fontsize=SECTION_TITLE_SIZE,
            fontweight="bold",
            color=palette[c["title_color"]],
            zorder=Z_BOX,
        )

    for b in BOXES:
        _draw_box(ax, b, palette, BOX_TITLE_SIZE, BOX_BODY_SIZE, BOX_ROUND, BOX_LW, BOX_TITLE_PAD_TOP, BOX_BODY_PAD_GAP)

    for p in BOTTOM_PILLS:
        pill = {**p, "face": CARD_FACE}
        _draw_box(
            ax, pill, palette, PILL_TITLE_SIZE, PILL_BODY_SIZE, PILL_ROUND, PILL_LW, PILL_TITLE_PAD_TOP, PILL_BODY_PAD_GAP
        )

    for seg in ORTHOGONAL_SEGMENTS:
        ax.plot(
            seg["xs"],
            seg["ys"],
            color=palette[seg["color"]],
            linewidth=ARROW_LW,
            solid_capstyle="round",
            solid_joinstyle="round",
            zorder=Z_ARROW,
        )

    for arr in (*STRAIGHT_ARROWS, *ORTHOGONAL_HEADS):
        patch = FancyArrowPatch(
            arr["p0"],
            arr["p1"],
            arrowstyle="-|>",
            mutation_scale=MUTATION_SCALE,
            linewidth=ARROW_LW,
            color=palette[arr["color"]],
            shrinkA=PAD_ZERO,
            shrinkB=PAD_ZERO,
            zorder=Z_ARROW,
        )
        ax.add_patch(patch)

    for lbl in ARROW_LABELS:
        ax.text(
            lbl["x"],
            lbl["y"],
            lbl["text"],
            ha=lbl["ha"],
            va="center",
            fontsize=ARROW_LABEL_SIZE,
            fontweight="bold",
            color=palette[lbl["color"]],
            bbox={"boxstyle": f"round,pad={ARROW_LABEL_PAD}", "facecolor": bg_color, "edgecolor": "none"},
            zorder=Z_LABEL,
        )

    fig.savefig(target, dpi=SCHEMA_DPI, bbox_inches="tight", facecolor=bg_color)
    plt.close(fig)
    return target


METH_DPI = 220
METH_NODE_ROUND = 1.2
METH_PANEL_ROUND = 1.5
METH_NODE_LW = 1.6
METH_PANEL_LW = 1.4
METH_ARROW_LW = 1.85
METH_ARROW_MUTATION = 14.0
METH_TITLE_SIZE = 17.0
METH_SUBTITLE_SIZE = 10.6
METH_NODE_SIZE = 10.2
METH_VNODE_SIZE = 9.4
METH_LABEL_SIZE = 9.0
METH_NOTE_TITLE_SIZE = 9.8
METH_NOTE_BODY_SIZE = 9.1
METH_LEGEND_SIZE = 8.6
METH_LEGEND_LINE_LEN = 3.2
METH_LEGEND_TEXT_GAP = 1.1
METH_NOTE_PAD_X = 2.2
METH_NOTE_TITLE_OFFSET_Y = 2.0
METH_NOTE_FIRST_OFFSET_Y = 5.2
METH_NOTE_ROW_STEP_Y = 3.5
METH_SIDE_NOTE_FIRST_OFFSET_Y = 7.4
METH_SIDE_NOTE_STEP_Y = 8.6
METH_LBOX_TITLE_OFFSET_Y = 1.6
METH_BADGE_PAD = 0.24
METH_ROTATE_90 = 90.0
METH_BEZIER_CODES_3 = (MplPath.MOVETO, MplPath.CURVE3, MplPath.CURVE3)
METH_BEZIER_CODES_4 = (MplPath.MOVETO, MplPath.CURVE4, MplPath.CURVE4, MplPath.CURVE4)
METH_POLY_CODES_3 = (MplPath.MOVETO, MplPath.LINETO, MplPath.LINETO)

C_COMPANY = "company_edge"
C_SET_EDGE = "emerald_edge"
C_SET_FACE = "emerald_face"
C_DIST_EDGE = "amber_edge"
C_DIST_FACE = "amber_face"
C_THEATER = "teal_edge"
C_IND_EDGE = "sky_edge"
C_IND_FACE = "sky_face"
C_AUD_EDGE = "blue_edge"
C_AUD_FACE = "blue_face"
C_MEDIA_EDGE = "violet_edge"
C_MEDIA_FACE = "violet_face"
C_REG_EDGE = "danger_edge"
C_REG_FACE = "danger_face"
C_GOV_EDGE = "gov_edge"
C_GOV_FACE = "gov_face"
C_SCHED_EDGE = "sched_edge"
C_SCHED_FACE = "slate_face"
C_MONEY = "amber_edge"
C_PANEL_EDGE = "slate_edge"
C_PANEL_TITLE = "slate_title"

METHODOLOGY_V1_SPEC = {
    "filename": "methodology_v1.png",
    "figsize": (16.0, 8.8),
    "xlim": (0.0, 160.0),
    "ylim": (0.0, 88.0),
    "title": "Методология кинобизнеса: схема V.1",
    "subtitle": "Базовая линейная цепочка: производство, дистрибуция, кинотеатр и зрители",
    "title_pos": (80.0, 83.8),
    "subtitle_pos": (80.0, 79.8),
    "nodes": (
        {"kind": "box", "x": 7.0, "y": 56.0, "w": 26.0, "h": 12.0, "label": "Компания 1", "face": CARD_FACE, "edge": C_COMPANY},
        {"kind": "box", "x": 43.0, "y": 56.0, "w": 22.0, "h": 12.0, "label": "set of films", "face": C_SET_FACE, "edge": C_SET_EDGE},
        {"kind": "box", "x": 75.0, "y": 56.0, "w": 28.0, "h": 12.0, "label": "Дистрибьютор 1", "face": C_DIST_FACE, "edge": C_DIST_EDGE},
        {"kind": "oval", "cx": 20.0, "cy": 23.0, "w": 28.0, "h": 14.0, "label": "НАРОД", "face": C_AUD_FACE, "edge": C_AUD_EDGE},
        {"kind": "box", "x": 75.0, "y": 17.0, "w": 28.0, "h": 12.0, "label": "Кинотеатр 1", "face": CARD_FACE, "edge": C_THEATER},
    ),
    "arrows": (
        {"p0": (33.0, 62.0), "p1": (43.0, 62.0), "color": C_SET_EDGE},
        {"p0": (65.0, 62.0), "p1": (75.0, 62.0), "color": C_SET_EDGE},
        {"p0": (85.0, 56.0), "p1": (85.0, 29.0), "color": C_SET_EDGE},
        {"p0": (93.0, 29.0), "p1": (93.0, 56.0), "color": C_MONEY},
        {"p0": (75.0, 26.5), "p1": (26.0, 56.0), "rad": -0.14, "color": C_MONEY},
        {"p0": (34.0, 23.0), "p1": (75.0, 23.0), "color": C_AUD_EDGE},
        {"p0": (20.0, 30.0), "p1": (20.0, 56.0), "color": C_AUD_EDGE},
    ),
    "paths": (),
    "labels": (
        {"x": 96.5, "y": 42.5, "text": "$", "color": C_MONEY},
        {"x": 51.4, "y": 41.2, "text": "$", "color": C_MONEY},
        {"x": 14.2, "y": 43.0, "text": "review", "color": C_AUD_EDGE},
    ),
    "side_notes": {
        "x": 111.0,
        "y": 15.0,
        "w": 45.0,
        "h": 55.0,
        "title": "Возможная доработка",
        "items": (
            "- Разные комбинации\n  функциональных блоков",
            "- Влияние числа каналов\n  на сегментацию рынка",
            "- Региональные деления",
            "- Степень сегментации\n  потребителя",
            "- Независимые компании,\n  дистрибьюторы и кинотеатры",
        ),
    },
    "bottom_notes": None,
    "legend_box": None,
    "legend": (
        {"x": 12.0, "y": 5.5, "color": C_SET_EDGE, "label": "Поток фильмов"},
        {"x": 45.0, "y": 5.5, "color": C_MONEY, "label": "Денежные потоки ($)"},
        {"x": 85.0, "y": 5.5, "color": C_AUD_EDGE, "label": "Зрители и отзывы (review)"},
    ),
}

METHODOLOGY_V2_SPEC = {
    "filename": "methodology_v2.png",
    "figsize": (17.6, 11.4),
    "xlim": (0.0, 176.0),
    "ylim": (0.0, 114.0),
    "title": "Методология кинобизнеса: схема V.2",
    "subtitle": "Олигополия, независимый прокат, центральный регулятор и репутация студий",
    "title_pos": (88.0, 110.2),
    "subtitle_pos": (88.0, 106.4),
    "nodes": (
        {"kind": "box", "x": 8.0, "y": 87.0, "w": 27.0, "h": 11.0, "label": "Компания 1", "face": CARD_FACE, "edge": C_COMPANY},
        {"kind": "box", "x": 8.0, "y": 24.0, "w": 29.0, "h": 11.0, "label": "Кинокомпания 2", "face": CARD_FACE, "edge": C_COMPANY},
        {"kind": "vbox", "x": 49.0, "y": 82.0, "w": 8.0, "h": 20.0, "label": "set of movies", "face": C_SET_FACE, "edge": C_SET_EDGE},
        {"kind": "vbox", "x": 49.0, "y": 21.0, "w": 8.0, "h": 20.0, "label": "set of movies", "face": C_SET_FACE, "edge": C_SET_EDGE},
        {"kind": "box", "x": 43.0, "y": 56.0, "w": 20.0, "h": 14.0, "label": "Regulator", "face": C_REG_FACE, "edge": C_REG_EDGE},
        {"kind": "box", "x": 88.0, "y": 87.0, "w": 30.0, "h": 11.0, "label": "Дистрибьютор 1", "face": C_DIST_FACE, "edge": C_DIST_EDGE},
        {"kind": "box", "x": 88.0, "y": 67.0, "w": 27.0, "h": 10.0, "label": "Кинотеатр 1", "face": CARD_FACE, "edge": C_THEATER},
        {"kind": "box", "x": 128.0, "y": 67.0, "w": 28.0, "h": 10.0, "label": "Независимый", "face": C_IND_FACE, "edge": C_IND_EDGE},
        {"kind": "oval", "cx": 118.0, "cy": 54.5, "w": 34.0, "h": 11.0, "label": "Потребитель", "face": C_AUD_FACE, "edge": C_AUD_EDGE},
        {"kind": "box", "x": 104.0, "y": 34.0, "w": 28.0, "h": 9.5, "label": "Кинотеатр 2", "face": CARD_FACE, "edge": C_THEATER},
        {"kind": "box", "x": 82.0, "y": 21.0, "w": 30.0, "h": 9.5, "label": "Дистрибьютор 2", "face": C_DIST_FACE, "edge": C_DIST_EDGE},
    ),
    "arrows": (
        # Производство -> пакеты -> дистрибьюторы
        {"p0": (35.0, 92.5), "p1": (49.0, 92.5), "color": C_SET_EDGE},
        {"p0": (57.0, 92.5), "p1": (88.0, 92.5), "color": C_SET_EDGE},
        {"p0": (37.0, 29.5), "p1": (49.0, 29.5), "color": C_SET_EDGE},
        {"p0": (57.0, 25.8), "p1": (82.0, 25.8), "color": C_SET_EDGE},
        # Контур регулятора (от компаний и пакетов)
        {"p0": (29.0, 87.0), "p1": (43.0, 66.5), "rad": 0.14, "color": C_REG_EDGE},
        {"p0": (53.0, 82.0), "p1": (53.0, 70.0), "color": C_REG_EDGE},
        {"p0": (30.0, 35.0), "p1": (43.0, 59.5), "rad": -0.14, "color": C_REG_EDGE},
        {"p0": (53.0, 41.0), "p1": (53.0, 56.0), "color": C_REG_EDGE},
        # Две раздельные дуги между Regulator и Дистрибьютор 1
        {"p0": (62.0, 70.0), "p1": (88.0, 88.2), "rad": -0.15, "color": C_REG_EDGE},
        {"p0": (88.0, 90.8), "p1": (58.0, 70.0), "rad": 0.16, "color": C_MONEY},
        # Regulator -> Дистрибьютор 2
        {"p0": (60.0, 56.0), "p1": (82.0, 28.5), "rad": 0.15, "color": C_REG_EDGE},
        # Дистрибьютор 1 -> Кинотеатр 1 (вниз) и обратно $ (вверх) + Независимый
        {"p0": (98.0, 87.0), "p1": (98.0, 77.0), "color": C_SET_EDGE},
        {"p0": (105.0, 77.0), "p1": (105.0, 87.0), "color": C_MONEY},
        {"p0": (118.0, 92.5), "p1": (142.0, 77.0), "rad": -0.25, "color": C_SET_EDGE},
        # Потребитель -> Кинотеатр 1, Независимый, Кинотеатр 2 ($)
        {"p0": (107.0, 58.7), "p1": (101.5, 67.0), "color": C_MONEY},
        {"p0": (129.0, 58.7), "p1": (136.5, 67.0), "color": C_MONEY},
        {"p0": (118.0, 49.0), "p1": (118.0, 43.5), "color": C_MONEY},
    ),
    "paths": (
        # Дистрибьютор 2 -> Кинотеатр 2 (Г-образная стрелка как на листе)
        {"verts": ((112.0, 27.5), (121.0, 27.5), (121.0, 34.0)), "codes": METH_POLY_CODES_3, "color": C_SET_EDGE, "style": "-|>"},
        # Дистрибьютор 2 -> Независимый (внутренняя правая дуга)
        {"verts": ((112.0, 24.8), (156.0, 25.0), (159.0, 54.0), (146.5, 67.0)), "codes": METH_BEZIER_CODES_4, "color": C_SET_EDGE, "style": "-|>"},
        # Независимый -> Дистрибьютор 2 (внешняя правая дуга, $)
        {"verts": ((151.5, 67.0), (171.0, 52.0), (168.0, 17.0), (112.0, 22.2)), "codes": METH_BEZIER_CODES_4, "color": C_MONEY, "style": "-|>"},
        # Потребитель -> Reputation (общая плавная дуга под Regulator) -> Компания 1 и Кинокомпания 2
        {"verts": ((102.0, 52.6), (74.0, 44.5), (34.0, 46.5), (22.0, 59.5)), "codes": METH_BEZIER_CODES_4, "color": C_MEDIA_EDGE, "style": "-"},
        {"verts": ((22.0, 59.5), (16.5, 70.0), (18.0, 87.0)), "codes": METH_BEZIER_CODES_3, "color": C_MEDIA_EDGE, "style": "-|>"},
        {"verts": ((22.0, 59.5), (16.5, 49.0), (18.0, 35.0)), "codes": METH_BEZIER_CODES_3, "color": C_MEDIA_EDGE, "style": "-|>"},
    ),
    "labels": (
        {"x": 72.5, "y": 95.3, "text": "movies", "color": C_SET_EDGE},
        {"x": 77.5, "y": 76.8, "text": "valid or $", "color": C_REG_EDGE},
        {"x": 69.5, "y": 84.5, "text": "$", "color": C_MONEY},
        {"x": 108.6, "y": 82.0, "text": "$", "color": C_MONEY},
        {"x": 100.3, "y": 63.0, "text": "$", "color": C_MONEY},
        {"x": 136.6, "y": 62.6, "text": "$", "color": C_MONEY},
        {"x": 121.4, "y": 46.2, "text": "$", "color": C_MONEY},
        {"x": 164.0, "y": 41.5, "text": "$", "color": C_MONEY},
        {"x": 14.5, "y": 60.0, "text": "Reputation", "color": C_MEDIA_EDGE},
    ),
    "side_notes": None,
    "bottom_notes": {
        "x": 6.0,
        "y": 5.8,
        "w": 164.0,
        "h": 12.2,
        "title": "Направления доработки V.2",
        "rows": (
            (
                (9.0, "- Сегментация пользователей"),
                (63.0, "- Разные форматы показов"),
                (117.0, "- Региональные деления"),
            ),
            (
                (9.0, "- Разные типы кинотеатров"),
                (63.0, "- Регулятор, блокирующий фильмы"),
            ),
        ),
    },
    "legend_box": None,
    "legend": (
        {"x": 14.0, "y": 2.2, "color": C_SET_EDGE, "label": "Поток фильмов"},
        {"x": 50.0, "y": 2.2, "color": C_MONEY, "label": "Денежные потоки ($)"},
        {"x": 92.0, "y": 2.2, "color": C_REG_EDGE, "label": "Регуляторный контур"},
        {"x": 134.0, "y": 2.2, "color": C_MEDIA_EDGE, "label": "Репутация (Reputation)"},
    ),
}

METHODOLOGY_V3_SPEC = {
    "filename": "methodology_v3.png",
    "figsize": (18.8, 12.2),
    "xlim": (0.0, 206.0),
    "ylim": (0.0, 134.0),
    "title": "Методология кинобизнеса: схема V.3",
    "subtitle": "Полная экосистема: сводное расписание, СМИ, двойная регуляция и многоуровневая дистрибуция",
    "title_pos": (103.0, 130.2),
    "subtitle_pos": (103.0, 126.4),
    "nodes": (
        {"kind": "vbox", "x": 5.0, "y": 42.0, "w": 9.0, "h": 52.0, "label": "GENERAL SCHEDULE", "face": C_SCHED_FACE, "edge": C_SCHED_EDGE},
        {"kind": "box", "x": 20.0, "y": 111.0, "w": 34.0, "h": 9.0, "label": "Schedule", "face": C_SCHED_FACE, "edge": C_SCHED_EDGE},
        {"kind": "box", "x": 22.0, "y": 93.0, "w": 32.0, "h": 10.0, "label": "Компания 1", "face": CARD_FACE, "edge": C_COMPANY},
        {"kind": "oval", "cx": 38.0, "cy": 68.0, "w": 32.0, "h": 15.0, "label": "СМИ", "face": C_MEDIA_FACE, "edge": C_MEDIA_EDGE},
        {"kind": "box", "x": 22.0, "y": 35.0, "w": 32.0, "h": 10.0, "label": "Кинокомпания 2", "face": CARD_FACE, "edge": C_COMPANY},
        {"kind": "box", "x": 20.0, "y": 19.5, "w": 34.0, "h": 9.0, "label": "Schedule", "face": C_SCHED_FACE, "edge": C_SCHED_EDGE},
        {"kind": "vbox", "x": 85.0, "y": 91.0, "w": 8.0, "h": 16.0, "label": "set", "face": C_SET_FACE, "edge": C_SET_EDGE},
        {"kind": "box", "x": 78.0, "y": 73.0, "w": 22.0, "h": 11.0, "label": "Gov regulation", "face": C_GOV_FACE, "edge": C_GOV_EDGE},
        {"kind": "box", "x": 78.0, "y": 52.0, "w": 22.0, "h": 11.0, "label": "Regulator", "face": C_REG_FACE, "edge": C_REG_EDGE},
        {"kind": "vbox", "x": 85.0, "y": 31.0, "w": 8.0, "h": 16.0, "label": "set", "face": C_SET_FACE, "edge": C_SET_EDGE},
        {"kind": "box", "x": 118.0, "y": 94.0, "w": 32.0, "h": 10.0, "label": "Дистрибьютор 1", "face": C_DIST_FACE, "edge": C_DIST_EDGE},
        {"kind": "box", "x": 118.0, "y": 79.0, "w": 28.0, "h": 9.0, "label": "Кинотеатр 1", "face": CARD_FACE, "edge": C_THEATER},
        {"kind": "box", "x": 156.0, "y": 79.0, "w": 34.0, "h": 9.0, "label": "Н.з. кинотеатр", "face": C_IND_FACE, "edge": C_IND_EDGE},
        {"kind": "oval", "cx": 154.0, "cy": 66.5, "w": 34.0, "h": 11.0, "label": "Потребитель", "face": C_AUD_FACE, "edge": C_AUD_EDGE},
        {"kind": "box", "x": 116.0, "y": 46.0, "w": 28.0, "h": 9.0, "label": "Кино 2", "face": CARD_FACE, "edge": C_THEATER},
        {"kind": "box", "x": 162.0, "y": 46.0, "w": 34.0, "h": 9.0, "label": "Н.з. кинотеатр", "face": C_IND_FACE, "edge": C_IND_EDGE},
        {"kind": "box", "x": 116.0, "y": 28.0, "w": 30.0, "h": 10.0, "label": "Дистрибьютор", "face": C_DIST_FACE, "edge": C_DIST_EDGE},
        {"kind": "box", "x": 162.0, "y": 26.0, "w": 34.0, "h": 10.0, "label": "Дистрибьютор 2", "face": C_DIST_FACE, "edge": C_DIST_EDGE},
    ),
    "arrows": (
        # Календарь и сводное расписание
        {"p0": (38.0, 103.0), "p1": (38.0, 111.0), "color": C_SCHED_EDGE},
        {"p0": (20.0, 115.5), "p1": (9.5, 94.0), "rad": 0.24, "color": C_SCHED_EDGE},
        {"p0": (38.0, 35.0), "p1": (38.0, 28.5), "color": C_SCHED_EDGE},
        {"p0": (20.0, 24.0), "p1": (9.5, 42.0), "rad": -0.24, "color": C_SCHED_EDGE},
        {"p0": (14.0, 68.0), "p1": (22.0, 68.0), "color": C_SCHED_EDGE},
        # Медиасреда (СМИ)
        {"p0": (35.5, 93.0), "p1": (35.5, 75.5), "color": C_MEDIA_EDGE},
        {"p0": (40.5, 75.5), "p1": (40.5, 93.0), "color": C_MEDIA_EDGE},
        {"p0": (35.5, 45.0), "p1": (35.5, 60.5), "color": C_MEDIA_EDGE},
        {"p0": (40.5, 60.5), "p1": (40.5, 45.0), "color": C_MEDIA_EDGE},
        {"p0": (52.2, 71.3), "p1": (78.0, 78.0), "rad": -0.10, "color": C_MEDIA_EDGE, "style": "<|-|>"},
        {"p0": (52.2, 64.7), "p1": (78.0, 58.0), "rad": 0.10, "color": C_MEDIA_EDGE, "style": "<|-|>"},
        {"p0": (54.0, 68.0), "p1": (137.7, 68.0), "color": C_MEDIA_EDGE, "style": "<|-|>"},
        # Производство и дистрибуция
        {"p0": (54.0, 98.0), "p1": (85.0, 98.0), "color": C_SET_EDGE},
        {"p0": (93.0, 99.0), "p1": (118.0, 99.0), "color": C_SET_EDGE},
        {"p0": (54.0, 39.5), "p1": (85.0, 39.5), "color": C_SET_EDGE},
        {"p0": (93.0, 34.5), "p1": (116.0, 34.5), "color": C_SET_EDGE},
        {"p0": (146.0, 30.5), "p1": (162.0, 30.5), "color": C_SET_EDGE},
        {"p0": (162.0, 33.5), "p1": (146.0, 33.5), "color": C_SET_EDGE},
        {"p0": (132.0, 94.0), "p1": (132.0, 88.0), "color": C_SET_EDGE},
        {"p0": (150.0, 98.0), "p1": (173.0, 88.0), "rad": -0.22, "color": C_SET_EDGE},
        {"p0": (146.0, 36.8), "p1": (171.0, 46.0), "color": C_SET_EDGE},
        {"p0": (168.0, 36.0), "p1": (138.0, 46.0), "color": C_SET_EDGE},
        {"p0": (181.0, 36.0), "p1": (181.0, 46.0), "color": C_SET_EDGE},
        # Двойная регуляция (Gov regulation и Regulator)
        {"p0": (89.0, 73.0), "p1": (89.0, 63.0), "color": C_GOV_EDGE},
        {"p0": (54.0, 93.2), "p1": (78.0, 81.5), "rad": 0.14, "color": C_GOV_EDGE, "style": "<|-|>"},
        {"p0": (89.0, 91.0), "p1": (89.0, 84.0), "color": C_GOV_EDGE},
        {"p0": (100.0, 82.0), "p1": (118.0, 95.8), "rad": -0.14, "color": C_GOV_EDGE, "style": "<|-|>"},
        {"p0": (100.0, 76.2), "p1": (141.0, 70.0), "rad": -0.08, "color": C_GOV_EDGE, "style": "<|-|>"},
        {"p0": (54.0, 44.5), "p1": (78.0, 54.5), "rad": -0.14, "color": C_REG_EDGE, "style": "<|-|>"},
        {"p0": (89.0, 47.0), "p1": (89.0, 52.0), "color": C_REG_EDGE},
        {"p0": (97.0, 52.0), "p1": (116.0, 37.5), "rad": 0.16, "color": C_REG_EDGE},
        {"p0": (140.4, 63.2), "p1": (100.0, 57.5), "rad": 0.08, "color": C_REG_EDGE},
        # Потребитель -> 4 кинотеатра ($)
        {"p0": (143.5, 70.8), "p1": (134.5, 79.0), "color": C_MONEY},
        {"p0": (164.0, 70.9), "p1": (171.5, 79.0), "color": C_MONEY, "style": "<|-|>"},
        {"p0": (143.5, 62.2), "p1": (133.5, 55.0), "color": C_MONEY},
        {"p0": (164.5, 62.2), "p1": (174.0, 55.0), "color": C_MONEY},
    ),
    "paths": (
        # Дистрибьютор 1 -> верхний Schedule (чистая верхняя дуга над set)
        {"verts": ((134.0, 104.0), (118.0, 120.0), (76.0, 118.0), (54.0, 115.5)), "codes": METH_BEZIER_CODES_4, "color": C_SCHED_EDGE, "style": "-|>"},
        # Дистрибьютор -> нижний Schedule (чистая нижняя дуга под set)
        {"verts": ((125.0, 28.0), (102.0, 19.0), (74.0, 20.5), (54.0, 24.0)), "codes": METH_BEZIER_CODES_4, "color": C_SCHED_EDGE, "style": "-|>"},
        # Компания 1 -> Regulator (обходит СМИ справа и Gov regulation слева)
        {"verts": ((49.5, 93.0), (63.5, 79.0), (64.5, 65.0), (78.0, 61.2)), "codes": METH_BEZIER_CODES_4, "color": C_REG_EDGE, "style": "-|>"},
        # Regulator -> Дистрибьютор 1 (чистый коридор x=108 между Gov regulation и Кинотеатр 1)
        {"verts": ((100.0, 61.5), (110.0, 72.0), (110.5, 86.0), (121.0, 94.0)), "codes": METH_BEZIER_CODES_4, "color": C_REG_EDGE, "style": "-|>"},
    ),
    "labels": (
        {"x": 142.8, "y": 75.8, "text": "$", "color": C_MONEY},
        {"x": 171.8, "y": 74.6, "text": "$", "color": C_MONEY},
        {"x": 142.8, "y": 57.6, "text": "$", "color": C_MONEY},
        {"x": 173.8, "y": 58.2, "text": "$", "color": C_MONEY},
    ),
    "side_notes": None,
    "bottom_notes": {
        "x": 5.0,
        "y": 5.4,
        "w": 196.0,
        "h": 12.2,
        "title": "Направления доработки V.3",
        "rows": (
            (
                (8.5, "- Региональные деления"),
                (76.0, "- Незакрепленные отношения (кинотеатры занижают отчетность по явке и т.д.)"),
            ),
            (
                (8.5, "- Пропорция дистрибьюторов <-> кинотеатров <-> компаний"),
                (118.0, "- Расписание релиза"),
            ),
        ),
    },
    "legend_box": {
        "x": 168.0,
        "y": 100.8,
        "w": 33.0,
        "h": 20.6,
        "title": "Уровни регуляции",
        "items": (
            {"x": 171.5, "y": 110.5, "w": 26.0, "h": 5.0, "label": "Corporate reg", "face": C_REG_FACE, "edge": C_REG_EDGE},
            {"x": 171.5, "y": 103.5, "w": 26.0, "h": 5.0, "label": "Gov regulation", "face": C_GOV_FACE, "edge": C_GOV_EDGE},
        ),
    },
    "legend": (
        {"x": 8.0, "y": 2.0, "color": C_SET_EDGE, "label": "Фильмы и дистрибуция"},
        {"x": 46.0, "y": 2.0, "color": C_MONEY, "label": "Деньги ($)"},
        {"x": 74.0, "y": 2.0, "color": C_SCHED_EDGE, "label": "Расписание релизов"},
        {"x": 112.0, "y": 2.0, "color": C_MEDIA_EDGE, "label": "Медиасреда (СМИ)"},
        {"x": 148.0, "y": 2.0, "color": C_GOV_EDGE, "label": "Gov regulation"},
        {"x": 178.0, "y": 2.0, "color": C_REG_EDGE, "label": "Regulator"},
    ),
}

METHODOLOGY_SPECS = (METHODOLOGY_V1_SPEC, METHODOLOGY_V2_SPEC, METHODOLOGY_V3_SPEC)


def _draw_methodology_diagram(spec: dict, out_path: Path, palette: dict[str, str]) -> Path:
    bg_color = palette["bg"]
    ink_title = palette["ink_title"]
    ink_body = palette["ink_body"]
    ink_muted = palette["ink_muted"]
    panel_face = palette[C_SCHED_FACE]
    panel_edge = palette[C_PANEL_EDGE]
    panel_title = palette[C_PANEL_TITLE]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=spec["figsize"], dpi=METH_DPI)
    fig.patch.set_facecolor(bg_color)
    ax.set_facecolor(bg_color)
    ax.set_xlim(*spec["xlim"])
    ax.set_ylim(*spec["ylim"])
    ax.axis("off")

    ax.text(
        spec["title_pos"][0],
        spec["title_pos"][1],
        spec["title"],
        ha="center",
        va="center",
        fontsize=METH_TITLE_SIZE,
        fontweight="bold",
        color=ink_title,
    )
    ax.text(
        spec["subtitle_pos"][0],
        spec["subtitle_pos"][1],
        spec["subtitle"],
        ha="center",
        va="center",
        fontsize=METH_SUBTITLE_SIZE,
        color=ink_muted,
    )

    for node in spec["nodes"]:
        kind = node["kind"]
        if kind == "oval":
            patch = Ellipse(
                (node["cx"], node["cy"]),
                width=node["w"],
                height=node["h"],
                facecolor=palette[node["face"]],
                edgecolor=palette[node["edge"]],
                linewidth=METH_NODE_LW,
                zorder=Z_BOX,
            )
            ax.add_patch(patch)
            ax.text(
                node["cx"],
                node["cy"],
                node["label"],
                ha="center",
                va="center",
                fontsize=METH_NODE_SIZE,
                fontweight="bold",
                color=ink_title,
                zorder=Z_TEXT,
            )
        else:
            patch = FancyBboxPatch(
                (node["x"], node["y"]),
                node["w"],
                node["h"],
                boxstyle=f"round,pad={PAD_ZERO},rounding_size={METH_NODE_ROUND}",
                facecolor=palette[node["face"]],
                edgecolor=palette[node["edge"]],
                linewidth=METH_NODE_LW,
                zorder=Z_BOX,
            )
            ax.add_patch(patch)
            is_vert = kind == "vbox"
            ax.text(
                node["x"] + node["w"] * 0.5,
                node["y"] + node["h"] * 0.5,
                node["label"],
                ha="center",
                va="center",
                rotation=METH_ROTATE_90 if is_vert else PAD_ZERO,
                fontsize=METH_VNODE_SIZE if is_vert else METH_NODE_SIZE,
                fontweight="bold",
                color=ink_title,
                zorder=Z_TEXT,
            )

    for arr in spec["arrows"]:
        rad = arr.get("rad", PAD_ZERO)
        style = arr.get("style", "-|>")
        conn = f"arc3,rad={rad}" if rad != 0 else "arc3,rad=0"
        patch = FancyArrowPatch(
            arr["p0"],
            arr["p1"],
            arrowstyle=style,
            connectionstyle=conn,
            mutation_scale=METH_ARROW_MUTATION,
            linewidth=METH_ARROW_LW,
            color=palette[arr["color"]],
            shrinkA=PAD_ZERO,
            shrinkB=PAD_ZERO,
            zorder=Z_ARROW,
        )
        ax.add_patch(patch)

    for pspec in spec["paths"]:
        path_obj = MplPath(pspec["verts"], pspec["codes"])
        patch = FancyArrowPatch(
            path=path_obj,
            arrowstyle=pspec["style"],
            mutation_scale=METH_ARROW_MUTATION,
            linewidth=METH_ARROW_LW,
            color=palette[pspec["color"]],
            shrinkA=PAD_ZERO,
            shrinkB=PAD_ZERO,
            zorder=Z_ARROW,
        )
        ax.add_patch(patch)

    for lbl in spec["labels"]:
        ax.text(
            lbl["x"],
            lbl["y"],
            lbl["text"],
            ha="center",
            va="center",
            fontsize=METH_LABEL_SIZE,
            fontweight="bold",
            color=palette[lbl["color"]],
            bbox={"boxstyle": f"round,pad={METH_BADGE_PAD}", "facecolor": bg_color, "edgecolor": "none"},
            zorder=Z_LABEL,
        )

    side = spec["side_notes"]
    if side is not None:
        panel = FancyBboxPatch(
            (side["x"], side["y"]),
            side["w"],
            side["h"],
            boxstyle=f"round,pad={PAD_ZERO},rounding_size={METH_PANEL_ROUND}",
            facecolor=panel_face,
            edgecolor=panel_edge,
            linewidth=METH_PANEL_LW,
            linestyle="--",
            zorder=Z_CONTAINER,
        )
        ax.add_patch(panel)
        ax.text(
            side["x"] + side["w"] * 0.5,
            side["y"] + side["h"] - METH_NOTE_TITLE_OFFSET_Y,
            side["title"],
            ha="center",
            va="top",
            fontsize=METH_NOTE_TITLE_SIZE,
            fontweight="bold",
            color=panel_title,
            zorder=Z_TEXT,
        )
        cur_y = side["y"] + side["h"] - METH_SIDE_NOTE_FIRST_OFFSET_Y
        for item in side["items"]:
            ax.text(
                side["x"] + METH_NOTE_PAD_X,
                cur_y,
                item,
                ha="left",
                va="top",
                fontsize=METH_NOTE_BODY_SIZE,
                color=ink_body,
                linespacing=TEXT_LINE_SPACING,
                zorder=Z_TEXT,
            )
            cur_y -= METH_SIDE_NOTE_STEP_Y

    bottom = spec["bottom_notes"]
    if bottom is not None:
        panel = FancyBboxPatch(
            (bottom["x"], bottom["y"]),
            bottom["w"],
            bottom["h"],
            boxstyle=f"round,pad={PAD_ZERO},rounding_size={METH_PANEL_ROUND}",
            facecolor=panel_face,
            edgecolor=panel_edge,
            linewidth=METH_PANEL_LW,
            linestyle="--",
            zorder=Z_CONTAINER,
        )
        ax.add_patch(panel)
        ax.text(
            bottom["x"] + bottom["w"] * 0.5,
            bottom["y"] + bottom["h"] - METH_NOTE_TITLE_OFFSET_Y,
            bottom["title"],
            ha="center",
            va="top",
            fontsize=METH_NOTE_TITLE_SIZE,
            fontweight="bold",
            color=panel_title,
            zorder=Z_TEXT,
        )
        for row_idx, row in enumerate(bottom["rows"]):
            ry = bottom["y"] + bottom["h"] - METH_NOTE_FIRST_OFFSET_Y - row_idx * METH_NOTE_ROW_STEP_Y
            for rx, text in row:
                ax.text(
                    rx,
                    ry,
                    text,
                    ha="left",
                    va="top",
                    fontsize=METH_NOTE_BODY_SIZE,
                    color=ink_body,
                    zorder=Z_TEXT,
                )

    lbox = spec["legend_box"]
    if lbox is not None:
        panel = FancyBboxPatch(
            (lbox["x"], lbox["y"]),
            lbox["w"],
            lbox["h"],
            boxstyle=f"round,pad={PAD_ZERO},rounding_size={METH_PANEL_ROUND}",
            facecolor=panel_face,
            edgecolor=panel_edge,
            linewidth=METH_PANEL_LW,
            linestyle="--",
            zorder=Z_CONTAINER,
        )
        ax.add_patch(panel)
        ax.text(
            lbox["x"] + lbox["w"] * 0.5,
            lbox["y"] + lbox["h"] - METH_LBOX_TITLE_OFFSET_Y,
            lbox["title"],
            ha="center",
            va="top",
            fontsize=METH_LEGEND_SIZE,
            fontweight="bold",
            color=panel_title,
            zorder=Z_TEXT,
        )
        for item in lbox["items"]:
            pill = FancyBboxPatch(
                (item["x"], item["y"]),
                item["w"],
                item["h"],
                boxstyle=f"round,pad={PAD_ZERO},rounding_size={PILL_ROUND}",
                facecolor=palette[item["face"]],
                edgecolor=palette[item["edge"]],
                linewidth=PILL_LW,
                zorder=Z_BOX,
            )
            ax.add_patch(pill)
            ax.text(
                item["x"] + item["w"] * 0.5,
                item["y"] + item["h"] * 0.5,
                item["label"],
                ha="center",
                va="center",
                fontsize=METH_LEGEND_SIZE,
                fontweight="bold",
                color=ink_title,
                zorder=Z_TEXT,
            )

    for leg in spec["legend"]:
        ax.plot(
            (leg["x"], leg["x"] + METH_LEGEND_LINE_LEN),
            (leg["y"], leg["y"]),
            color=palette[leg["color"]],
            linewidth=METH_ARROW_LW,
            solid_capstyle="round",
            zorder=Z_ARROW,
        )
        ax.text(
            leg["x"] + METH_LEGEND_LINE_LEN + METH_LEGEND_TEXT_GAP,
            leg["y"],
            leg["label"],
            ha="left",
            va="center",
            fontsize=METH_LEGEND_SIZE,
            color=ink_muted,
            zorder=Z_TEXT,
        )

    fig.savefig(out_path, dpi=METH_DPI, bbox_inches="tight", facecolor=bg_color)
    plt.close(fig)
    return out_path


def render_methodology_schemes(
    out_dir: Path = DEFAULT_SCHEMES_DIR,
    theme: str = DEFAULT_THEME,
) -> list[Path]:
    """Рендерит 3 схемы общей методологии кинорынка (V.1, V.2, V.3) в PNG."""
    palette = _resolve_palette(theme)
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    return [
        _draw_methodology_diagram(spec, target_dir / spec["filename"], palette)
        for spec in METHODOLOGY_SPECS
    ]
