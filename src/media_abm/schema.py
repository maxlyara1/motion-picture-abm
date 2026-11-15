"""Рендерер архитектурной диаграммы агента "Производитель медиапродукта"."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA_PATH = ROOT / "docs" / "figures" / "producer_agent_schema.png"

SCHEMA_DPI = 220
FIG_SIZE = (16.8, 11.0)
CANVAS_X_LIMIT = (0.0, 168.0)
CANVAS_Y_LIMIT = (0.0, 110.0)

BG_COLOR = "#F8FAFC"
INK_DARK = "#0F172A"
INK_BODY = "#1E293B"
INK_MUTED = "#475569"
WHITE_FILL = "#FFFFFF"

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
        "face": "#F1F5F9",
        "edge": "#64748B",
        "title_color": "#334155",
        "linestyle": "--",
    },
    {
        "x": 58.0,
        "y": 45.0,
        "w": 52.0,
        "h": 53.0,
        "title": "2. ВНУТРЕННИЙ ЦИКЛ ПРОИЗВОДИТЕЛЯ",
        "face": "#ECFDF5",
        "edge": "#059669",
        "title_color": "#065F46",
        "linestyle": "-",
    },
    {
        "x": 118.0,
        "y": 45.0,
        "w": 47.0,
        "h": 53.0,
        "title": "3. РЕЛИЗ И ЭКОНОМИКА КОМПАНИИ",
        "face": "#FFFBEB",
        "edge": "#D97706",
        "title_color": "#92400E",
        "linestyle": "-",
    },
    {
        "x": 3.0,
        "y": 16.2,
        "w": 162.0,
        "h": 21.2,
        "title": "4. КОНТУР ОБРАТНОЙ СВЯЗИ ЗРИТЕЛЕЙ (ЭТАП V2)",
        "face": "#EFF6FF",
        "edge": "#2563EB",
        "title_color": "#1E40AF",
        "linestyle": "--",
    },
    {
        "x": 3.0,
        "y": 2.0,
        "w": 162.0,
        "h": 11.6,
        "title": "ЗАДЕЛ ПОСЛЕ МАЙСКОГО MVP: НАСТРОЙКА СРОКОВ ПРОИЗВОДСТВА И СЕТКИ РЕЛИЗА РАСШИРЯЕТ ЯДРО НА ТВ И СТРИМИНГИ",
        "face": "#F5F3FF",
        "edge": "#7C3AED",
        "title_color": "#5B21B6",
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
        "edge": "#4F46E5",
        "face": WHITE_FILL,
    },
    {
        "x": 5.0,
        "y": 61.5,
        "w": 43.0,
        "h": 15.8,
        "title": "Пул талантов",
        "body": "Актеры (доверие зрителей), режиссер\n(жанровая репутация), опц. сценаристы\nОдин человек занят на одном проекте",
        "edge": "#4F46E5",
        "face": WHITE_FILL,
    },
    {
        "x": 5.0,
        "y": 47.0,
        "w": 43.0,
        "h": 11.8,
        "title": "Ресурс съемочной группы",
        "body": "Масштаб проекта: операторы, свет,\nзвук, декорации и массовка",
        "edge": "#4F46E5",
        "face": WHITE_FILL,
    },
    # Колонка 2: Внутренний цикл производителя
    {
        "x": 60.0,
        "y": 80.2,
        "w": 48.0,
        "h": 12.2,
        "title": "Отбор проекта и сборка команды",
        "body": "Заявка задает бюджет и жанры; наем свободной\nкоманды и подбор тропов под жанры и команду",
        "edge": "#059669",
        "face": WHITE_FILL,
    },
    {
        "x": 60.0,
        "y": 61.5,
        "w": 48.0,
        "h": 15.8,
        "title": "Вектор медиапродукта",
        "body": "Жанры, сюжетные тропы, возрастной рейтинг,\nсостав команды и бюджет проекта\n+ случайная составляющая восприятия",
        "edge": "#059669",
        "face": WHITE_FILL,
    },
    {
        "x": 60.0,
        "y": 47.0,
        "w": 48.0,
        "h": 11.8,
        "title": "Стадии производства",
        "body": "Подготовка -> съемки -> постпродакшн\nСроки съемок имеют случайный разброс",
        "edge": "#059669",
        "face": WHITE_FILL,
    },
    # Колонка 3: Релиз и экономика компании
    {
        "x": 120.0,
        "y": 80.2,
        "w": 43.0,
        "h": 12.2,
        "title": "Сетка релиза (52 недели)",
        "body": "Сезонные пики лета и праздников,\nвыбор окна с учетом конкуренции",
        "edge": "#D97706",
        "face": WHITE_FILL,
    },
    {
        "x": 120.0,
        "y": 61.5,
        "w": 43.0,
        "h": 15.8,
        "title": "Выход продукта и касса",
        "body": "Единый ID для стыковки с дистрибуцией\nПервичный кинопрокат + отложенные\nокна домашнего видео и платного ТВ",
        "edge": "#D97706",
        "face": WHITE_FILL,
    },
    {
        "x": 120.0,
        "y": 47.0,
        "w": 43.0,
        "h": 11.8,
        "title": "Обновление капитала",
        "body": "Расходы на выпуск и приток выручки\nПри уходе в минус - банкротство\nи возврат талантов в общий пул",
        "edge": "#DC2626",
        "face": "#FEF2F2",
    },
    # Контур 4: Обратная связь зрителей (справа налево)
    {
        "x": 114.5,
        "y": 18.2,
        "w": 48.5,
        "h": 14.4,
        "title": "1. Оценка медиапродукта",
        "body": "Зрители смотрят вышедший фильм и\nсначала оценивают сам продукт\n(жанр, сюжет, впечатления, сарафан)",
        "edge": "#2563EB",
        "face": WHITE_FILL,
    },
    {
        "x": 59.7,
        "y": 18.2,
        "w": 48.6,
        "h": 14.4,
        "title": "2. Сдвиг отношения аудитории",
        "body": "От оценки продукта зрители обновляют\nдоверие и репутацию актеров,\nрежиссера и самой компании",
        "edge": "#7C3AED",
        "face": WHITE_FILL,
    },
    {
        "x": 5.0,
        "y": 18.2,
        "w": 48.5,
        "h": 14.4,
        "title": "3. Возврат на вход цикла",
        "body": "Обновленные оценки доверия и репутации\nвозвращаются в пул талантов и влияют\nна запуск следующих проектов",
        "edge": "#7C3AED",
        "face": WHITE_FILL,
    },
)

# Прямые стрелки внутри блоков и между контурами
STRAIGHT_ARROWS = (
    # Внутри колонки 2 (сверху вниз)
    {"p0": (84.0, 80.2), "p1": (84.0, 77.3), "color": "#059669"},
    {"p0": (84.0, 61.5), "p1": (84.0, 58.8), "color": "#059669"},
    # Внутри колонки 3 (сверху вниз)
    {"p0": (141.5, 80.2), "p1": (141.5, 77.3), "color": "#D97706"},
    {"p0": (141.5, 61.5), "p1": (141.5, 58.8), "color": "#D97706"},
    # Внутри контура 4 (справа налево)
    {"p0": (114.5, 25.4), "p1": (108.3, 25.4), "color": "#2563EB"},
    {"p0": (59.7, 25.4), "p1": (53.5, 25.4), "color": "#7C3AED"},
    # Вертикальный выход из контура 3 в контур 4 (в чистом зазоре между рамками)
    {"p0": (141.5, 45.0), "p1": (141.5, 37.4), "color": "#2563EB"},
    # Вертикальный возврат из контура 4 в контур 1 (в чистом зазоре между рамками)
    {"p0": (26.5, 37.4), "p1": (26.5, 45.0), "color": "#7C3AED"},
)

# Ортогональные шины в чистых коридорах между колонками
ORTHOGONAL_SEGMENTS = (
    # Сборная шина входов (Колонка 1 -> Колонка 2, ствол x=54.0)
    {"xs": (48.0, 54.0), "ys": (86.3, 86.3), "color": "#4F46E5"},
    {"xs": (48.0, 54.0), "ys": (69.4, 69.4), "color": "#4F46E5"},
    {"xs": (48.0, 54.0), "ys": (52.9, 52.9), "color": "#4F46E5"},
    {"xs": (54.0, 54.0), "ys": (52.9, 86.3), "color": "#4F46E5"},
    # Выход готового продукта (Колонка 2 низ -> Колонка 3 верх, ствол x=114.0)
    {"xs": (108.0, 114.0), "ys": (52.9, 52.9), "color": "#059669"},
    {"xs": (114.0, 114.0), "ys": (52.9, 86.3), "color": "#059669"},
)

ORTHOGONAL_HEADS = (
    {"p0": (54.0, 86.3), "p1": (60.0, 86.3), "color": "#4F46E5"},
    {"p0": (114.0, 86.3), "p1": (120.0, 86.3), "color": "#059669"},
)

ARROW_LABELS = (
    {"x": 114.0, "y": 69.5, "text": "готовый\nпродукт", "color": "#065F46", "ha": "center"},
    {"x": 139.0, "y": 41.2, "text": "релиз и прокат", "color": "#1E40AF", "ha": "right"},
    {"x": 29.0, "y": 41.2, "text": "обновленное доверие и репутация", "color": "#5B21B6", "ha": "left"},
)

BOTTOM_PILLS = (
    {
        "x": 5.0,
        "y": 3.1,
        "w": 50.0,
        "h": 6.2,
        "title": "Кинопроизводство (текущий MVP)",
        "body": "Цикл ~9-12 мес., сетка 52 недели, прокат + видео/ТВ",
        "edge": "#059669",
    },
    {
        "x": 59.0,
        "y": 3.1,
        "w": 50.0,
        "h": 6.2,
        "title": "Телесериалы",
        "body": "Эфирный сезон сентябрь-июнь и летняя пауза",
        "edge": "#0284C7",
    },
    {
        "x": 113.0,
        "y": 3.1,
        "w": 50.0,
        "h": 6.2,
        "title": "Стриминги и видеохостинги",
        "body": "Гибкий выпуск без залов, привязка к автору",
        "edge": "#7C3AED",
    },
)


def _draw_box(
    ax: plt.Axes,
    spec: dict,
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
        facecolor=spec["face"],
        edgecolor=spec["edge"],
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
        color=INK_DARK,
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
        color=INK_BODY,
        linespacing=TEXT_LINE_SPACING,
        zorder=Z_TEXT,
    )


def render_producer_schema(out_path: Path = DEFAULT_SCHEMA_PATH) -> Path:
    """Рендерит схему агента Производитель медиапродукта в PNG высокого разрешения."""
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=FIG_SIZE, dpi=SCHEMA_DPI)
    fig.patch.set_facecolor(BG_COLOR)
    ax.set_facecolor(BG_COLOR)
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
        color=INK_DARK,
    )
    ax.text(
        HEADER_SUBTITLE_X,
        HEADER_SUBTITLE_Y,
        "Входы компании, внутренний цикл производства, сетка релиза и обратная связь зрителей",
        ha="center",
        va="center",
        fontsize=HEADER_SUBTITLE_SIZE,
        color=INK_MUTED,
    )

    for c in CONTAINERS:
        panel = FancyBboxPatch(
            (c["x"], c["y"]),
            c["w"],
            c["h"],
            boxstyle=f"round,pad={PAD_ZERO},rounding_size={CONTAINER_ROUND}",
            facecolor=c["face"],
            edgecolor=c["edge"],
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
            color=c["title_color"],
            zorder=Z_BOX,
        )

    for b in BOXES:
        _draw_box(ax, b, BOX_TITLE_SIZE, BOX_BODY_SIZE, BOX_ROUND, BOX_LW, BOX_TITLE_PAD_TOP, BOX_BODY_PAD_GAP)

    for p in BOTTOM_PILLS:
        pill = {**p, "face": WHITE_FILL}
        _draw_box(ax, pill, PILL_TITLE_SIZE, PILL_BODY_SIZE, PILL_ROUND, PILL_LW, PILL_TITLE_PAD_TOP, PILL_BODY_PAD_GAP)

    for seg in ORTHOGONAL_SEGMENTS:
        ax.plot(
            seg["xs"],
            seg["ys"],
            color=seg["color"],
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
            color=arr["color"],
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
            color=lbl["color"],
            bbox={"boxstyle": "round,pad=0.3", "facecolor": BG_COLOR, "edgecolor": "none"},
            zorder=Z_LABEL,
        )

    fig.savefig(target, dpi=SCHEMA_DPI, bbox_inches="tight", facecolor=BG_COLOR)
    plt.close(fig)
    return target
