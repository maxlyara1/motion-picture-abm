(function () {
  "use strict";

  const DATA = window.ABM_SITE_DATA;
  if (!DATA) {
    throw new Error("window.ABM_SITE_DATA не загружен. Запустите export_site_data.py.");
  }

  const SVG_NS = "http://www.w3.org/2000/svg";

  // Семантические цвета (CSS-переменные, адаптируются под светлую и темную тему)
  const PALETTE = {
    company_edge: "var(--accent-cobalt)",
    emerald_edge: "var(--accent-emerald)",
    emerald_face: "var(--tint-emerald)",
    amber_edge: "var(--accent-amber)",
    amber_face: "var(--tint-amber)",
    teal_edge: "var(--accent-teal)",
    sky_edge: "var(--accent-sky)",
    sky_face: "var(--tint-sky)",
    blue_edge: "var(--accent-cobalt)",
    blue_face: "var(--tint-blue)",
    violet_edge: "var(--accent-violet)",
    violet_face: "var(--tint-violet)",
    danger_edge: "var(--accent-crimson)",
    danger_face: "var(--tint-crimson)",
    gov_edge: "var(--accent-gov)",
    gov_face: "var(--tint-gov)",
    sched_edge: "var(--accent-slate)",
    slate_face: "var(--bg-subtle)",
    slate_edge: "var(--accent-slate)",
    card_face: "var(--bg-card)",
    indigo_face: "var(--tint-indigo)",
  };

  const GENRE_RU = {
    Comedy: "Комедия",
    Drama: "Драма",
    Action: "Боевик",
    Adventure: "Приключения",
    Thriller: "Триллер",
    Horror: "Ужасы",
    "Sci-Fi": "Фантастика",
    Animation: "Анимация",
  };

  function genreLabel(key) {
    return GENRE_RU[key] || key;
  }

  function ruPlural(n, one, few, many) {
    const abs = Math.abs(Math.round(n)) % 100;
    const mod10 = abs % 10;
    if (abs > 10 && abs < 20) return many;
    if (mod10 === 1) return one;
    if (mod10 >= 2 && mod10 <= 4) return few;
    return many;
  }

  function fmtInt(n) {
    return Math.round(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, "\u00A0");
  }

  const STUDIO_COUNT = DATA.meta.studio_order.length;
  const WEEKS_TOTAL = DATA.meta.weeks_total;

  // Каноническая семантика статусных пилюль (1 статус = 1 цвет на всем сайте)
  const STATUS_PILL_CLASS = {
    "Реализовано · v1.1": "pill-emerald",
    "В v1.1 заглушка проката": "pill-amber",
    "Этап v1.2 · планируется": "pill-blue",
    "Задел после v1.1": "pill-violet",
    "Внешний контур": "pill-muted",
  };

  function statusPillClass(status) {
    const cls = STATUS_PILL_CLASS[status];
    if (!cls) {
      throw new Error("Неизвестный канонический статус: " + status);
    }
    return cls;
  }

  function renderStatusPillHtml(status) {
    const cls = statusPillClass(status);
    const dot = status === "Реализовано · v1.1" ? '<span class="dot dot-emerald" aria-hidden="true"></span>' : "";
    return '<span class="pill ' + cls + '">' + dot + escapeHtml(status) + "</span>";
  }

  // --- Метаданные узлов макросхем (100% из docs/schemes/cinema_methodology_v1_v3.md) ---
  const DOCS = DATA.docs;
  const NODE_META = DOCS.macro.nodes;

  // --- Топология V.1, V.2, V.3 (только SVG-геометрия; вся проза из DOCS.macro.versions) ---
  const MACRO_GEOMETRY = {
    v1: {
      bounds: { minX: 1, maxX: 108, minY: 12, maxY: 73, scale: 9.8 },
      nodes: [
        { id: "c1", meta: "producer", kind: "box", x: 7, y: 56, w: 26, h: 12, label: "Производитель\nмедиапродукта", face: "card_face", edge: "company_edge" },
        { id: "s1", meta: "set_films", kind: "box", x: 43, y: 56, w: 22, h: 12, label: "Пакет фильмов", face: "emerald_face", edge: "emerald_edge" },
        { id: "d1", meta: "distributor", kind: "box", x: 75, y: 56, w: 28, h: 12, label: "Дистрибьютор", face: "amber_face", edge: "amber_edge" },
        { id: "aud", meta: "audience", kind: "oval", cx: 20, cy: 23, w: 28, h: 14, label: "Зрители", face: "blue_face", edge: "blue_edge" },
        { id: "t1", meta: "theater", kind: "box", x: 75, y: 17, w: 28, h: 12, label: "Кинотеатр", face: "card_face", edge: "teal_edge" },
      ],
      arrows: [
        { from: "c1", to: "s1", p0: [33, 62], p1: [43, 62], color: "emerald_edge" },
        { from: "s1", to: "d1", p0: [65, 62], p1: [75, 62], color: "emerald_edge" },
        { from: "d1", to: "t1", p0: [85, 56], p1: [85, 29], color: "emerald_edge" },
        { from: "t1", to: "d1", p0: [93, 29], p1: [93, 56], color: "amber_edge" },
        { from: "t1", to: "c1", p0: [75, 26.5], p1: [26, 56], rad: -0.14, color: "amber_edge" },
        { from: "aud", to: "t1", p0: [34, 23], p1: [75, 23], color: "blue_edge" },
        { from: "aud", to: "c1", p0: [20, 30], p1: [20, 56], color: "blue_edge" },
      ],
      paths: [],
      labels: [
        { x: 96.6, y: 42.5, text: "$", color: "amber_edge" },
        { x: 51.4, y: 41.2, text: "$", color: "amber_edge" },
        { x: 11.4, y: 43.0, text: "Отзывы и\nоценки", color: "blue_edge" },
      ],
      legend: [
        { color: "emerald_edge", label: "Поток фильмов" },
        { color: "amber_edge", label: "Денежные потоки ($)" },
        { color: "blue_edge", label: "Зрители и отзывы" },
      ],
    },
    v2: {
      bounds: { minX: 0, maxX: 174, minY: 16, maxY: 105, scale: 6.0 },
      nodes: [
        { id: "c1", meta: "producer", kind: "box", x: 8, y: 87, w: 27, h: 11, label: "Производитель 1", face: "card_face", edge: "company_edge" },
        { id: "c2", meta: "producer", kind: "box", x: 8, y: 24, w: 29, h: 11, label: "Производитель 2", face: "card_face", edge: "company_edge" },
        { id: "s1", meta: "set_films", kind: "vbox", x: 49, y: 82, w: 8, h: 20, label: "Пакет фильмов", face: "emerald_face", edge: "emerald_edge" },
        { id: "s2", meta: "set_films", kind: "vbox", x: 49, y: 21, w: 8, h: 20, label: "Пакет фильмов", face: "emerald_face", edge: "emerald_edge" },
        { id: "reg", meta: "regulator", kind: "box", x: 43, y: 56, w: 20, h: 14, label: "Отраслевой\nрегулятор", face: "danger_face", edge: "danger_edge" },
        { id: "d1", meta: "distributor", kind: "box", x: 88, y: 87, w: 30, h: 11, label: "Дистрибьютор 1", face: "amber_face", edge: "amber_edge" },
        { id: "t1", meta: "theater", kind: "box", x: 88, y: 67, w: 27, h: 10, label: "Киносеть 1", face: "card_face", edge: "teal_edge" },
        { id: "ind", meta: "indep_theater", kind: "box", x: 128, y: 67, w: 28, h: 10, label: "Независимый\nкинотеатр", face: "sky_face", edge: "sky_edge" },
        { id: "aud", meta: "audience", kind: "oval", cx: 118, cy: 54.5, w: 34, h: 11, label: "Зрители", face: "blue_face", edge: "blue_edge" },
        { id: "t2", meta: "theater", kind: "box", x: 104, y: 34, w: 28, h: 9.5, label: "Киносеть 2", face: "card_face", edge: "teal_edge" },
        { id: "d2", meta: "distributor", kind: "box", x: 82, y: 21, w: 30, h: 9.5, label: "Дистрибьютор 2", face: "amber_face", edge: "amber_edge" },
      ],
      arrows: [
        { from: "c1", to: "s1", p0: [35, 92.5], p1: [49, 92.5], color: "emerald_edge" },
        { from: "s1", to: "d1", p0: [57, 92.5], p1: [88, 92.5], color: "emerald_edge" },
        { from: "c2", to: "s2", p0: [37, 29.5], p1: [49, 29.5], color: "emerald_edge" },
        { from: "s2", to: "d2", p0: [57, 25.8], p1: [82, 25.8], color: "emerald_edge" },
        { from: "c1", to: "reg", p0: [29, 87], p1: [43, 66.5], rad: 0.14, color: "danger_edge" },
        { from: "s1", to: "reg", p0: [53, 82], p1: [53, 70], color: "danger_edge" },
        { from: "c2", to: "reg", p0: [30, 35], p1: [43, 59.5], rad: -0.14, color: "danger_edge" },
        { from: "s2", to: "reg", p0: [53, 41], p1: [53, 56], color: "danger_edge" },
        { from: "reg", to: "d1", p0: [62, 70], p1: [88, 88.2], rad: -0.15, color: "danger_edge" },
        { from: "d1", to: "reg", p0: [88, 90.8], p1: [58, 70], rad: 0.16, color: "amber_edge" },
        { from: "reg", to: "d2", p0: [60, 56], p1: [82, 28.5], rad: 0.15, color: "danger_edge" },
        { from: "d1", to: "t1", p0: [98, 87], p1: [98, 77], color: "emerald_edge" },
        { from: "t1", to: "d1", p0: [105, 77], p1: [105, 87], color: "amber_edge" },
        { from: "d1", to: "ind", p0: [118, 92.5], p1: [142, 77], rad: -0.25, color: "emerald_edge" },
        { from: "aud", to: "t1", p0: [107, 58.7], p1: [101.5, 67], color: "amber_edge" },
        { from: "aud", to: "ind", p0: [129, 58.7], p1: [136.5, 67], color: "amber_edge" },
        { from: "aud", to: "t2", p0: [118, 49], p1: [118, 43.5], color: "amber_edge" },
      ],
      paths: [
        { from: "d2", to: "t2", kind: "poly3", verts: [[112, 27.5], [121, 27.5], [121, 34]], color: "emerald_edge", end: true },
        { from: "d2", to: "ind", kind: "cubic", verts: [[112, 24.8], [156, 25], [159, 54], [146.5, 67]], color: "emerald_edge", end: true },
        { from: "ind", to: "d2", kind: "cubic", verts: [[151.5, 67], [171, 52], [168, 17], [112, 22.2]], color: "amber_edge", end: true },
        { from: "aud", to: "c1", kind: "cubic", verts: [[102, 52.6], [74, 44.5], [34, 46.5], [22, 59.5]], color: "violet_edge", end: false, extraTo: "c2" },
        { from: "aud", to: "c1", kind: "quad", verts: [[22, 59.5], [16.5, 70], [18, 87]], color: "violet_edge", end: true },
        { from: "aud", to: "c2", kind: "quad", verts: [[22, 59.5], [16.5, 49], [18, 35]], color: "violet_edge", end: true },
      ],
      labels: [
        { x: 72.5, y: 95.8, text: "Фильмы", color: "emerald_edge" },
        { x: 76.2, y: 74.6, text: "Допуск и сборы", color: "danger_edge" },
        { x: 69.2, y: 84.5, text: "$", color: "amber_edge" },
        { x: 108.6, y: 82.0, text: "$", color: "amber_edge" },
        { x: 100.3, y: 63.0, text: "$", color: "amber_edge" },
        { x: 136.6, y: 62.6, text: "$", color: "amber_edge" },
        { x: 121.4, y: 46.2, text: "$", color: "amber_edge" },
        { x: 164.0, y: 41.5, text: "$", color: "amber_edge" },
        { x: 9.8, y: 60.0, text: "Доверие и\nрепутация", color: "violet_edge" },
      ],
      legend: [
        { color: "emerald_edge", label: "Поток фильмов" },
        { color: "amber_edge", label: "Денежные потоки ($)" },
        { color: "danger_edge", label: "Регуляторный контур" },
        { color: "violet_edge", label: "Доверие и репутация" },
      ],
    },
    v3: {
      bounds: { minX: 2, maxX: 205, minY: 17, maxY: 124, scale: 5.15 },
      nodes: [
        { id: "gsched", meta: "global_schedule", kind: "vbox", x: 5, y: 42, w: 9, h: 52, label: "Общая сетка релизов", face: "slate_face", edge: "sched_edge" },
        { id: "sch1", meta: "release_schedule", kind: "box", x: 20, y: 111, w: 34, h: 9, label: "График релизов", face: "slate_face", edge: "sched_edge" },
        { id: "c1", meta: "producer", kind: "box", x: 22, y: 93, w: 32, h: 10, label: "Производитель 1", face: "card_face", edge: "company_edge" },
        { id: "smi", meta: "media", kind: "oval", cx: 38, cy: 68, w: 32, h: 15, label: "СМИ и критики", face: "violet_face", edge: "violet_edge" },
        { id: "c2", meta: "producer", kind: "box", x: 22, y: 35, w: 32, h: 10, label: "Производитель 2", face: "card_face", edge: "company_edge" },
        { id: "sch2", meta: "release_schedule", kind: "box", x: 20, y: 19.5, w: 34, h: 9, label: "График релизов", face: "slate_face", edge: "sched_edge" },
        { id: "s1", meta: "set_films", kind: "vbox", x: 85, y: 91, w: 8, h: 16, label: "Пакет", face: "emerald_face", edge: "emerald_edge" },
        { id: "gov", meta: "gov_regulation", kind: "box", x: 76.5, y: 73, w: 25, h: 11, label: "Госрегулирование", face: "gov_face", edge: "gov_edge" },
        { id: "reg", meta: "regulator", kind: "box", x: 76.5, y: 52, w: 25, h: 11, label: "Отраслевой\nрегулятор", face: "danger_face", edge: "danger_edge" },
        { id: "s2", meta: "set_films", kind: "vbox", x: 85, y: 31, w: 8, h: 16, label: "Пакет", face: "emerald_face", edge: "emerald_edge" },
        { id: "d1", meta: "distributor", kind: "box", x: 118, y: 94, w: 32, h: 10, label: "Дистрибьютор 1", face: "amber_face", edge: "amber_edge" },
        { id: "t1", meta: "theater", kind: "box", x: 118, y: 79, w: 28, h: 9, label: "Киносеть 1", face: "card_face", edge: "teal_edge" },
        { id: "ind1", meta: "indep_theater", kind: "box", x: 156, y: 79, w: 34, h: 9, label: "Независимый\nкинотеатр", face: "sky_face", edge: "sky_edge" },
        { id: "aud", meta: "audience", kind: "oval", cx: 154, cy: 66.5, w: 34, h: 11, label: "Зрители", face: "blue_face", edge: "blue_edge" },
        { id: "t2", meta: "theater", kind: "box", x: 116, y: 46, w: 28, h: 9, label: "Киносеть 2", face: "card_face", edge: "teal_edge" },
        { id: "ind2", meta: "indep_theater", kind: "box", x: 162, y: 46, w: 34, h: 9, label: "Независимый\nкинотеатр", face: "sky_face", edge: "sky_edge" },
        { id: "d2", meta: "distributor", kind: "box", x: 116, y: 28, w: 30, h: 10, label: "Дистрибьютор 2", face: "amber_face", edge: "amber_edge" },
        { id: "d3", meta: "distributor", kind: "box", x: 162, y: 26, w: 34, h: 10, label: "Дистрибьютор 3", face: "amber_face", edge: "amber_edge" },
      ],
      arrows: [
        { from: "c1", to: "sch1", p0: [38, 103], p1: [38, 111], color: "sched_edge" },
        { from: "sch1", to: "gsched", p0: [20, 115.5], p1: [9.5, 94], rad: 0.24, color: "sched_edge" },
        { from: "c2", to: "sch2", p0: [38, 35], p1: [38, 28.5], color: "sched_edge" },
        { from: "sch2", to: "gsched", p0: [20, 24], p1: [9.5, 42], rad: -0.24, color: "sched_edge" },
        { from: "gsched", to: "smi", p0: [14, 68], p1: [22, 68], color: "sched_edge" },
        { from: "c1", to: "smi", p0: [35.5, 93], p1: [35.5, 75.5], color: "violet_edge" },
        { from: "smi", to: "c1", p0: [40.5, 75.5], p1: [40.5, 93], color: "violet_edge" },
        { from: "c2", to: "smi", p0: [35.5, 45], p1: [35.5, 60.5], color: "violet_edge" },
        { from: "smi", to: "c2", p0: [40.5, 60.5], p1: [40.5, 45], color: "violet_edge" },
        { from: "smi", to: "gov", p0: [52.2, 71.3], p1: [76.5, 78], rad: -0.1, color: "violet_edge", both: true },
        { from: "smi", to: "reg", p0: [52.2, 64.7], p1: [76.5, 58], rad: 0.1, color: "violet_edge", both: true },
        { from: "smi", to: "aud", p0: [54, 68], p1: [137.7, 68], color: "violet_edge", both: true },
        { from: "c1", to: "s1", p0: [54, 98], p1: [85, 98], color: "emerald_edge" },
        { from: "s1", to: "d1", p0: [93, 99], p1: [118, 99], color: "emerald_edge" },
        { from: "c2", to: "s2", p0: [54, 39.5], p1: [85, 39.5], color: "emerald_edge" },
        { from: "s2", to: "d2", p0: [93, 34.5], p1: [116, 34.5], color: "emerald_edge" },
        { from: "d2", to: "d3", p0: [146, 30.5], p1: [162, 30.5], color: "emerald_edge" },
        { from: "d3", to: "d2", p0: [162, 33.5], p1: [146, 33.5], color: "emerald_edge" },
        { from: "d1", to: "t1", p0: [132, 94], p1: [132, 88], color: "emerald_edge" },
        { from: "d1", to: "ind1", p0: [150, 98], p1: [173, 88], rad: -0.22, color: "emerald_edge" },
        { from: "d2", to: "ind2", p0: [146, 36.8], p1: [171, 46], color: "emerald_edge" },
        { from: "d3", to: "t2", p0: [168, 36], p1: [138, 46], color: "emerald_edge" },
        { from: "d3", to: "ind2", p0: [181, 36], p1: [181, 46], color: "emerald_edge" },
        { from: "gov", to: "reg", p0: [89, 73], p1: [89, 63], color: "gov_edge" },
        { from: "c1", to: "gov", p0: [54, 93.2], p1: [76.5, 81.5], rad: 0.14, color: "gov_edge", both: true },
        { from: "s1", to: "gov", p0: [89, 91], p1: [89, 84], color: "gov_edge" },
        { from: "gov", to: "d1", p0: [101.5, 82], p1: [118, 95.8], rad: -0.14, color: "gov_edge", both: true },
        { from: "gov", to: "aud", p0: [101.5, 76.2], p1: [141, 70], rad: -0.08, color: "gov_edge", both: true },
        { from: "c2", to: "reg", p0: [54, 44.5], p1: [76.5, 54.5], rad: -0.14, color: "danger_edge", both: true },
        { from: "s2", to: "reg", p0: [89, 47], p1: [89, 52], color: "danger_edge" },
        { from: "reg", to: "d2", p0: [98, 52], p1: [116, 37.5], rad: 0.16, color: "danger_edge" },
        { from: "aud", to: "reg", p0: [140.4, 63.2], p1: [101.5, 57.5], rad: 0.08, color: "danger_edge" },
        { from: "aud", to: "t1", p0: [143.5, 70.8], p1: [134.5, 79], color: "amber_edge" },
        { from: "aud", to: "ind1", p0: [164, 70.9], p1: [171.5, 79], color: "amber_edge", both: true },
        { from: "aud", to: "t2", p0: [143.5, 62.2], p1: [133.5, 55], color: "amber_edge" },
        { from: "aud", to: "ind2", p0: [164.5, 62.2], p1: [174, 55], color: "amber_edge" },
      ],
      paths: [
        { from: "d1", to: "sch1", kind: "cubic", verts: [[134, 104], [118, 120], [76, 118], [54, 115.5]], color: "sched_edge", end: true },
        { from: "d2", to: "sch2", kind: "cubic", verts: [[125, 28], [102, 19], [74, 20.5], [54, 24]], color: "sched_edge", end: true },
        { from: "c1", to: "reg", kind: "cubic", verts: [[49.5, 93], [63.5, 79], [64.5, 65], [76.5, 61.2]], color: "danger_edge", end: true },
        { from: "reg", to: "d1", kind: "cubic", verts: [[101.5, 61.5], [110, 72], [110.5, 86], [121, 94]], color: "danger_edge", end: true },
      ],
      labels: [
        { x: 142.8, y: 75.8, text: "$", color: "amber_edge" },
        { x: 171.8, y: 74.6, text: "$", color: "amber_edge" },
        { x: 142.8, y: 57.6, text: "$", color: "amber_edge" },
        { x: 173.8, y: 58.2, text: "$", color: "amber_edge" },
      ],
      legendBox: {
        x: 161,
        y: 100.8,
        w: 41.5,
        h: 20.6,
        title: "Уровни регуляции",
        items: [
          { x: 164, y: 110.4, w: 35.5, h: 5.3, label: "Отраслевой регулятор", face: "danger_face", edge: "danger_edge" },
          { x: 164, y: 103.3, w: 35.5, h: 5.3, label: "Госрегулирование", face: "gov_face", edge: "gov_edge" },
        ],
      },
      legend: [
        { color: "emerald_edge", label: "Фильмы и дистрибуция" },
        { color: "amber_edge", label: "Денежные потоки ($)" },
        { color: "sched_edge", label: "График и сетка релизов" },
        { color: "violet_edge", label: "СМИ и критики" },
        { color: "gov_edge", label: "Госрегулирование" },
        { color: "danger_edge", label: "Отраслевой регулятор" },
      ],
    },
  };

  const MACRO_SPECS = Object.fromEntries(
    Object.entries(MACRO_GEOMETRY).map(([vkey, geom]) => {
      const doc = DOCS.macro.versions[vkey];
      return [
        vkey,
        Object.assign({}, geom, {
          code: doc.code,
          title: doc.title,
          subtitle: doc.subtitle,
          notesTitle: doc.notes_title,
          notes: doc.notes,
        }),
      ];
    })
  );

  // --- SVG-геометрия внутренней схемы Производителя (вся проза из DOCS.producer.blocks) ---
  const EMP = DATA.empirical;
  const CL = EMP.cleanliness;
  const PRODUCER_DOC_BLOCKS = DOCS.producer.blocks;

  const PRODUCER_BOX_LAYOUT = {
    capital: {
      x: 5, y: 80.2, w: 43, h: 12.2, edge: "company_edge", face: "card_face",
      bodyLines: ["Собственный резерв компании и лимит", "затрат на запуск новых проектов"],
    },
    talent: {
      x: 5, y: 61.5, w: 43, h: 15.8, edge: "company_edge", face: "card_face",
      bodyLines: ["Актеры (доверие зрителей), режиссер", "(жанровая репутация), сценаристы", "Один человек занят на одном проекте"],
    },
    crew: {
      x: 5, y: 47.0, w: 43, h: 11.8, edge: "company_edge", face: "card_face",
      bodyLines: ["Масштаб проекта: операторы, свет,", "звук, декорации и массовка"],
    },
    greenlight: {
      x: 60, y: 80.2, w: 48, h: 12.2, edge: "emerald_edge", face: "card_face",
      bodyLines: ["Заявка задает бюджет и жанры; наем свободной", "команды и подбор тропов под жанры и команду"],
    },
    vector: {
      x: 60, y: 61.5, w: 48, h: 15.8, edge: "emerald_edge", face: "card_face",
      bodyLines: ["Жанры, сюжетные тропы, возрастной рейтинг,", "состав команды и бюджет проекта", "+ случайная составляющая восприятия"],
    },
    stages: {
      x: 60, y: 47.0, w: 48, h: 11.8, edge: "emerald_edge", face: "card_face",
      bodyLines: ["Подготовка -> съемки -> постпродакшн", "Сроки съемок имеют случайный разброс"],
    },
    calendar: {
      x: 120, y: 80.2, w: 43, h: 12.2, edge: "amber_edge", face: "card_face",
      bodyLines: ["Сезонные пики лета и праздников,", "выбор окна с учетом конкуренции"],
    },
    release: {
      x: 120, y: 61.5, w: 43, h: 15.8, edge: "amber_edge", face: "card_face",
      bodyLines: ["(в v1.1 - заглушка проката)", "Единый ID для стыковки с дистрибуцией", "Первичный кинопрокат + отложенные", "окна домашнего видео и платного ТВ"],
    },
    capital_update: {
      x: 120, y: 47.0, w: 43, h: 11.8, edge: "danger_edge", face: "danger_face",
      bodyLines: ["Расходы на выпуск и приток выручки", "При уходе в минус - банкротство", "и возврат талантов в общий пул"],
    },
    fb_eval: {
      x: 114.5, y: 18.2, w: 48.5, h: 14.4, edge: "blue_edge", face: "card_face",
      bodyLines: ["Зрители будут смотреть фильм и", "сначала будут оценивать сам продукт", "(жанр, сюжет, впечатления, сарафан)"],
    },
    fb_shift: {
      x: 59.7, y: 18.2, w: 48.6, h: 14.4, edge: "violet_edge", face: "card_face",
      bodyLines: ["От оценки продукта зрители будут", "сдвигать доверие к актерам,", "режиссеру и самой компании"],
    },
    fb_return: {
      x: 5.0, y: 18.2, w: 48.5, h: 14.4, edge: "violet_edge", face: "card_face",
      bodyLines: ["Обновленные оценки доверия и репутации", "будут возвращаться в пул талантов и", "будут влиять на следующие проекты"],
    },
  };

  const PRODUCER_BLOCKS = Object.fromEntries(
    Object.entries(PRODUCER_BOX_LAYOUT).map(([id, geom]) => [id, Object.assign({}, PRODUCER_DOC_BLOCKS[id], geom)])
  );

  const FORMAT_PILL_LAYOUT = [
    { id: "fmt_cinema", x: 5.0, y: 3.1, w: 50.0, h: 6.2, edge: "emerald_edge", body: "Цикл ~9-12 мес., сетка 52 недели, прокат + видео/ТВ" },
    { id: "fmt_tv", x: 59.0, y: 3.1, w: 50.0, h: 6.2, edge: "sky_edge", body: "Эфирный сезон сентябрь-июнь и летняя пауза" },
    { id: "fmt_streaming", x: 113.0, y: 3.1, w: 50.0, h: 6.2, edge: "violet_edge", body: "Гибкий выпуск без залов, привязка к автору" },
  ];

  const FORMAT_PILLS = FORMAT_PILL_LAYOUT.map((geom) => Object.assign({}, PRODUCER_DOC_BLOCKS[geom.id], geom));

  // --- Состояние приложения и его сохранение (hash + storage) ---
  const DEFAULT_ENTRY_LABEL = "Производитель медиапродукта";
  const DEFAULT_EMP_GENRE = EMP.genre_5yr.genres.includes("Action") ? "Action" : EMP.genre_5yr.genres[0];
  const ENTRY_LABEL_TO_CODE = {
    "Производитель медиапродукта": "pm",
    "Производитель 1": "p1",
    "Производитель 2": "p2",
  };
  const CODE_TO_ENTRY_LABEL = {
    pm: "Производитель медиапродукта",
    p1: "Производитель 1",
    p2: "Производитель 2",
    "Производитель медиапродукта": "Производитель медиапродукта",
    "Производитель 1": "Производитель 1",
    "Производитель 2": "Производитель 2",
  };
  const STATE_STORAGE_KEY = "abm-ui-state-v1";
  const STATE_KEYS = ["view", "mv", "node", "pel", "ptab", "block", "itab", "sc", "w", "dlg", "dtab", "eg"];

  const state = {
    view: "macro", // "macro" | "producer"
    macroVersion: "v1",
    macroSelectedNode: null,
    producerEntryLabel: DEFAULT_ENTRY_LABEL,
    producerTab: "schema", // "schema" | "sim"
    producerSelectedBlock: "capital",
    producerInspectorTab: "overview", // "overview" | "params" | "sources"
    scenario: "base",
    week: WEEKS_TOTAL,
    playing: false,
    playTimer: null,
    dialogOpen: false,
    dialogTab: "empirical", // "empirical" | "params"
    empGenre: DEFAULT_EMP_GENRE,
  };

  let isApplyingState = false;
  let lastSerializedState = "";

  function normalizeInspectorTab(rawTab) {
    if (rawTab === "params" || rawTab === "sources") return rawTab;
    return "overview";
  }

  function isValidProducerBlock(blockId) {
    return Boolean(
      blockId &&
        (Object.prototype.hasOwnProperty.call(PRODUCER_BLOCKS, blockId) ||
          FORMAT_PILLS.some((pill) => pill.id === blockId))
    );
  }

  function isSelectableMacroNode(versionKey, nodeId) {
    const spec = MACRO_SPECS[versionKey];
    if (!spec || !nodeId) return false;
    const node = spec.nodes.find((n) => n.id === nodeId);
    if (!node) return false;
    const meta = NODE_META[node.meta];
    return Boolean(meta && !meta.implemented);
  }

  function parseValidWeek(rawWeek) {
    if (typeof rawWeek !== "string") return WEEKS_TOTAL;
    const trimmed = rawWeek.trim();
    if (!/^\d+$/.test(trimmed)) return WEEKS_TOTAL;
    const num = Number.parseInt(trimmed, 10);
    return num >= 1 && num <= WEEKS_TOTAL ? num : WEEKS_TOTAL;
  }

  function serializeStateParams() {
    const params = new URLSearchParams();
    params.set("view", state.view);
    params.set("mv", state.macroVersion);
    if (state.macroSelectedNode) {
      params.set("node", state.macroSelectedNode);
    }
    if (state.view === "producer" || state.producerEntryLabel !== DEFAULT_ENTRY_LABEL) {
      params.set("pel", ENTRY_LABEL_TO_CODE[state.producerEntryLabel] || "pm");
    }
    if (state.view === "producer" || state.producerTab !== "schema") {
      params.set("ptab", state.producerTab);
    }
    if (state.producerSelectedBlock !== "capital") {
      params.set("block", state.producerSelectedBlock);
    }
    if (state.producerInspectorTab !== "overview") {
      params.set("itab", state.producerInspectorTab);
    }
    if (state.scenario !== "base") {
      params.set("sc", state.scenario);
    }
    if (state.week !== WEEKS_TOTAL) {
      params.set("w", String(state.week));
    }
    if (state.dialogOpen) {
      params.set("dlg", "1");
    }
    if (state.dialogTab !== "empirical") {
      params.set("dtab", state.dialogTab);
    }
    if (state.empGenre !== DEFAULT_EMP_GENRE) {
      params.set("eg", state.empGenre);
    }
    return params.toString();
  }

  function writeStorageState(qs) {
    try {
      sessionStorage.setItem(STATE_STORAGE_KEY, qs);
    } catch (e) {
      // без падения при ограниченном sessionStorage на file://
    }
    try {
      localStorage.setItem(STATE_STORAGE_KEY, qs);
    } catch (e) {
      // без падения при ограниченном localStorage на file://
    }
  }

  function persistState() {
    if (isApplyingState) return;
    const qs = serializeStateParams();
    if (qs !== lastSerializedState) {
      lastSerializedState = qs;
      try {
        history.replaceState(null, "", "#" + qs);
      } catch (e) {
        try {
          if (window.location.hash !== "#" + qs) {
            window.location.hash = "#" + qs;
          }
        } catch (e2) {
          // без падения при запрете записи hash
        }
      }
    }
    writeStorageState(qs);
  }

  function readParamsFromHash() {
    const raw = (window.location.hash || "").replace(/^#/, "");
    if (!raw || raw === "main-content") return null;
    const params = new URLSearchParams(raw);
    const hasStateKey = STATE_KEYS.some((k) => params.has(k));
    return hasStateKey ? params : null;
  }

  function readParamsFromStorage() {
    const stores = [];
    try {
      if (window.sessionStorage) stores.push(window.sessionStorage);
    } catch (e) {}
    try {
      if (window.localStorage) stores.push(window.localStorage);
    } catch (e) {}
    for (let i = 0; i < stores.length; i++) {
      try {
        const raw = stores[i].getItem(STATE_STORAGE_KEY);
        if (raw) {
          return new URLSearchParams(raw);
        }
      } catch (e) {}
    }
    return null;
  }

  // --- Вспомогательные функции ---
  function flatLabel(str) {
    return String(str || "").replace(/\n+/g, " ").trim();
  }

  function fmtMusd(val) {
    const sign = val < 0 ? "-" : "";
    const abs = Math.abs(val);
    if (abs >= 1000) {
      return sign + "$" + (abs / 1000).toFixed(2) + " млрд";
    }
    return sign + "$" + abs.toFixed(abs < 10 ? 1 : 0) + " млн";
  }

  function svgEl(tag, attrs, text) {
    const el = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v !== undefined && v !== null) el.setAttribute(k, String(v));
      }
    }
    if (text !== undefined && text !== null) {
      el.textContent = String(text);
    }
    return el;
  }

  function appendMultilineText(parent, x, centerY, rawText, attrs, lineHeight) {
    const lines = String(rawText).split("\n");
    const lh = lineHeight || 14;
    if (lines.length === 1) {
      const t = svgEl("text", Object.assign({ x: x, y: centerY, "text-anchor": "middle" }, attrs), lines[0]);
      parent.appendChild(t);
      return t;
    }
    const startY = centerY - ((lines.length - 1) * lh) / 2;
    const t = svgEl("text", Object.assign({ x: x, y: startY, "text-anchor": "middle" }, attrs));
    lines.forEach((ln, idx) => {
      const tspan = svgEl("tspan", { x: x, dy: idx === 0 ? "0" : String(lh) }, ln);
      t.appendChild(tspan);
    });
    parent.appendChild(t);
    return t;
  }

  function announce(msg) {
    const live = document.getElementById("live-status");
    if (live) live.textContent = msg;
  }

  function updatePageTitle() {
    if (state.view === "macro") {
      document.title = "Агентная модель медиарынка | Схема " + MACRO_SPECS[state.macroVersion].code;
    } else if (state.producerTab === "schema") {
      document.title = "Производитель медиапродукта (v1.1) | Схема и данные";
    } else {
      document.title = "Производитель медиапродукта (v1.1) | Живой прогон 1982-1989";
    }
  }

  function badgeClass(label) {
    if (label === "Литература") return "vbadge vbadge-pdf";
    if (label === "Код") return "vbadge vbadge-code";
    if (label === "Допущение") return "vbadge vbadge-stylized";
    if (label === "Подбор по данным") return "vbadge vbadge-calib";
    throw new Error("Неизвестный бейдж верификации: " + label);
  }

  function getPdfCitation(citationId) {
    if (!citationId || !DATA.reference_params || !DATA.reference_params.pdf_citations) {
      return null;
    }
    return DATA.reference_params.pdf_citations[citationId] || null;
  }

  function renderBadgesHtml(badges, citationId, contextTitle) {
    const citation = getPdfCitation(citationId);
    const safeTitle = String(contextTitle || "").trim();
    return (badges || [])
      .map((b) => {
        if (b === "Литература" && citation) {
          const ariaLabel = safeTitle
            ? "Открыть цитату из источника и DOI: " + safeTitle
            : "Открыть цитату из источника и DOI";
          return (
            '<button type="button" class="vbadge vbadge-pdf vbadge-pdf-btn"' +
            ' data-pdf-citation="' + escapeHtml(citation.id) + '"' +
            ' data-pdf-title="' + escapeHtml(safeTitle) + '"' +
            ' title="Открыть цитату из источника и DOI"' +
            ' aria-label="' + escapeHtml(ariaLabel) + '">' +
            "<span>Литература</span>" +
            '<svg class="vbadge-pdf-ico" viewBox="0 0 12 12" aria-hidden="true">' +
            '<path d="M4.5 2.5H9.5V7.5M9.2 2.8L3 9" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" />' +
            "</svg>" +
            "</button>"
          );
        }
        return '<span class="' + badgeClass(b) + '">' + escapeHtml(b) + "</span>";
      })
      .join("");
  }

  let lastCitationTrigger = null;

  function wirePdfCitationButtons(rootEl) {
    if (!rootEl) return;
    rootEl.querySelectorAll("[data-pdf-citation]").forEach((btn) => {
      btn.addEventListener("click", function (e) {
        e.stopPropagation();
        openPdfCitationDialog(btn.dataset.pdfCitation, btn.dataset.pdfTitle || "", btn);
      });
    });
  }

  function isNumericTableCell(text) {
    return /^[-+]?\$?\d[\d,.]*(?:%)?$/.test(String(text || "").trim());
  }

  function isEnglishText(text) {
    const s = String(text || "");
    return /[A-Za-z]/.test(s) && !/[А-Яа-яЁё]/.test(s);
  }

  function openPdfCitationDialog(citationId, contextTitle, triggerEl) {
    const citation = getPdfCitation(citationId);
    const dialog = document.getElementById("pdf-citation-dialog");
    if (!citation || !dialog) return;

    lastCitationTrigger = triggerEl || document.activeElement || null;

    const pillEl = document.getElementById("citation-dialog-source-pill");
    const locEl = document.getElementById("citation-dialog-location");
    const titleEl = document.getElementById("citation-dialog-title");
    const bodyEl = document.getElementById("citation-dialog-body");
    const doiEl = document.getElementById("citation-dialog-doi");
    const scholarEl = document.getElementById("citation-dialog-scholar");

    if (pillEl) pillEl.textContent = citation.short_source;
    if (locEl) {
      locEl.textContent = citation.source_type
        ? citation.source_type + " · " + citation.location
        : citation.location;
    }
    if (titleEl) titleEl.textContent = String(contextTitle || "").trim() || citation.short_source;
    if (doiEl) {
      const safeUrl = String(citation.url || "").trim();
      if (/^https:\/\/doi\.org\//i.test(safeUrl)) {
        doiEl.href = safeUrl;
        doiEl.title = safeUrl;
        doiEl.hidden = false;
      } else {
        doiEl.removeAttribute("href");
        doiEl.removeAttribute("title");
        doiEl.hidden = true;
      }
    }
    if (scholarEl) {
      const safeScholar = String(citation.scholar_url || "").trim();
      if (/^https:\/\/scholar\.google\.com\//i.test(safeScholar)) {
        scholarEl.href = safeScholar;
        scholarEl.title = safeScholar;
        scholarEl.hidden = false;
      } else {
        scholarEl.removeAttribute("href");
        scholarEl.removeAttribute("title");
        scholarEl.hidden = true;
      }
    }

    const parts = [];
    parts.push('<p class="citation-bib">' + escapeHtml(citation.bibliographic) + "</p>");

    if (Array.isArray(citation.quotes) && citation.quotes.length > 0) {
      const quotesHtml = citation.quotes
        .map((q) => {
          const locHtml = q.location
            ? '<span class="citation-quote-loc">' + escapeHtml(q.location) + "</span>"
            : "";
          const qLang = isEnglishText(q.text) ? ' lang="en"' : "";
          return (
            '<blockquote class="citation-quote-card">' +
            locHtml +
            '<p class="citation-quote-text"' + qLang + '>&quot;' + escapeHtml(q.text) + "&quot;</p>" +
            "</blockquote>"
          );
        })
        .join("");
      parts.push('<div class="citation-quotes-list">' + quotesHtml + "</div>");
    }

    if (citation.table_excerpt) {
      const tbl = citation.table_excerpt;
      const colIsNum = tbl.columns.map((_, idx) => {
        if (idx === 0) return false;
        return tbl.rows.every((r) => isNumericTableCell(r[idx]));
      });
      const captionLang = isEnglishText(tbl.title) ? ' lang="en"' : "";
      const headHtml = tbl.columns
        .map((col, idx) => {
          const cls = colIsNum[idx] ? ' class="num"' : "";
          const langAttr = isEnglishText(col) ? ' lang="en"' : "";
          return '<th scope="col"' + cls + langAttr + ">" + escapeHtml(col) + "</th>";
        })
        .join("");
      const rowsHtml = tbl.rows
        .map((r) => {
          const cells = r
            .map((cell, idx) => {
              let cls = "";
              if (idx === 0 && /^\d{4}$/.test(cell)) cls = ' class="year-col"';
              else if (colIsNum[idx]) cls = ' class="num"';
              const langAttr = isEnglishText(cell) ? ' lang="en"' : "";
              return "<td" + cls + langAttr + ">" + escapeHtml(cell) + "</td>";
            })
            .join("");
          return "<tr>" + cells + "</tr>";
        })
        .join("");
      const footLang = isEnglishText(tbl.footnote) ? ' lang="en"' : "";
      const footHtml = tbl.footnote
        ? '<p class="citation-table-footnote"' + footLang + ">" + escapeHtml(tbl.footnote) + "</p>"
        : "";
      parts.push(
        '<div class="citation-table-box">' +
        '  <div class="citation-table-caption"' + captionLang + ">" + escapeHtml(tbl.title) + "</div>" +
        '  <div class="citation-table-scroll">' +
        '    <table class="citation-table">' +
        "      <thead><tr>" + headHtml + "</tr></thead>" +
        "      <tbody>" + rowsHtml + "</tbody>" +
        "    </table>" +
        "  </div>" +
        footHtml +
        "</div>"
      );
    }

    if (citation.model_note) {
      parts.push(
        '<p class="citation-model-note">' +
        '<span class="citation-model-note-label">Применение в модели: </span>' +
        escapeHtml(citation.model_note) +
        "</p>"
      );
    }

    if (bodyEl) {
      bodyEl.innerHTML = parts.join("");
      bodyEl.scrollTop = 0;
    }

    if (!dialog.open) {
      dialog.showModal();
    }
    announce("Открыта цитата из источника: " + citation.short_source + ", " + citation.location);
  }

  function initPdfCitationDialog() {
    const dialog = document.getElementById("pdf-citation-dialog");
    if (!dialog) return;

    if (!("closedBy" in HTMLDialogElement.prototype)) {
      const outside = (e) => {
        const r = dialog.getBoundingClientRect();
        return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      };
      let pressedOutside = false;
      dialog.addEventListener("pointerdown", (e) => {
        pressedOutside = dialog.open && outside(e);
      });
      dialog.addEventListener("pointerup", (e) => {
        if (dialog.open && pressedOutside && outside(e)) {
          dialog.close();
        }
        pressedOutside = false;
      });
    }

    dialog.addEventListener("close", function () {
      dialog.returnValue = "";
      const trigger = lastCitationTrigger;
      lastCitationTrigger = null;
      if (trigger && trigger.isConnected && typeof trigger.focus === "function") {
        trigger.focus({ preventScroll: true });
      }
    });
  }

  function insertCodeWbr(escaped) {
    return String(escaped)
      .replace(/_/g, "_<wbr>")
      .replace(/\.(?!(?:json|csv|gz|md|py|js|css)\b)(?=[a-zA-Z])/g, "<wbr>.");
  }

  function formatParamValueHtml(rawValue) {
    const str = String(rawValue || "");
    if (str.length <= 28) {
      return escapeHtml(str);
    }
    return str
      .split(/,\s+/)
      .map((part) => '<span class="nowrap-tok">' + escapeHtml(part) + "</span>")
      .join(", ");
  }

  function renderParamWhereHtml(whereFile, whereKey) {
    const fileStr = String(whereFile || "").trim();
    const keys = String(whereKey || "")
      .split(",")
      .map((k) => k.trim())
      .filter(Boolean);
    const fileHtml = fileStr
      ? '<span class="param-spec-file">' +
        escapeHtml(fileStr) +
        (keys.length > 0 ? '<span class="param-spec-sep" aria-hidden="true">/</span>' : "") +
        "</span>"
      : "";
    const keysHtml = keys
      .map((k) => '<code class="param-spec-key">' + insertCodeWbr(escapeHtml(k)) + "</code>")
      .join("");
    return fileHtml + keysHtml;
  }

  function renderLineageFieldsHtml(fields) {
    return (fields || [])
      .map((f) => '<code class="lineage-field-chip">' + insertCodeWbr(escapeHtml(f)) + "</code>")
      .join("");
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function attachSvgButtonActivation(groupEl, handler) {
    groupEl.addEventListener("click", handler);
    groupEl.addEventListener("keydown", function (e) {
      if (e.key === "Enter") {
        e.preventDefault();
        handler();
      } else if (e.key === " ") {
        e.preventDefault();
      }
    });
    groupEl.addEventListener("keyup", function (e) {
      if (e.key === " ") {
        e.preventDefault();
        handler();
      }
    });
  }

  // --- Переключатель темы (по умолчанию следует системной теме prefers-color-scheme) ---
  function initTheme() {
    const switcher = document.getElementById("theme-switcher");
    if (!switcher) return;
    const buttons = Array.from(switcher.querySelectorAll("[data-theme-choice]"));
    const meta = document.querySelector('meta[name="color-scheme"]');
    const mediaQuery = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

    function resolveScheme(pref) {
      if (pref === "dark" || pref === "light") return pref;
      return mediaQuery && mediaQuery.matches ? "dark" : "light";
    }

    function applyThemePref(pref, persist) {
      const normalized = pref === "light" || pref === "dark" ? pref : "system";
      const resolved = resolveScheme(normalized);
      document.documentElement.dataset.themePref = normalized;
      document.documentElement.dataset.theme = resolved;
      if (meta) meta.content = resolved;

      buttons.forEach((btn) => {
        btn.setAttribute("aria-pressed", btn.dataset.themeChoice === normalized ? "true" : "false");
      });

      if (persist) {
        try {
          if (normalized === "system") {
            localStorage.removeItem("abm-color-scheme");
          } else {
            localStorage.setItem("abm-color-scheme", normalized);
          }
        } catch (e) {
          // без падения при заблокированном localStorage
        }
      }

      if (state.view === "producer" && state.producerTab === "sim") {
        renderSimulationDynamic();
      }
    }

    const initialPref = document.documentElement.dataset.themePref || "system";
    applyThemePref(initialPref, false);

    buttons.forEach((btn) => {
      btn.addEventListener("click", function () {
        const next = btn.dataset.themeChoice;
        applyThemePref(next, true);
        if (next === "system") announce("Включена системная тема оформления");
        else if (next === "dark") announce("Включена темная тема оформления");
        else announce("Включена светлая тема оформления");
      });
    });

    if (mediaQuery) {
      const onSystemChange = function () {
        if ((document.documentElement.dataset.themePref || "system") === "system") {
          applyThemePref("system", false);
        }
      };
      if (mediaQuery.addEventListener) {
        mediaQuery.addEventListener("change", onSystemChange);
      } else if (mediaQuery.addListener) {
        mediaQuery.addListener(onSystemChange);
      }
    }

    window.addEventListener("storage", function (e) {
      if (e.key === "abm-color-scheme") {
        const next = e.newValue === "light" || e.newValue === "dark" ? e.newValue : "system";
        applyThemePref(next, false);
      }
    });
  }

  function syncTablistSelection(containerId, predicate) {
    const list = document.getElementById(containerId);
    if (!list) return;
    const tabs = Array.from(list.querySelectorAll('[role="tab"]'));
    tabs.forEach((t) => {
      const active = Boolean(predicate(t));
      t.setAttribute("aria-selected", active ? "true" : "false");
      t.tabIndex = active ? 0 : -1;
      t.toggleAttribute("focusgroupstart", active);
    });
  }

  // --- Универсальная клавиатурная навигация для ARIA tablist ---
  function wireTablist(containerId, onSelect) {
    const list = document.getElementById(containerId);
    if (!list) return;
    const tabs = Array.from(list.querySelectorAll('[role="tab"]'));

    function activate(tab, shouldFocus) {
      tabs.forEach((t) => {
        const active = t === tab;
        t.setAttribute("aria-selected", active ? "true" : "false");
        t.tabIndex = active ? 0 : -1;
        t.toggleAttribute("focusgroupstart", active);
      });
      if (shouldFocus) tab.focus();
      onSelect(tab);
    }

    tabs.forEach((tab, idx) => {
      tab.addEventListener("click", function () {
        activate(tab, false);
      });
      tab.addEventListener("keydown", function (e) {
        let nextIdx = null;
        if (e.key === "ArrowRight") nextIdx = (idx + 1) % tabs.length;
        else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + tabs.length) % tabs.length;
        else if (e.key === "Home") nextIdx = 0;
        else if (e.key === "End") nextIdx = tabs.length - 1;
        if (nextIdx !== null) {
          e.preventDefault();
          activate(tabs[nextIdx], true);
        }
      });
    });

    return activate;
  }

  // --- Макро-SVG (V.1 / V.2 / V.3) ---
  function createArrowMarkers(defs, prefix, colorKeys) {
    const unique = Array.from(new Set(colorKeys));
    unique.forEach((ck) => {
      const strokeColor = PALETTE[ck] || PALETTE.slate_edge;
      const mEnd = svgEl("marker", {
        id: prefix + "-end-" + ck,
        viewBox: "0 0 10 10",
        refX: "8.8",
        refY: "5",
        markerWidth: "6.5",
        markerHeight: "6.5",
        orient: "auto",
      });
      mEnd.appendChild(svgEl("path", { d: "M 0.5 1.2 L 9.2 5 L 0.5 8.8 z", fill: strokeColor }));
      defs.appendChild(mEnd);

      const mStart = svgEl("marker", {
        id: prefix + "-start-" + ck,
        viewBox: "0 0 10 10",
        refX: "1.2",
        refY: "5",
        markerWidth: "6.5",
        markerHeight: "6.5",
        orient: "auto",
      });
      mStart.appendChild(svgEl("path", { d: "M 9.5 1.2 L 0.8 5 L 9.5 8.8 z", fill: strokeColor }));
      defs.appendChild(mStart);
    });
  }

  function renderMacroDiagram(versionKey) {
    const spec = MACRO_SPECS[versionKey];
    const b = spec.bounds;
    const S = b.scale;
    const W = Math.round((b.maxX - b.minX) * S);
    const H = Math.round((b.maxY - b.minY) * S);

    function tx(x) {
      return +((x - b.minX) * S).toFixed(2);
    }
    function ty(y) {
      return +((b.maxY - y) * S).toFixed(2);
    }

    document.getElementById("macro-stage-title").textContent = spec.title;
    document.getElementById("macro-stage-subtitle").textContent = spec.subtitle;

    const wrap = document.getElementById("macro-svg-container");
    wrap.setAttribute("aria-labelledby", "tab-" + versionKey);
    wrap.innerHTML = "";

    const svg = svgEl("svg", {
      viewBox: "0 0 " + W + " " + H,
      preserveAspectRatio: "xMidYMid meet",
      role: "img",
      "aria-label": spec.title + ". Нажмите на узел производителя для перехода к внутренней модели.",
    });
    svg.appendChild(svgEl("title", null, spec.title));

    const defs = svgEl("defs");
    const markerColors = []
      .concat(spec.arrows.map((a) => a.color))
      .concat(spec.paths.map((p) => p.color));
    createArrowMarkers(defs, "m-" + versionKey, markerColors);
    svg.appendChild(defs);

    const edgesLayer = svgEl("g", { class: "edges-layer" });
    const nodesLayer = svgEl("g", { class: "nodes-layer" });
    const labelsLayer = svgEl("g", { class: "labels-layer" });

    // Легенда уровней регуляции для V.3
    if (spec.legendBox) {
      const lb = spec.legendBox;
      const gLb = svgEl("g", { "aria-hidden": "true" });
      gLb.appendChild(
        svgEl("rect", {
          x: tx(lb.x),
          y: ty(lb.y + lb.h),
          width: (lb.w * S).toFixed(2),
          height: (lb.h * S).toFixed(2),
          rx: 9,
          fill: "var(--bg-subtle)",
          stroke: "var(--border-strong)",
          "stroke-width": 1.3,
          "stroke-dasharray": "5 4",
        })
      );
      gLb.appendChild(
        svgEl(
          "text",
          {
            x: tx(lb.x + lb.w * 0.5),
            y: ty(lb.y + lb.h - 2.6),
            "text-anchor": "middle",
            "font-size": 10.6,
            "font-weight": 700,
            fill: "var(--ink-muted)",
          },
          lb.title
        )
      );
      lb.items.forEach((it) => {
        gLb.appendChild(
          svgEl("rect", {
            x: tx(it.x),
            y: ty(it.y + it.h),
            width: (it.w * S).toFixed(2),
            height: (it.h * S).toFixed(2),
            rx: 6,
            fill: PALETTE[it.face],
            stroke: PALETTE[it.edge],
            "stroke-width": 1.3,
          })
        );
        gLb.appendChild(
          svgEl(
            "text",
            {
              x: tx(it.x + it.w * 0.5),
              y: ty(it.y + it.h * 0.5) + 3.6,
              "text-anchor": "middle",
              "font-size": 9.8,
              "font-weight": 700,
              fill: "var(--ink-title)",
            },
            it.label
          )
        );
      });
      svg.appendChild(gLb);
    }

    // Стрелки (arc3 -> квадратичная Bezier)
    spec.arrows.forEach((arr) => {
      const x0 = arr.p0[0], y0 = arr.p0[1], x1 = arr.p1[0], y1 = arr.p1[1];
      let d;
      if (arr.rad) {
        const dx = x1 - x0;
        const dy = y1 - y0;
        const cx = (x0 + x1) / 2 + arr.rad * dy;
        const cy = (y0 + y1) / 2 - arr.rad * dx;
        d = "M " + tx(x0) + " " + ty(y0) + " Q " + tx(cx) + " " + ty(cy) + " " + tx(x1) + " " + ty(y1);
      } else {
        d = "M " + tx(x0) + " " + ty(y0) + " L " + tx(x1) + " " + ty(y1);
      }
      const attrs = {
        d: d,
        fill: "none",
        stroke: PALETTE[arr.color],
        "stroke-width": 1.95,
        "stroke-linecap": "round",
        class: "svg-edge",
        "data-from": arr.from,
        "data-to": arr.to,
        "marker-end": "url(#m-" + versionKey + "-end-" + arr.color + ")",
      };
      if (arr.both) {
        attrs["marker-start"] = "url(#m-" + versionKey + "-start-" + arr.color + ")";
      }
      edgesLayer.appendChild(svgEl("path", attrs));
    });

    // Сложные пути (Bezier 3/4 и ломаные)
    spec.paths.forEach((ps) => {
      const v = ps.verts;
      let d = "";
      if (ps.kind === "poly3") {
        d =
          "M " + tx(v[0][0]) + " " + ty(v[0][1]) +
          " L " + tx(v[1][0]) + " " + ty(v[1][1]) +
          " L " + tx(v[2][0]) + " " + ty(v[2][1]);
      } else if (ps.kind === "quad") {
        d =
          "M " + tx(v[0][0]) + " " + ty(v[0][1]) +
          " Q " + tx(v[1][0]) + " " + ty(v[1][1]) + " " + tx(v[2][0]) + " " + ty(v[2][1]);
      } else {
        d =
          "M " + tx(v[0][0]) + " " + ty(v[0][1]) +
          " C " + tx(v[1][0]) + " " + ty(v[1][1]) + " " + tx(v[2][0]) + " " + ty(v[2][1]) + " " + tx(v[3][0]) + " " + ty(v[3][1]);
      }
      const attrs = {
        d: d,
        fill: "none",
        stroke: PALETTE[ps.color],
        "stroke-width": 1.95,
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        class: "svg-edge",
        "data-from": ps.from,
        "data-to": ps.to,
      };
      if (ps.extraTo) attrs["data-extra-to"] = ps.extraTo;
      if (ps.end) attrs["marker-end"] = "url(#m-" + versionKey + "-end-" + ps.color + ")";
      edgesLayer.appendChild(svgEl("path", attrs));
    });

    // Подписи на стрелках (с поддержкой переноса строк \n)
    spec.labels.forEach((lbl) => {
      const lx = tx(lbl.x);
      const ly = ty(lbl.y);
      const lines = String(lbl.text).split("\n");
      const maxLen = Math.max.apply(null, lines.map((l) => l.length));
      const padX = maxLen > 3 ? 6 : 4;
      const boxW = Math.max(18, maxLen * 6.9 + padX * 2);
      const lineH = 13;
      const boxH = lines.length === 1 ? 18 : 18 + (lines.length - 1) * lineH;
      const g = svgEl("g", { "pointer-events": "none" });
      g.appendChild(
        svgEl("rect", {
          x: lx - boxW / 2,
          y: ly - boxH / 2,
          width: boxW,
          height: boxH,
          rx: 5,
          fill: "var(--bg-page)",
          stroke: "var(--border)",
          "stroke-width": maxLen > 2 ? 0.7 : 0,
          opacity: 0.95,
        })
      );
      appendMultilineText(
        g,
        lx,
        ly + 3.8,
        lbl.text,
        {
          "font-size": 11.2,
          "font-weight": 700,
          fill: PALETTE[lbl.color],
        },
        lineH
      );
      labelsLayer.appendChild(g);
    });

    // Подсветка связанных стрелок
    function highlightConnections(nodeId) {
      const edges = edgesLayer.querySelectorAll(".svg-edge");
      edges.forEach((edge) => {
        if (!nodeId) {
          edge.classList.remove("is-dimmed", "is-highlighted");
          return;
        }
        const match =
          edge.dataset.from === nodeId ||
          edge.dataset.to === nodeId ||
          edge.dataset.extraTo === nodeId;
        edge.classList.toggle("is-highlighted", match);
        edge.classList.toggle("is-dimmed", !match);
      });
    }

    // Узлы
    const isV3 = versionKey === "v3";
    const isV1 = versionKey === "v1";

    spec.nodes.forEach((node) => {
      const meta = NODE_META[node.meta];
      const isImpl = Boolean(meta.implemented);
      const isV12 = Boolean(meta.v12);
      const isSelected = state.macroSelectedNode === node.id;
      const cleanLabel = flatLabel(node.label);

      const g = svgEl("g", {
        class:
          "svg-node" +
          (isImpl ? " is-implemented" : " is-muted") +
          (isSelected ? " is-selected" : ""),
        role: "button",
        tabindex: "0",
        "data-node-id": node.id,
        "aria-label":
          cleanLabel +
          " - " +
          meta.status +
          (isImpl ? ". Нажмите, чтобы открыть модель производителя." : ". Нажмите для просмотра роли в архитектуре."),
      });

      if (node.kind === "oval") {
        const cx = tx(node.cx);
        const cy = ty(node.cy);
        const rx = (node.w * S) / 2;
        const ry = (node.h * S) / 2;

        g.appendChild(
          svgEl("ellipse", {
            cx: cx,
            cy: cy,
            rx: rx,
            ry: ry,
            fill: PALETTE[node.face],
            stroke: PALETTE[node.edge],
            "stroke-width": 2,
            "stroke-dasharray": "6 4",
            class: "node-shape",
          })
        );

        const mainY = isV3 ? cy - 2 : cy - 5;
        g.appendChild(
          svgEl(
            "text",
            {
              x: cx,
              y: mainY,
              "text-anchor": "middle",
              "font-size": isV1 ? 16 : isV3 ? 12 : 13.5,
              "font-weight": 700,
              fill: "var(--ink-title)",
            },
            cleanLabel
          )
        );
        const subText = meta.status;
        g.appendChild(
          svgEl(
            "text",
            {
              x: cx,
              y: mainY + (isV3 ? 14 : 16),
              "text-anchor": "middle",
              "font-size": isV3 ? 8.8 : 10.2,
              "font-weight": 600,
              fill: isV12 ? "var(--accent-cobalt)" : "var(--ink-muted)",
            },
            subText
          )
        );
      } else {
        const x = tx(node.x);
        const y = ty(node.y + node.h);
        const w = node.w * S;
        const h = node.h * S;
        const isVert = node.kind === "vbox";

        if (isImpl) {
          g.appendChild(
            svgEl("rect", {
              x: x - 4,
              y: y - 4,
              width: w + 8,
              height: h + 8,
              rx: 13,
              fill: "none",
              stroke: "var(--accent-cobalt)",
              "stroke-width": 2.4,
              class: "pulse-ring",
            })
          );
        }

        g.appendChild(
          svgEl("rect", {
            x: x,
            y: y,
            width: w,
            height: h,
            rx: isVert ? 8 : 10,
            fill: isImpl ? "var(--bg-card)" : PALETTE[node.face],
            stroke: PALETTE[node.edge],
            "stroke-width": isImpl ? 2.6 : 1.7,
            "stroke-dasharray": isImpl ? null : "5 4",
            class: "node-shape",
          })
        );

        if (isVert) {
          const cx = x + w / 2;
          const cy = y + h / 2;
          g.appendChild(
            svgEl(
              "text",
              {
                x: cx,
                y: cy + 3.8,
                "text-anchor": "middle",
                "font-size": isV3 ? 10.5 : 11.2,
                "font-weight": 700,
                fill: "var(--ink-title)",
                transform: "rotate(-90 " + cx + " " + cy + ")",
              },
              cleanLabel
            )
          );
        } else if (isImpl) {
          // Активный реализованный узел: чистый заголовок + пилюля статуса + кликабельная кнопка-пилюля CTA
          const cx = x + w / 2;
          const pillW = isV1 ? 128 : isV3 ? 108 : 116;
          const pillH = isV3 ? 15 : 17;
          const pillY = y - pillH * 0.56;
          g.appendChild(
            svgEl("rect", {
              x: cx - pillW / 2,
              y: pillY,
              width: pillW,
              height: pillH,
              rx: 9,
              fill: "var(--badge-emerald-solid)",
            })
          );
          g.appendChild(
            svgEl(
              "text",
              {
                x: cx,
                y: pillY + pillH * 0.72,
                "text-anchor": "middle",
                "font-size": isV3 ? 8.7 : 9.7,
                "font-weight": 700,
                fill: "#FFFFFF",
              },
              "Реализовано · v1.1"
            )
          );

          const hasTwoLines = node.label.indexOf("\n") !== -1;
          if (hasTwoLines) {
            appendMultilineText(
              g,
              cx,
              y + h * (isV1 ? 0.39 : 0.36),
              node.label,
              {
                "font-size": isV1 ? 14.5 : isV3 ? 11.4 : 12.6,
                "font-weight": 700,
                fill: "var(--ink-title)",
              },
              isV1 ? 15.5 : 13.5
            );
          } else {
            g.appendChild(
              svgEl(
                "text",
                {
                  x: cx,
                  y: y + h * (isV1 ? 0.44 : 0.41),
                  "text-anchor": "middle",
                  "font-size": isV1 ? 15.5 : isV3 ? 12.0 : 13.2,
                  "font-weight": 700,
                  fill: "var(--ink-title)",
                },
                cleanLabel
              )
            );
          }

          // Внутренняя интерактивная CTA-пилюля для безошибочной кликабельности
          const ctaW = isV1 ? 142 : isV3 ? 108 : 118;
          const ctaH = isV1 ? 22 : isV3 ? 15.5 : 17.5;
          const ctaY = y + h * (hasTwoLines ? (isV1 ? 0.66 : 0.61) : (isV1 ? 0.61 : 0.565));
          g.appendChild(
            svgEl("rect", {
              x: cx - ctaW / 2,
              y: ctaY,
              width: ctaW,
              height: ctaH,
              rx: ctaH / 2,
              fill: "var(--tint-blue)",
              stroke: "var(--accent-cobalt)",
              "stroke-width": 1.1,
              class: "cta-pill-bg",
            })
          );
          g.appendChild(
            svgEl(
              "text",
              {
                x: cx,
                y: ctaY + ctaH * 0.69,
                "text-anchor": "middle",
                "font-size": isV1 ? 11.2 : isV3 ? 9.2 : 10,
                "font-weight": 700,
                fill: "var(--accent-cobalt)",
                class: "cta-pill-text",
              },
              "Открыть модель ->"
            )
          );
        } else {
          // Внешняя подсистема (1- или 2-строчная подпись с аккуратными отступами)
          const cx = x + w / 2;
          const hasTwoLines = node.label.indexOf("\n") !== -1;
          const showSub = !hasTwoLines && h >= 44 && w >= 115;
          const fontSize = isV1
            ? 15
            : isV3
              ? (hasTwoLines ? 10.6 : node.label.length > 14 ? 10.5 : 11.3)
              : (hasTwoLines ? 11.8 : 12.8);
          const lineH = isV3 ? 12.5 : 14;
          const centerY = showSub ? y + h * 0.43 : y + h * 0.54;

          appendMultilineText(
            g,
            cx,
            centerY,
            node.label,
            {
              "font-size": fontSize,
              "font-weight": 700,
              fill: "var(--ink-title)",
            },
            lineH
          );

          if (showSub) {
            const subTxt = meta.status;
            const isStub = subTxt === "В v1.1 заглушка проката";
            g.appendChild(
              svgEl(
                "text",
                {
                  x: cx,
                  y: y + h * 0.75,
                  "text-anchor": "middle",
                  "font-size": isV1 ? 10.2 : isV3 ? 8.3 : 9.4,
                  "font-weight": 600,
                  fill: isStub ? "var(--accent-amber)" : "var(--ink-muted)",
                },
                subTxt
              )
            );
          }
        }
      }

      g.addEventListener("mouseenter", function () {
        highlightConnections(node.id);
      });
      g.addEventListener("mouseleave", function () {
        highlightConnections(state.macroSelectedNode);
      });

      attachSvgButtonActivation(g, function () {
        if (isImpl) {
          openProducerView(cleanLabel);
        } else {
          state.macroSelectedNode = state.macroSelectedNode === node.id ? null : node.id;
          const selectedId = state.macroSelectedNode;
          nodesLayer.querySelectorAll(".svg-node").forEach((n) => {
            n.classList.toggle("is-selected", Boolean(selectedId) && n.dataset.nodeId === selectedId);
          });
          highlightConnections(selectedId);
          renderMacroInspector(selectedId ? node : null);
          persistState();
          announce(selectedId ? "Выбран узел: " + cleanLabel : "Снят выбор узла");
        }
      });

      nodesLayer.appendChild(g);
    });

    svg.appendChild(edgesLayer);
    svg.appendChild(nodesLayer);
    svg.appendChild(labelsLayer);
    wrap.appendChild(svg);

    // Легенда стрелок
    const legEl = document.getElementById("macro-legend");
    legEl.innerHTML = spec.legend
      .map(
        (l) =>
          '<span class="legend-item"><span class="legend-swatch" style="background:' +
          PALETTE[l.color] +
          '"></span><span>' +
          escapeHtml(l.label) +
          "</span></span>"
      )
      .join("");

    // Компактная 1-строчная полоса направлений развития внутри той же карточки
    const notesEl = document.getElementById("macro-notes-strip");
    notesEl.innerHTML =
      '<span class="notes-inline-title">' +
      escapeHtml(spec.notesTitle) +
      ':</span><ul class="notes-inline-list">' +
      spec.notes.map((it) => "<li>" + escapeHtml(it) + "</li>").join("") +
      "</ul>";

    if (state.macroSelectedNode) {
      const found = spec.nodes.find((n) => n.id === state.macroSelectedNode);
      if (found && !(NODE_META[found.meta] && NODE_META[found.meta].implemented)) {
        highlightConnections(found.id);
        renderMacroInspector(found);
        return;
      }
      state.macroSelectedNode = null;
    }
    renderMacroInspector(null);
  }

  function renderMacroInspector(node) {
    const el = document.getElementById("macro-inspector");
    const spec = MACRO_SPECS[state.macroVersion];
    const implNodes = spec.nodes.filter((n) => NODE_META[n.meta] && NODE_META[n.meta].implemented);
    const primaryNode = implNodes[0];
    const primaryLabel = primaryNode ? flatLabel(primaryNode.label) : "Производитель медиапродукта";
    const producersMention = implNodes.length > 1 ? "Производитель 1 и 2" : primaryLabel;

    if (!node) {
      const bInside = DOCS.site.boundaries[0];
      const bStub = DOCS.site.boundaries[1];
      el.innerHTML =
        '<div class="inspector-head inspector-head-clean">' +
        '  <h3 class="inspector-title">Границы прототипа на карте ' + escapeHtml(spec.code) + "</h3>" +
        "</div>" +
        '<div class="inspector-block">' +
        '  <h4 class="inspector-quiet-label">' + escapeHtml(bInside.label) + "</h4>" +
        '  <p class="inspector-text">' + escapeHtml(bInside.text) + "</p>" +
        "</div>" +
        '<div class="inspector-block">' +
        '  <h4 class="inspector-quiet-label">' + escapeHtml(bStub.label) + "</h4>" +
        '  <p class="inspector-text">' + escapeHtml(bStub.text) + "</p>" +
        "</div>" +
        '<div class="inspector-highlight">' +
        "  Витрина: <strong>" + fmtInt(CL.total_top100) + "</strong> фильмов (<strong>" + fmtInt(CL.confirmed_movies) + "</strong> " + ruPlural(CL.confirmed_movies, "кинофильм", "кинофильма", "кинофильмов") + " + " + fmtInt(CL.theatrical_specials) + " " + ruPlural(CL.theatrical_specials, "спецпоказ", "спецпоказа", "спецпоказов") + ", <strong>" + fmtInt(CL.tv_movies) + "</strong> телефильмов), " + STUDIO_COUNT + " студий (" + escapeHtml(DATA.meta.epoch) + ")." +
        "</div>" +
        '<button type="button" id="inspector-open-producer" class="btn btn-primary inspector-cta">Открыть модель производителя (v1.1) -&gt;</button>';

      document.getElementById("inspector-open-producer").addEventListener("click", function () {
        openProducerView(primaryLabel);
      });
      return;
    }

    const meta = NODE_META[node.meta];
    const displayTitle = node.meta === "set_films" ? meta.title : flatLabel(node.label);
    el.innerHTML =
      '<div class="inspector-head inspector-head-clean">' +
      '  <div class="inspector-badges">' +
      "    " + renderStatusPillHtml(meta.status) +
      "  </div>" +
      '  <h3 class="inspector-title">' + escapeHtml(displayTitle) + "</h3>" +
      "</div>" +
      '<div class="inspector-block">' +
      '  <h4 class="inspector-quiet-label">Роль в экосистеме ' + escapeHtml(spec.code) + "</h4>" +
      '  <p class="inspector-text">' + escapeHtml(meta.role) + "</p>" +
      "</div>" +
      '<div class="inspector-block">' +
      '  <h4 class="inspector-quiet-label">Интерфейс стыковки</h4>' +
      '  <div class="inspector-highlight inspector-highlight-subtle">' + escapeHtml(meta.iface) + "</div>" +
      "</div>" +
      '<div class="inspector-block">' +
      '  <h4 class="inspector-quiet-label">Статус и границы v1.1</h4>' +
      '  <p class="inspector-text">' + escapeHtml(meta.scope) + "</p>" +
      "</div>" +
      '<button type="button" id="inspector-open-producer-alt" class="btn btn-primary inspector-cta">Открыть модель производителя v1.1 -&gt;</button>';

    document.getElementById("inspector-open-producer-alt").addEventListener("click", function () {
      openProducerView(primaryLabel);
    });
  }

  // --- Переключение между Макро-видом и Производителем ---
  function openProducerView(entryLabel, options) {
    const opts = options || {};
    const resolvedLabel = entryLabel || DEFAULT_ENTRY_LABEL;
    state.view = "producer";
    state.producerEntryLabel = resolvedLabel;
    document.getElementById("macro-view").hidden = true;
    document.getElementById("producer-view").hidden = false;

    const code = MACRO_SPECS[state.macroVersion].code;
    document.getElementById("back-to-macro-label").textContent = "Назад к " + code;
    const baseProducerContext =
      DOCS.producer.containers
        .slice(0, 3)
        .map((c) => c.title.replace(/^\d+\.\s*/, ""))
        .join(" · ");
    document.getElementById("producer-entry-context").textContent =
      resolvedLabel === "Производитель 2"
        ? "Производитель 2 (" + STUDIO_COUNT + " студий на общем ядре v1.1)"
        : baseProducerContext;

    const isSchema = state.producerTab !== "sim";
    state.producerTab = isSchema ? "schema" : "sim";
    document.getElementById("panel-producer-schema").hidden = !isSchema;
    document.getElementById("panel-producer-sim").hidden = isSchema;
    syncTablistSelection("producer-tablist", (tab) => tab.dataset.ptab === state.producerTab);

    renderProducerSchema();
    renderProducerInspector(state.producerSelectedBlock);
    if (!isSchema) {
      renderSimulationView();
    }
    updatePageTitle();
    if (!opts.skipPersist) {
      persistState();
    }
    announce("Открыта модель агента Производитель медиапродукта v1.1");
    if (!opts.skipFocus) {
      document.getElementById("back-to-macro").focus();
    }
  }

  function backToMacroView(options) {
    const opts = options || {};
    stopPlayback();
    state.view = "macro";
    document.getElementById("producer-view").hidden = true;
    document.getElementById("macro-view").hidden = false;
    updatePageTitle();
    if (!opts.skipPersist) {
      persistState();
    }
    announce("Возврат к макросхеме " + MACRO_SPECS[state.macroVersion].code);
  }

  // --- Внутренняя схема Производителя (геометрия контейнеров; заголовки из DOCS.producer.containers) ---
  const PRODUCER_CONTAINER_LAYOUT = [
    { x: 3, y: 45, w: 47, h: 53, face: "slate_face", edge: "slate_edge", dashed: true },
    { x: 58, y: 45, w: 52, h: 53, face: "emerald_face", edge: "emerald_edge", dashed: false },
    { x: 118, y: 45, w: 47, h: 53, face: "amber_face", edge: "amber_edge", dashed: false },
    { x: 3, y: 16.2, w: 162, h: 21.2, face: "blue_face", edge: "blue_edge", dashed: true },
    { x: 3, y: 2.0, w: 162, h: 11.6, face: "violet_face", edge: "violet_edge", dashed: false },
  ];
  const PRODUCER_CONTAINERS = PRODUCER_CONTAINER_LAYOUT.map((geom, idx) =>
    Object.assign({}, geom, { title: DOCS.producer.containers[idx].svg_title })
  );

  const PRODUCER_STRAIGHT_ARROWS = [
    {
      p0: [84, 80.2], p1: [84, 77.3], color: "emerald_edge",
      from: ["greenlight"], to: ["vector"],
      groups: ["gl-vec"], hoverGroup: "gl-vec",
    },
    {
      p0: [84, 61.5], p1: [84, 58.8], color: "emerald_edge",
      from: ["vector"], to: ["stages"],
      groups: ["vec-stg"], hoverGroup: "vec-stg",
    },
    {
      p0: [141.5, 80.2], p1: [141.5, 77.3], color: "amber_edge",
      from: ["calendar"], to: ["release"],
      groups: ["cal-rel"], hoverGroup: "cal-rel",
    },
    {
      p0: [141.5, 61.5], p1: [141.5, 58.8], color: "amber_edge",
      from: ["release"], to: ["capital_update"],
      groups: ["rel-cap"], hoverGroup: "rel-cap",
    },
    {
      p0: [114.5, 25.4], p1: [108.3, 25.4], color: "blue_edge",
      from: ["fb_eval"], to: ["fb_shift"],
      groups: ["fb-ev-sh"], hoverGroup: "fb-ev-sh",
    },
    {
      p0: [59.7, 25.4], p1: [53.5, 25.4], color: "violet_edge",
      from: ["fb_shift"], to: ["fb_return"],
      groups: ["fb-sh-ret"], hoverGroup: "fb-sh-ret",
    },
    {
      p0: [141.5, 45.0], p1: [141.5, 37.4], color: "blue_edge",
      from: ["release"], to: ["fb_eval"],
      groups: ["rel-fb"], hoverGroup: "rel-fb",
    },
    {
      p0: [26.5, 37.4], p1: [26.5, 45.0], color: "violet_edge",
      from: ["fb_return"], to: ["capital", "talent", "crew"],
      groups: ["fb-in"], hoverGroup: "fb-in",
    },
    {
      p0: [54.0, 86.3], p1: [60.0, 86.3], color: "company_edge",
      from: ["capital", "talent", "crew"], to: ["greenlight"],
      groups: ["cap-gl", "tal-gl", "crew-gl", "bus-gl"], hoverGroup: "bus-gl",
    },
    {
      p0: [114.0, 86.3], p1: [120.0, 86.3], color: "emerald_edge",
      from: ["stages"], to: ["calendar"],
      groups: ["stages-cal"], hoverGroup: "stages-cal",
    },
  ];

  const PRODUCER_ORTHO_LINES = [
    {
      x0: 48, y0: 86.3, x1: 54, y1: 86.3, color: "company_edge",
      from: ["capital"], to: ["greenlight"],
      groups: ["cap-gl", "bus-gl"], hoverGroup: "cap-gl",
    },
    {
      x0: 48, y0: 69.4, x1: 54, y1: 69.4, color: "company_edge",
      from: ["talent"], to: ["greenlight"],
      groups: ["tal-gl", "bus-gl"], hoverGroup: "tal-gl",
    },
    {
      x0: 48, y0: 52.9, x1: 54, y1: 52.9, color: "company_edge",
      from: ["crew"], to: ["greenlight"],
      groups: ["crew-gl", "bus-gl"], hoverGroup: "crew-gl",
    },
    {
      x0: 54, y0: 69.4, x1: 54, y1: 86.3, color: "company_edge",
      from: ["talent", "crew"], to: ["greenlight"],
      groups: ["tal-gl", "crew-gl", "bus-gl"], hoverGroup: "bus-gl",
    },
    {
      x0: 54, y0: 52.9, x1: 54, y1: 69.4, color: "company_edge",
      from: ["crew"], to: ["greenlight"],
      groups: ["crew-gl", "bus-gl"], hoverGroup: "crew-gl",
    },
    {
      x0: 108, y0: 52.9, x1: 114, y1: 52.9, color: "emerald_edge",
      from: ["stages"], to: ["calendar"],
      groups: ["stages-cal"], hoverGroup: "stages-cal",
    },
    {
      x0: 114, y0: 52.9, x1: 114, y1: 86.3, color: "emerald_edge",
      from: ["stages"], to: ["calendar"],
      groups: ["stages-cal"], hoverGroup: "stages-cal",
    },
  ];

  let activeSelectProducerBlock = null;

  function sameIdSet(a, b) {
    if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false;
    return a.every((id) => b.includes(id));
  }

  function resolveEdgeTooltipEntries(seg) {
    const edges = (DATA.producer_connections && DATA.producer_connections.edges) || [];
    const exact = edges.find((e) => sameIdSet(e.from, seg.from) && sameIdSet(e.to, seg.to));
    if (exact) {
      return [exact];
    }
    const merged = edges.filter(
      (e) => e.from.every((id) => seg.from.includes(id)) && sameIdSet(e.to, seg.to)
    );
    if (merged.length > 0) {
      return merged;
    }
    throw new Error(
      "Не найдена каноническая связь в DATA.producer_connections.edges для " +
        seg.from.join(",") +
        " -> " +
        seg.to.join(",")
    );
  }

  function renderProducerSchema() {
    const wrap = document.getElementById("producer-svg-container");
    wrap.innerHTML = "";

    const minX = 1.5, maxX = 166.5, minY = 0.8, maxY = 99.6, S = 6.2;
    const W = Math.round((maxX - minX) * S);
    const H = Math.round((maxY - minY) * S);
    const tx = (x) => +((x - minX) * S).toFixed(2);
    const ty = (y) => +((maxY - y) * S).toFixed(2);

    const svg = svgEl("svg", {
      viewBox: "0 0 " + W + " " + H,
      preserveAspectRatio: "xMidYMid meet",
      role: "img",
      "aria-label": "Внутренняя схема агента Производитель медиапродукта. Все 12 блоков кликабельны.",
    });
    svg.appendChild(svgEl("title", null, "Схема агента Производитель медиапродукта"));

    const defs = svgEl("defs");
    createArrowMarkers(defs, "p-arr", ["company_edge", "emerald_edge", "amber_edge", "blue_edge", "violet_edge"]);
    svg.appendChild(defs);

    // Контейнеры (4 секции + нижний задел форматов)
    PRODUCER_CONTAINERS.forEach((c) => {
      svg.appendChild(
        svgEl("rect", {
          x: tx(c.x),
          y: ty(c.y + c.h),
          width: (c.w * S).toFixed(2),
          height: (c.h * S).toFixed(2),
          rx: 10,
          fill: PALETTE[c.face],
          stroke: PALETTE[c.edge],
          "stroke-width": 1.6,
          "stroke-dasharray": c.dashed ? "6 4" : null,
        })
      );
      svg.appendChild(
        svgEl(
          "text",
          {
            x: tx(c.x + c.w * 0.5),
            y: ty(c.y + c.h - 2.6),
            "text-anchor": "middle",
            "font-size": 10.6,
            "font-weight": 800,
            "letter-spacing": "0.02em",
            fill: PALETTE[c.edge],
          },
          c.title
        )
      );
    });

    const edgesLayer = svgEl("g");
    const tooltip = document.createElement("div");
    tooltip.className = "producer-edge-tooltip";
    tooltip.hidden = true;

    function showEdgeTooltip(evt, entries) {
      if (!Array.isArray(entries) || entries.length === 0) return;
      if (entries.length === 1) {
        tooltip.textContent = entries[0].why;
      } else {
        tooltip.innerHTML = entries
          .map(
            (e) =>
              '<div class="producer-edge-tooltip-item"><strong>' +
              escapeHtml(e.from_label) +
              ":</strong> " +
              escapeHtml(e.why) +
              "</div>"
          )
          .join("");
      }
      tooltip.hidden = false;
      const rect = wrap.getBoundingClientRect();
      const relX = evt.clientX - rect.left;
      const relY = evt.clientY - rect.top;
      const tw = tooltip.offsetWidth || 220;
      const th = tooltip.offsetHeight || 32;
      const left = Math.max(8, Math.min(rect.width - tw - 8, relX - tw * 0.5));
      const top = relY - th - 12 >= 8 ? relY - th - 12 : Math.min(rect.height - th - 8, relY + 14);
      tooltip.style.left = left.toFixed(1) + "px";
      tooltip.style.top = top.toFixed(1) + "px";
    }

    function hideEdgeTooltip() {
      tooltip.hidden = true;
    }

    function setHoveredEdgeGroup(groupId, active) {
      if (!groupId) return;
      edgesLayer.querySelectorAll(".producer-edge").forEach((edge) => {
        const groups = (edge.dataset.edgeGroup || "").split(" ");
        if (groups.includes(groupId)) {
          edge.classList.toggle("is-hovered", active);
        }
      });
    }

    function addProducerEdge(x1, y1, x2, y2, color, markerId, meta) {
      const edgeGroups = Array.isArray(meta.groups) && meta.groups.length > 0 ? meta.groups : ["edge"];
      const hoverGroup = meta.hoverGroup || edgeGroups[0];
      const tooltipEntries = resolveEdgeTooltipEntries(meta);
      const g = svgEl("g", {
        class: "svg-edge producer-edge",
        "data-from": meta.from.join(","),
        "data-to": meta.to.join(","),
        "data-edge-group": edgeGroups.join(" "),
      });
      g.appendChild(
        svgEl("line", {
          x1: x1,
          y1: y1,
          x2: x2,
          y2: y2,
          stroke: PALETTE[color],
          "stroke-width": 2.1,
          "stroke-linecap": "round",
          "marker-end": markerId ? "url(#" + markerId + ")" : null,
          class: "producer-edge-line",
        })
      );
      g.appendChild(
        svgEl("line", {
          x1: x1,
          y1: y1,
          x2: x2,
          y2: y2,
          stroke: "transparent",
          "stroke-width": 14,
          "stroke-linecap": "round",
          class: "producer-edge-hit",
        })
      );
      g.addEventListener("mouseenter", function (evt) {
        setHoveredEdgeGroup(hoverGroup, true);
        showEdgeTooltip(evt, tooltipEntries);
      });
      g.addEventListener("mousemove", function (evt) {
        showEdgeTooltip(evt, tooltipEntries);
      });
      g.addEventListener("mouseleave", function () {
        setHoveredEdgeGroup(hoverGroup, false);
        hideEdgeTooltip();
      });
      edgesLayer.appendChild(g);
    }

    // Ортогональные шины
    PRODUCER_ORTHO_LINES.forEach((seg) => {
      addProducerEdge(tx(seg.x0), ty(seg.y0), tx(seg.x1), ty(seg.y1), seg.color, null, seg);
    });

    // Стрелки
    PRODUCER_STRAIGHT_ARROWS.forEach((a) => {
      addProducerEdge(tx(a.p0[0]), ty(a.p0[1]), tx(a.p1[0]), ty(a.p1[1]), a.color, "p-arr-end-" + a.color, a);
    });

    svg.appendChild(edgesLayer);

    // Подписи стрелок
    const lblReady = svgEl("g", { "pointer-events": "none" });
    lblReady.appendChild(svgEl("rect", { x: tx(114) - 27, y: ty(69.5) - 16, width: 54, height: 31, rx: 5, fill: "var(--bg-page)", opacity: 0.94 }));
    lblReady.appendChild(svgEl("text", { x: tx(114), y: ty(69.5) - 3, "text-anchor": "middle", "font-size": 10.2, "font-weight": 700, fill: "var(--accent-emerald)" }, "готовый"));
    lblReady.appendChild(svgEl("text", { x: tx(114), y: ty(69.5) + 10, "text-anchor": "middle", "font-size": 10.2, "font-weight": 700, fill: "var(--accent-emerald)" }, "продукт"));
    svg.appendChild(lblReady);

    svg.appendChild(
      svgEl("text", { x: tx(139.2), y: ty(41.0), "text-anchor": "end", "font-size": 10.4, "font-weight": 700, fill: "var(--accent-cobalt)", "pointer-events": "none" }, "релиз и прокат")
    );
    svg.appendChild(
      svgEl("text", { x: tx(29.0), y: ty(41.0), "text-anchor": "start", "font-size": 10.4, "font-weight": 700, fill: "var(--accent-violet)", "pointer-events": "none" }, "обновленное доверие и репутация")
    );

    const nodesLayer = svgEl("g");

    function highlightProducerEdges(blockId) {
      const isMainBlock = Boolean(blockId && PRODUCER_BLOCKS[blockId]);
      edgesLayer.querySelectorAll(".producer-edge").forEach((edge) => {
        if (!isMainBlock) {
          edge.classList.remove("is-dimmed", "is-highlighted");
          return;
        }
        const fromIds = (edge.dataset.from || "").split(",");
        const toIds = (edge.dataset.to || "").split(",");
        const match = fromIds.includes(blockId) || toIds.includes(blockId);
        edge.classList.toggle("is-highlighted", match);
        edge.classList.toggle("is-dimmed", !match);
      });
    }

    function selectBlock(blockId) {
      state.producerSelectedBlock = blockId;
      nodesLayer.querySelectorAll(".svg-node").forEach((n) => {
        const active = n.dataset.blockId === blockId;
        n.classList.toggle("is-selected", active);
        n.setAttribute("aria-pressed", active ? "true" : "false");
        const ring = n.querySelector(".sel-ring");
        if (ring) ring.setAttribute("opacity", active ? "1" : "0");
      });
      highlightProducerEdges(blockId);
      renderProducerInspector(blockId);
      persistState();
    }

    activeSelectProducerBlock = selectBlock;

    // 12 основных кликабельных блоков
    Object.values(PRODUCER_BLOCKS).forEach((box) => {
      const x = tx(box.x);
      const y = ty(box.y + box.h);
      const w = box.w * S;
      const h = box.h * S;
      const isSelected = state.producerSelectedBlock === box.id;

      const g = svgEl("g", {
        class: "svg-node" + (isSelected ? " is-selected" : ""),
        role: "button",
        tabindex: "0",
        "aria-pressed": isSelected ? "true" : "false",
        "data-block-id": box.id,
        "aria-label": box.title + " (" + box.status + ")",
      });

      g.appendChild(
        svgEl("rect", {
          x: x - 3,
          y: y - 3,
          width: w + 6,
          height: h + 6,
          rx: 10.5,
          fill: "none",
          stroke: "var(--accent-cobalt)",
          "stroke-width": 2.4,
          opacity: isSelected ? 1 : 0,
          class: "sel-ring",
        })
      );

      g.appendChild(
        svgEl("rect", {
          x: x,
          y: y,
          width: w,
          height: h,
          rx: 8,
          fill: PALETTE[box.face],
          stroke: PALETTE[box.edge],
          "stroke-width": isSelected ? 2.4 : 1.65,
          class: "node-shape",
        })
      );

      // Аккуратный индикатор параметров для блоков v1
      const hasParams = Boolean(DATA.reference_params.producer_blocks[box.id]);
      if (hasParams) {
        g.appendChild(
          svgEl("circle", {
            cx: x + w - 10,
            cy: y + 10,
            r: 3.4,
            fill: PALETTE[box.edge],
            opacity: 0.78,
          })
        );
      }

      const cx = x + w / 2;
      const titleY = y + (box.bodyLines.length >= 4 ? 17 : 20);
      g.appendChild(
        svgEl(
          "text",
          {
            x: cx,
            y: titleY,
            "text-anchor": "middle",
            "font-size": box.title.length > 28 ? 11.1 : 12.2,
            "font-weight": 700,
            fill: "var(--ink-title)",
          },
          box.title
        )
      );

      const lineStep = box.bodyLines.length >= 4 ? 13.5 : 14.5;
      box.bodyLines.forEach((line, idx) => {
        g.appendChild(
          svgEl(
            "text",
            {
              x: cx,
              y: titleY + 17 + idx * lineStep,
              "text-anchor": "middle",
              "font-size": 10.4,
              fill: "var(--ink-body)",
            },
            line
          )
        );
      });

      attachSvgButtonActivation(g, function () {
        selectBlock(box.id);
        announce("Выбран блок: " + box.title);
      });

      nodesLayer.appendChild(g);
    });

    // 3 нижние пилюли форматов (тоже кликабельны)
    FORMAT_PILLS.forEach((pill) => {
      const x = tx(pill.x);
      const y = ty(pill.y + pill.h);
      const w = pill.w * S;
      const h = pill.h * S;
      const isSelected = state.producerSelectedBlock === pill.id;

      const g = svgEl("g", {
        class: "svg-node" + (isSelected ? " is-selected" : ""),
        role: "button",
        tabindex: "0",
        "aria-pressed": isSelected ? "true" : "false",
        "data-block-id": pill.id,
        "aria-label": pill.title,
      });

      g.appendChild(
        svgEl("rect", {
          x: x - 2.5,
          y: y - 2.5,
          width: w + 5,
          height: h + 5,
          rx: 9,
          fill: "none",
          stroke: "var(--accent-cobalt)",
          "stroke-width": 2.2,
          opacity: isSelected ? 1 : 0,
          class: "sel-ring",
        })
      );

      g.appendChild(
        svgEl("rect", {
          x: x,
          y: y,
          width: w,
          height: h,
          rx: 7,
          fill: "var(--bg-card)",
          stroke: PALETTE[pill.edge],
          "stroke-width": isSelected ? 2.2 : 1.4,
          class: "node-shape",
        })
      );

      const cx = x + w / 2;
      g.appendChild(
        svgEl("text", { x: cx, y: y + 15.5, "text-anchor": "middle", "font-size": 11.2, "font-weight": 700, fill: "var(--ink-title)" }, pill.title)
      );
      g.appendChild(
        svgEl("text", { x: cx, y: y + 30.5, "text-anchor": "middle", "font-size": 9.8, fill: "var(--ink-muted)" }, pill.body)
      );

      attachSvgButtonActivation(g, function () {
        selectBlock(pill.id);
        announce("Выбран формат: " + pill.title);
      });

      nodesLayer.appendChild(g);
    });

    svg.appendChild(nodesLayer);
    wrap.appendChild(svg);
    wrap.appendChild(tooltip);
    highlightProducerEdges(state.producerSelectedBlock);
  }

  function groupBlockConnections(items) {
    const groups = [];
    const byWhy = new Map();
    (items || []).forEach((item) => {
      let grp = byWhy.get(item.why);
      if (!grp) {
        grp = { peers: [], why: item.why };
        byWhy.set(item.why, grp);
        groups.push(grp);
      }
      if (!grp.peers.some((p) => p.peer_id === item.peer_id)) {
        grp.peers.push({ peer_id: item.peer_id, peer_title: item.peer_title });
      }
    });
    return groups;
  }

  function renderConnectionGroupHtml(dirLabel, items) {
    const grouped = groupBlockConnections(items);
    if (grouped.length === 0) return "";
    const listHtml = grouped
      .map((grp) => {
        const peersHtml = grp.peers
          .map(
            (p) =>
              '<button type="button" class="inspector-link-peer" data-jump-block="' +
              escapeHtml(p.peer_id) +
              '">' +
              escapeHtml(p.peer_title) +
              "</button>"
          )
          .join("");
        return (
          '<li class="inspector-link-item">' +
          '<span class="inspector-link-peers">' + peersHtml + "</span> " +
          '<span class="inspector-link-why">' + escapeHtml(grp.why) + "</span>" +
          "</li>"
        );
      })
      .join("");
    return (
      '<div class="inspector-link-group">' +
      '  <span class="inspector-link-dir">' + dirLabel + "</span>" +
      '  <ul class="inspector-link-list">' + listHtml + "</ul>" +
      "</div>"
    );
  }

  function renderBlockLinksHtml(blockId) {
    const entry =
      DATA.producer_connections &&
      DATA.producer_connections.by_block &&
      DATA.producer_connections.by_block[blockId];
    if (!entry) return "";
    const inHtml = renderConnectionGroupHtml("Получает &lt;-", entry.incoming);
    const outHtml = renderConnectionGroupHtml("Передает -&gt;", entry.outgoing);
    if (!inHtml && !outHtml) return "";
    return (
      '<div class="inspector-links-row">' +
      '  <span class="inspector-quiet-label">Связи</span>' +
      '  <div class="inspector-links-groups">' +
      inHtml +
      outHtml +
      "  </div>" +
      "</div>"
    );
  }

  function renderProducerInspector(blockId) {
    const el = document.getElementById("producer-inspector");
    const block = PRODUCER_BLOCKS[blockId] || FORMAT_PILLS.find((p) => p.id === blockId) || PRODUCER_BLOCKS.capital;
    const paramsList = DATA.reference_params.producer_blocks[block.id] || [];
    const dataFiles = (DATA.data_sources_by_block && DATA.data_sources_by_block[block.id]) || [];
    const activeTab = normalizeInspectorTab(state.producerInspectorTab);
    const isOverview = activeTab === "overview";
    const isParams = activeTab === "params";
    const isSources = activeTab === "sources";

    const footerLinksHtml =
      '<div class="inspector-footer-links' + (paramsList.length > 0 ? " is-dual" : "") + '">' +
      (paramsList.length > 0
        ? '  <button type="button" id="inspector-goto-params" class="inspector-footer-link">' +
          '    <span>Параметры (' + paramsList.length + ")</span>" +
          '    <span class="inspector-footer-arrow" aria-hidden="true">-&gt;</span>' +
          "  </button>"
        : "") +
      '  <button type="button" id="inspector-goto-sources" class="inspector-footer-link">' +
      '    <span>Данные (' + dataFiles.length + ")</span>" +
      '    <span class="inspector-footer-arrow" aria-hidden="true">-&gt;</span>' +
      "  </button>" +
      "</div>";

    let paramsSectionHtml = "";
    if (paramsList.length > 0) {
      const paramItemsHtml = paramsList
        .map((p) => {
          const isShortVal = String(p.value || "").length <= 28;
          const valClass = "param-spec-value tabular-nums " + (isShortVal ? "param-spec-value-nowrap" : "param-spec-value-wrap");
          const valHtml = formatParamValueHtml(p.value);
          const whereHtml = renderParamWhereHtml(p.where_file, p.where_key);
          const badgesHtml = Array.isArray(p.badges) && p.badges.length > 0
            ? ' <span class="param-spec-badges">' + renderBadgesHtml(p.badges, p.citation_id, p.label) + "</span>"
            : "";

          let detailRowsHtml = "";
          if (p.formula) {
            detailRowsHtml =
              '    <dt class="param-spec-meta-label">Формула</dt>' +
              '    <dd class="param-spec-meta-val"><div class="param-spec-formula">' + escapeHtml(p.formula) + "</div></dd>" +
              '    <dt class="param-spec-meta-label">Пояснение</dt>' +
              '    <dd class="param-spec-meta-val param-spec-how">' +
              '      <span class="param-spec-how-text">' + escapeHtml(p.justification) + "</span>" +
              badgesHtml +
              "    </dd>";
          } else {
            const detailLabel = p.detail_label || "Правило";
            detailRowsHtml =
              '    <dt class="param-spec-meta-label">' + escapeHtml(detailLabel) + "</dt>" +
              '    <dd class="param-spec-meta-val param-spec-how">' +
              '      <span class="param-spec-how-text">' + escapeHtml(p.justification) + "</span>" +
              badgesHtml +
              "    </dd>";
          }

          return (
            '<article class="param-spec-item">' +
            '  <div class="param-spec-top' + (isShortVal ? "" : " param-spec-top-stack") + '">' +
            '    <span class="param-spec-name">' + escapeHtml(p.label) + "</span>" +
            '    <span class="' + valClass + '">' + valHtml + "</span>" +
            "  </div>" +
            '  <dl class="param-spec-meta">' +
            '    <dt class="param-spec-meta-label">Где хранится</dt>' +
            '    <dd class="param-spec-meta-val param-spec-where">' + whereHtml + "</dd>" +
            detailRowsHtml +
            "  </dl>" +
            "</article>"
          );
        })
        .join("");

      paramsSectionHtml =
        '<div class="inspector-params-section">' +
        '  <div class="inspector-section-head">' +
        '    <span class="inspector-quiet-label">Параметры блока</span>' +
        '    <span class="inspector-count-pill tabular-nums">' + paramsList.length + "</span>" +
        "  </div>" +
        '  <div class="param-spec-card" role="region" aria-label="Параметры выбранного блока модели">' +
        '    <div class="param-spec-colhead" aria-hidden="true">' +
        "      <span>Параметр</span>" +
        "      <span>Значение</span>" +
        "    </div>" +
        '    <div class="param-spec-list">' + paramItemsHtml + "</div>" +
        "  </div>" +
        "</div>";
    } else {
      const emptyNotes = DOCS.producer.empty_params_notes;
      let emptyNote = emptyNotes.formats_future;
      if (block.id === "crew") emptyNote = emptyNotes.crew;
      else if (block.id.startsWith("fb_")) emptyNote = emptyNotes.v12;
      else if (block.id === "fmt_cinema") emptyNote = emptyNotes.fmt_cinema;
      paramsSectionHtml = '<p class="inspector-empty-params">' + escapeHtml(emptyNote) + "</p>";
    }

    const dataFilesHtml = dataFiles
      .map((f) => {
        const fieldsHtml = Array.isArray(f.fields) && f.fields.length > 0
          ? '<dt class="data-file-meta-label">Поля</dt>' +
            '<dd class="data-file-meta-val data-file-fields">' + renderLineageFieldsHtml(f.fields) + "</dd>"
          : "";
        return (
          '<article class="data-file-item">' +
          '  <div class="data-file-top">' +
          '    <span class="data-file-name code-tok-file">' + escapeHtml(f.file) + "</span>" +
          '    <span class="data-file-role">' + escapeHtml(f.role) + "</span>" +
          "  </div>" +
          '  <dl class="data-file-meta">' +
          '    <dt class="data-file-meta-label">Назначение</dt>' +
          '    <dd class="data-file-meta-val data-file-purpose">' + escapeHtml(f.purpose) + "</dd>" +
          fieldsHtml +
          "  </dl>" +
          "</article>"
        );
      })
      .join("");

    const lineageTableHtml =
      '<div class="inspector-lineage">' +
      '  <div class="inspector-section-head">' +
      '    <span class="inspector-quiet-label">Файлы и поля в рантайме</span>' +
      '    <span class="inspector-count-pill tabular-nums">' + dataFiles.length + "</span>" +
      "  </div>" +
      '  <div class="data-file-card" role="region" aria-label="Файлы и колонки блока в рантайме">' +
      '    <div class="data-file-list">' + dataFilesHtml + "</div>" +
      "  </div>" +
      "</div>";

    const linksHtml = renderBlockLinksHtml(block.id);

    el.innerHTML =
      '<div class="inspector-head inspector-head-clean">' +
      '  <div class="inspector-badges">' +
      "    " + renderStatusPillHtml(block.status) +
      "  </div>" +
      '  <h3 class="inspector-title">' + escapeHtml(block.title) + "</h3>" +
      "</div>" +
      '<div id="producer-inspector-tablist" class="inspector-tabs" role="tablist" aria-label="Разделы инспектора блока">' +
      '  <button type="button" role="tab" id="pitab-overview" class="inspector-tab-btn" data-itab="overview" aria-selected="' + (isOverview ? "true" : "false") + '" tabindex="' + (isOverview ? "0" : "-1") + '">Обзор</button>' +
      '  <button type="button" role="tab" id="pitab-params" class="inspector-tab-btn" data-itab="params" aria-selected="' + (isParams ? "true" : "false") + '" tabindex="' + (isParams ? "0" : "-1") + '">Параметры</button>' +
      '  <button type="button" role="tab" id="pitab-sources" class="inspector-tab-btn" data-itab="sources" aria-selected="' + (isSources ? "true" : "false") + '" tabindex="' + (isSources ? "0" : "-1") + '">Данные</button>' +
      "</div>" +
      '<div id="pipanel-overview" class="inspector-tabpanel inspector-tabpanel-overview" role="tabpanel" aria-labelledby="pitab-overview"' + (isOverview ? "" : " hidden") + ">" +
      '  <p class="inspector-overview-body">' + escapeHtml(block.mechanics) + "</p>" +
      linksHtml +
      '  <div class="inspector-highlight">' + escapeHtml(block.stat) + "</div>" +
      footerLinksHtml +
      "</div>" +
      '<div id="pipanel-params" class="inspector-tabpanel inspector-tabpanel-params" role="tabpanel" aria-labelledby="pitab-params"' + (isParams ? "" : " hidden") + ">" +
      paramsSectionHtml +
      "</div>" +
      '<div id="pipanel-sources" class="inspector-tabpanel inspector-tabpanel-sources" role="tabpanel" aria-labelledby="pitab-sources"' + (isSources ? "" : " hidden") + ">" +
      lineageTableHtml +
      "</div>";

    const overviewPanel = document.getElementById("pipanel-overview");
    const paramsPanel = document.getElementById("pipanel-params");
    const sourcesPanel = document.getElementById("pipanel-sources");

    const activateInspectorTab = wireTablist("producer-inspector-tablist", function (tab) {
      const next = normalizeInspectorTab(tab.dataset.itab);
      state.producerInspectorTab = next;
      overviewPanel.hidden = next !== "overview";
      paramsPanel.hidden = next !== "params";
      sourcesPanel.hidden = next !== "sources";
      persistState();
    });

    el.querySelectorAll("[data-jump-block]").forEach((btn) => {
      btn.addEventListener("click", function () {
        const targetId = btn.dataset.jumpBlock;
        if (!targetId || !isValidProducerBlock(targetId)) return;
        if (typeof activeSelectProducerBlock === "function") {
          activeSelectProducerBlock(targetId);
        } else {
          state.producerSelectedBlock = targetId;
          renderProducerInspector(targetId);
          persistState();
        }
        const targetBlock = PRODUCER_BLOCKS[targetId] || FORMAT_PILLS.find((p) => p.id === targetId);
        if (targetBlock) {
          announce("Выбран блок: " + targetBlock.title);
        }
      });
    });

    const gotoParamsBtn = document.getElementById("inspector-goto-params");
    if (gotoParamsBtn && activateInspectorTab) {
      gotoParamsBtn.addEventListener("click", function () {
        const paramsTab = document.getElementById("pitab-params");
        if (paramsTab) {
          activateInspectorTab(paramsTab, false);
        }
      });
    }

    const gotoSourcesBtn = document.getElementById("inspector-goto-sources");
    if (gotoSourcesBtn && activateInspectorTab) {
      gotoSourcesBtn.addEventListener("click", function () {
        const sourcesTab = document.getElementById("pitab-sources");
        if (sourcesTab) {
          activateInspectorTab(sourcesTab, false);
        }
      });
    }

    wirePdfCitationButtons(el);
  }

  // --- Живой прогон (1982-1989) ---
  function stopPlayback() {
    const wasPlaying = state.playing;
    state.playing = false;
    if (state.playTimer !== null) {
      clearInterval(state.playTimer);
      state.playTimer = null;
    }
    const btn = document.getElementById("sim-play-btn");
    if (btn) btn.textContent = "Старт";
    if (wasPlaying) {
      persistState();
    }
  }

  function startPlayback() {
    if (state.week >= WEEKS_TOTAL) {
      state.week = 1;
    }
    state.playing = true;
    const btn = document.getElementById("sim-play-btn");
    if (btn) btn.textContent = "Пауза";
    state.playTimer = setInterval(function () {
      state.week = Math.min(WEEKS_TOTAL, state.week + 4);
      document.getElementById("week-scrubber").value = String(state.week);
      renderSimulationDynamic();
      persistState();
      if (state.week >= WEEKS_TOTAL) {
        stopPlayback();
      }
    }, 65);
  }

  function renderSimulationView() {
    const sc = DATA.scenarios[state.scenario];
    document.querySelectorAll(".scenario-btn").forEach((btn) => {
      btn.setAttribute("aria-pressed", btn.dataset.scenario === state.scenario ? "true" : "false");
    });
    document.getElementById("sim-scenario-desc").textContent = sc.description;
    document.getElementById("week-scrubber").value = String(state.week);

    renderSimulationDynamic();
    renderSimSeasonalityChart(sc);
    renderSimGenreChart(sc);
  }

  function renderSimulationDynamic() {
    const sc = DATA.scenarios[state.scenario];
    const lastWeekIdx = WEEKS_TOTAL - 1;
    const idx = Math.max(0, Math.min(lastWeekIdx, state.week - 1));
    const wk = sc.weekly;

    const year = wk.year[idx];
    const woy = wk.woy[idx];
    document.getElementById("scrubber-readout").textContent =
      "Неделя " + state.week + " / " + WEEKS_TOTAL + " · " + year + " (нед. " + woy + ")";

    const cumFilms = wk.cumulative_films[idx];
    const cumMaj = wk.cumulative_major_films[idx];
    const cumInd = cumFilms - cumMaj;
    const alive = wk.alive_majors[idx];
    const bankrupt = wk.cumulative_bankruptcies[idx];
    const pipeline = wk.active_pipeline[idx];
    const returned = wk.cumulative_talents_returned[idx];
    const cumGross = wk.cumulative_gross_musd[idx];

    let cancelledNow = 0;
    sc.studios.forEach((st) => {
      if (!st.alive && st.bankrupt_week !== null && state.week >= st.bankrupt_week) {
        cancelledNow += st.cancelled_projects;
      }
    });

    const kpiGrid = document.getElementById("sim-kpi-grid");
    kpiGrid.innerHTML =
      '<div class="kpi-card">' +
      '  <span class="kpi-label">Вышло фильмов (накопл.)</span>' +
      '  <span class="kpi-value">' + fmtInt(cumFilms) + "</span>" +
      '  <span class="kpi-sub">' + fmtInt(cumMaj) + " крупные студии + " + fmtInt(cumInd) + " независ.</span>" +
      "</div>" +
      '<div class="kpi-card' + (bankrupt > 0 ? " is-alert" : "") + '">' +
      '  <span class="kpi-label">Активных крупных студий</span>' +
      '  <span class="kpi-value">' + alive + " / " + STUDIO_COUNT + "</span>" +
      '  <span class="kpi-sub">' + (bankrupt > 0 ? "Банкротств: " + bankrupt + " (капитал < $0)" : "Банкротств нет") + "</span>" +
      "</div>" +
      '<div class="kpi-card' + (returned > 0 ? " is-alert" : "") + '">' +
      '  <span class="kpi-label">' + (returned > 0 ? "Возврат талантов / конвейер" : "Проектов в производстве") + "</span>" +
      '  <span class="kpi-value">' + (returned > 0 ? fmtInt(returned) + " чел." : fmtInt(pipeline)) + "</span>" +
      '  <span class="kpi-sub">' +
      (returned > 0
        ? "Отменено " + cancelledNow + " проектов · в работе " + pipeline
        : "Активный конвейер " + STUDIO_COUNT + " студий на нед. " + state.week) +
      "</span>" +
      "</div>" +
      '<div class="kpi-card">' +
      '  <span class="kpi-label">Накопленная касса рынка</span>' +
      '  <span class="kpi-value">' + fmtMusd(cumGross) + "</span>" +
      '  <span class="kpi-sub">Сезонность корр. ' + sc.summary.seasonality_corr.toFixed(2) + " (данные и v1.1)</span>" +
      "</div>";

    const capBadge = document.getElementById("capital-chart-badge");
    if (bankrupt > 0) {
      capBadge.className = "pill pill-crimson";
      capBadge.textContent = "Банкротств: " + bankrupt + " · в пул вернулось " + fmtInt(returned) + " талантов";
    } else {
      capBadge.className = "pill pill-emerald";
      capBadge.textContent = "Все " + STUDIO_COUNT + " студий активны";
    }

    renderCapitalChart(sc, idx);
    renderStudioLegend(sc, idx);
  }

  function studioStrokeColor(st) {
    if (st.name === "MGM/UA" && document.documentElement.dataset.theme === "dark") {
      return "#94A3B8";
    }
    return st.color;
  }

  function renderCapitalChart(sc, curIdx) {
    const wrap = document.getElementById("capital-chart-wrap");
    wrap.innerHTML = "";

    const W = 680, H = 310;
    const padL = 56, padR = 20, padT = 16, padB = 26;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const names = DATA.meta.studio_order;
    let maxVal = 200;
    let minVal = 0;
    names.forEach((n) => {
      sc.weekly.capital_musd[n].forEach((v) => {
        if (v > maxVal) maxVal = v;
        if (v < minVal) minVal = v;
      });
    });
    const yMax = Math.ceil(maxVal / 250) * 250;
    const yMin = sc.summary.bankrupt_count > 0 ? -150 : -50;

    const xOf = (i) => padL + (i / 415) * plotW;
    const yOf = (v) => padT + ((yMax - v) / (yMax - yMin)) * plotH;

    const svg = svgEl("svg", {
      viewBox: "0 0 " + W + " " + H,
      preserveAspectRatio: "xMidYMid meet",
      role: "img",
      "aria-label": "График недельного капитала 7 студий за 1982-1989 годы",
    });

    // Горизонтальная сетка Y
    const stepY = yMax > 1800 ? 500 : yMax > 1000 ? 400 : 250;
    for (let yv = 0; yv <= yMax; yv += stepY) {
      const py = yOf(yv);
      svg.appendChild(
        svgEl("line", {
          x1: padL,
          y1: py,
          x2: W - padR,
          y2: py,
          stroke: yv === 0 ? "var(--accent-crimson)" : "var(--border)",
          "stroke-width": yv === 0 ? 1.4 : 1,
          "stroke-dasharray": yv === 0 ? "5 4" : null,
          opacity: yv === 0 ? 0.78 : 0.8,
        })
      );
      svg.appendChild(
        svgEl(
          "text",
          {
            x: padL - 8,
            y: py + 4,
            "text-anchor": "end",
            "font-size": 10.5,
            fill: yv === 0 ? "var(--accent-crimson)" : "var(--ink-muted)",
            "font-weight": yv === 0 ? 700 : 500,
          },
          yv === 0 ? "$0" : "$" + yv
        )
      );
    }

    // Вертикальная сетка лет (1982-1989)
    for (let yr = 0; yr <= 8; yr++) {
      const wIdx = Math.min(415, yr * 52);
      const px = xOf(wIdx);
      svg.appendChild(
        svgEl("line", {
          x1: px,
          y1: padT,
          x2: px,
          y2: H - padB,
          stroke: "var(--border)",
          "stroke-width": 1,
          opacity: 0.65,
        })
      );
      if (yr < 8) {
        svg.appendChild(
          svgEl(
            "text",
            {
              x: xOf(yr * 52 + 26),
              y: H - 8,
              "text-anchor": "middle",
              "font-size": 10.8,
              fill: "var(--ink-muted)",
              "font-weight": 600,
            },
            String(1982 + yr)
          )
        );
      }
    }

    // Вертикальный маркер текущей недели
    const curX = xOf(curIdx);
    svg.appendChild(
      svgEl("line", {
        x1: curX,
        y1: padT,
        x2: curX,
        y2: H - padB,
        stroke: "var(--accent-cobalt)",
        "stroke-width": 1.3,
        "stroke-dasharray": "4 3",
        opacity: 0.75,
      })
    );

    // Подпись линии 0 с чистой подложкой (строго над пунктирной линией $0, чтобы не касаться подписей лет оси X)
    const zeroPillW = 136;
    const zeroRectY = yOf(0) - 19;
    svg.appendChild(
      svgEl("rect", {
        x: W - padR - zeroPillW - 4,
        y: zeroRectY,
        width: zeroPillW,
        height: 15,
        rx: 4,
        fill: "var(--bg-card)",
        opacity: 0.94,
      })
    );
    svg.appendChild(
      svgEl(
        "text",
        {
          x: W - padR - 8,
          y: zeroRectY + 10.8,
          "text-anchor": "end",
          "font-size": 9.8,
          "font-weight": 700,
          fill: "var(--accent-crimson)",
        },
        "порог банкротства ($0)"
      )
    );

    // Призрачный фон полного горизонта + активная траектория до curIdx
    sc.studios.forEach((st) => {
      const col = studioStrokeColor(st);
      const arr = sc.weekly.capital_musd[st.name];
      const stopIdx = !st.alive && st.bankrupt_week ? Math.min(415, st.bankrupt_week - 1) : 415;

      let dGhost = "";
      for (let i = 0; i <= stopIdx; i += 2) {
        dGhost += (i === 0 ? "M " : " L ") + xOf(i).toFixed(1) + " " + yOf(arr[i]).toFixed(1);
      }
      dGhost += " L " + xOf(stopIdx).toFixed(1) + " " + yOf(arr[stopIdx]).toFixed(1);
      svg.appendChild(
        svgEl("path", {
          d: dGhost,
          fill: "none",
          stroke: col,
          "stroke-width": 1.3,
          opacity: 0.18,
        })
      );

      const endI = Math.min(curIdx, stopIdx);
      let dAct = "";
      for (let i = 0; i <= endI; i++) {
        dAct += (i === 0 ? "M " : " L ") + xOf(i).toFixed(1) + " " + yOf(arr[i]).toFixed(1);
      }
      svg.appendChild(
        svgEl("path", {
          d: dAct,
          fill: "none",
          stroke: col,
          "stroke-width": !st.alive ? 2.4 : 2.0,
          "stroke-linejoin": "round",
          "stroke-linecap": "round",
        })
      );

      const endX = xOf(endI);
      const endY = yOf(arr[endI]);
      const isBankruptNow = !st.alive && st.bankrupt_week && curIdx + 1 >= st.bankrupt_week;
      if (isBankruptNow) {
        // Точная точка остановки на кривой; сам красный X-бейдж разводим ниже без перекрытий
        svg.appendChild(svgEl("circle", { cx: endX, cy: endY, r: 2.8, fill: col, stroke: "var(--bg-card)", "stroke-width": 1.1 }));
      } else {
        svg.appendChild(svgEl("circle", { cx: endX, cy: endY, r: 3.3, fill: col, stroke: "var(--bg-card)", "stroke-width": 1.3 }));
      }
    });

    // Аннотации и разведенные красные X-маркеры банкротств в стресс-тесте
    const bankruptVisible = sc.studios
      .filter((st) => !st.alive && st.bankrupt_week && curIdx + 1 >= st.bankrupt_week)
      .sort((a, b) => a.bankrupt_week - b.bankrupt_week);

    if (bankruptVisible.length > 0) {
      const boxX = padL + 14;
      const boxY = padT + 4;
      const boxW = 328;
      const rowStep = 17;
      const boxH = 24 + bankruptVisible.length * rowStep;

      // Непересекающиеся координаты X-маркеров вокруг точных точек банкротства
      const placedMarkers = [];
      const offsets = [
        [0, 0],
        [-14, -14],
        [14, -14],
        [16, 13],
        [-15, 13],
        [0, -26],
        [28, -10],
        [-26, -8],
        [28, 12],
      ];
      const markerR = 5.8;
      const minDist = 15.5;

      bankruptVisible.forEach((st) => {
        const ax = xOf(st.bankrupt_week - 1);
        const ay = yOf(sc.weekly.capital_musd[st.name][st.bankrupt_week - 1]);
        let chosen = [ax, ay];
        for (let oi = 0; oi < offsets.length; oi++) {
          const cx = Math.max(padL + markerR + 2, Math.min(W - padR - markerR - 2, ax + offsets[oi][0]));
          const cy = Math.max(boxY + boxH + markerR + 6, Math.min(H - padB - markerR - 2, ay + offsets[oi][1]));
          const ok = placedMarkers.every((m) => Math.hypot(cx - m.bx, cy - m.by) >= minDist);
          if (ok) {
            chosen = [cx, cy];
            break;
          }
        }
        placedMarkers.push({ st: st, ax: ax, ay: ay, bx: chosen[0], by: chosen[1] });
      });

      // Тонкая пунктирная выноска от первого маркера к сводной карточке
      const leadM = placedMarkers[0];
      svg.appendChild(
        svgEl("path", {
          d: "M " + leadM.bx.toFixed(1) + " " + (leadM.by - markerR - 1).toFixed(1) + " L " + leadM.bx.toFixed(1) + " " + (boxY + boxH + 10) + " L " + (boxX + 34) + " " + (boxY + boxH),
          fill: "none",
          stroke: "var(--accent-crimson)",
          "stroke-width": 1.25,
          "stroke-dasharray": "3 3",
          opacity: 0.8,
        })
      );

      // Разведенные X-маркеры со связующими ножками к точным точкам на кривых
      placedMarkers.forEach((m) => {
        const stCol = studioStrokeColor(m.st);
        if (Math.hypot(m.bx - m.ax, m.by - m.ay) > 1.5) {
          svg.appendChild(
            svgEl("line", {
              x1: m.ax.toFixed(1),
              y1: m.ay.toFixed(1),
              x2: m.bx.toFixed(1),
              y2: m.by.toFixed(1),
              stroke: stCol,
              "stroke-width": 1.15,
              opacity: 0.85,
            })
          );
        }
        svg.appendChild(
          svgEl("circle", {
            cx: m.bx.toFixed(1),
            cy: m.by.toFixed(1),
            r: markerR,
            fill: "var(--tint-crimson)",
            stroke: stCol,
            "stroke-width": 1.7,
          })
        );
        const xr = 2.6;
        svg.appendChild(svgEl("line", { x1: (m.bx - xr).toFixed(1), y1: (m.by - xr).toFixed(1), x2: (m.bx + xr).toFixed(1), y2: (m.by + xr).toFixed(1), stroke: "var(--accent-crimson)", "stroke-width": 1.85, "stroke-linecap": "round" }));
        svg.appendChild(svgEl("line", { x1: (m.bx + xr).toFixed(1), y1: (m.by - xr).toFixed(1), x2: (m.bx - xr).toFixed(1), y2: (m.by + xr).toFixed(1), stroke: "var(--accent-crimson)", "stroke-width": 1.85, "stroke-linecap": "round" }));
      });

      svg.appendChild(
        svgEl("rect", {
          x: boxX,
          y: boxY,
          width: boxW,
          height: boxH,
          rx: 8,
          fill: "var(--bg-card)",
          stroke: "var(--accent-crimson)",
          "stroke-width": 1.4,
          opacity: 0.96,
        })
      );
      svg.appendChild(
        svgEl(
          "text",
          {
            x: boxX + 10,
            y: boxY + 15.5,
            "font-size": 10.2,
            "font-weight": 800,
            fill: "var(--accent-crimson)",
          },
          "Зафиксированные банкротства (уход ниже $0):"
        )
      );
      bankruptVisible.forEach((st, idx) => {
        const ty = boxY + 32 + idx * rowStep;
        svg.appendChild(
          svgEl("circle", {
            cx: boxX + 13,
            cy: ty - 3.3,
            r: 3.1,
            fill: studioStrokeColor(st),
          })
        );
        svg.appendChild(
          svgEl(
            "text",
            {
              x: boxX + 21,
              y: ty,
              "font-size": 10.0,
              "font-weight": 600,
              fill: "var(--ink-title)",
            },
            st.name + ": нед. " + st.bankrupt_week + " (" + st.bankrupt_year + ") · -" + st.cancelled_projects + " пр. · +" + st.talents_returned + " чел. в пул"
          )
        );
      });
    }

    wrap.appendChild(svg);
  }

  function renderStudioLegend(sc, curIdx) {
    const el = document.getElementById("capital-studio-legend");
    el.innerHTML = sc.studios
      .map((st) => {
        const isDead = !st.alive && st.bankrupt_week && curIdx + 1 >= st.bankrupt_week;
        const capVal = isDead
          ? sc.weekly.capital_musd[st.name][st.bankrupt_week - 1]
          : sc.weekly.capital_musd[st.name][curIdx];
        return (
          '<div class="studio-chip' + (isDead ? " is-bankrupt" : "") + '">' +
          '  <span class="studio-chip-left">' +
          '    <span class="studio-chip-dot" style="background:' + studioStrokeColor(st) + '"></span>' +
          "    <span>" + escapeHtml(st.name) + "</span>" +
          "  </span>" +
          '  <span class="studio-chip-val">' +
          (isDead ? "Банкрот (н." + st.bankrupt_week + ")" : fmtMusd(capVal)) +
          "</span>" +
          "</div>"
        );
      })
      .join("");
  }

  function renderSimSeasonalityChart(sc) {
    document.getElementById("season-corr-badge").textContent = "корр. " + sc.summary.seasonality_corr.toFixed(2);
    const wrap = document.getElementById("sim-season-chart-wrap");
    wrap.innerHTML = "";

    const emp = EMP.seasonality.market_index;
    const sim = sc.seasonality_sim;
    const W = 520, H = 152;
    const padL = 38, padR = 14, padT = 18, padB = 22;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const yMin = 0.25;
    const yMax = Math.max(2.15, Math.ceil(Math.max(...emp, ...sim) * 4) / 4);

    const xOf = (i) => padL + (i / 51) * plotW;
    const yOf = (v) => padT + ((yMax - v) / (yMax - yMin)) * plotH;

    const svg = svgEl("svg", {
      viewBox: "0 0 " + W + " " + H,
      preserveAspectRatio: "xMidYMid meet",
      role: "img",
      "aria-label": "Сезонность 52 недель: эмпирические данные и модель v1.1",
    });

    [0.5, 1.0, 1.5, 2.0].forEach((yv) => {
      if (yv > yMax) return;
      const py = yOf(yv);
      svg.appendChild(
        svgEl("line", {
          x1: padL, y1: py, x2: W - padR, y2: py,
          stroke: yv === 1.0 ? "var(--border-strong)" : "var(--border)",
          "stroke-dasharray": yv === 1.0 ? "4 3" : null,
          "stroke-width": 1,
        })
      );
      svg.appendChild(svgEl("text", { x: padL - 6, y: py + 3.5, "text-anchor": "end", "font-size": 10, fill: "var(--ink-muted)" }, yv.toFixed(1)));
    });

    [
      { i: 0, lbl: "Янв" },
      { i: 12, lbl: "Апр" },
      { i: 25, lbl: "Июнь (н.26)" },
      { i: 36, lbl: "Сен (н.37)" },
      { i: 51, lbl: "Дек (н.52)" },
    ].forEach((t) => {
      svg.appendChild(
        svgEl("text", { x: xOf(t.i), y: H - 7, "text-anchor": t.i === 0 ? "start" : t.i === 51 ? "end" : "middle", "font-size": 9.8, fill: "var(--ink-muted)" }, t.lbl)
      );
    });

    let dArea = "M " + xOf(0).toFixed(1) + " " + yOf(yMin).toFixed(1);
    emp.forEach((v, i) => {
      dArea += " L " + xOf(i).toFixed(1) + " " + yOf(v).toFixed(1);
    });
    dArea += " L " + xOf(51).toFixed(1) + " " + yOf(yMin).toFixed(1) + " Z";
    svg.appendChild(svgEl("path", { d: dArea, fill: "var(--accent-cobalt)", opacity: 0.1 }));

    const dEmp = emp.map((v, i) => (i === 0 ? "M " : " L ") + xOf(i).toFixed(1) + " " + yOf(v).toFixed(1)).join("");
    const dSim = sim.map((v, i) => (i === 0 ? "M " : " L ") + xOf(i).toFixed(1) + " " + yOf(v).toFixed(1)).join("");

    svg.appendChild(svgEl("path", { d: dEmp, fill: "none", stroke: "var(--accent-cobalt)", "stroke-width": 2.1 }));
    svg.appendChild(svgEl("path", { d: dSim, fill: "none", stroke: "var(--accent-emerald)", "stroke-width": 2.1 }));

    const leg = svgEl("g");
    leg.appendChild(svgEl("line", { x1: padL + 6, y1: 11, x2: padL + 22, y2: 11, stroke: "var(--accent-cobalt)", "stroke-width": 2.3 }));
    leg.appendChild(svgEl("text", { x: padL + 27, y: 14.5, "font-size": 10.2, "font-weight": 600, fill: "var(--ink-body)" }, "Данные 1982-2019"));
    leg.appendChild(svgEl("line", { x1: padL + 140, y1: 11, x2: padL + 156, y2: 11, stroke: "var(--accent-emerald)", "stroke-width": 2.3 }));
    leg.appendChild(svgEl("text", { x: padL + 161, y: 14.5, "font-size": 10.2, "font-weight": 600, fill: "var(--ink-body)" }, "Модель v1.1"));
    svg.appendChild(leg);

    wrap.appendChild(svg);
  }

  function renderSimGenreChart(sc) {
    const isImdbMode = sc.params_summary.genre_weight_source === "imdb_population";
    const refBadge = document.getElementById("genre-ref-badge");
    refBadge.textContent = isImdbMode ? "Ориентир: весь IMDb 1980-х" : "Ориентир: Топ-100 1980-х";
    refBadge.className = "pill pill-muted";

    const wrap = document.getElementById("sim-genre-chart-wrap");
    wrap.innerHTML = "";

    const genres = DATA.meta.top_genres;
    const simVals = sc.genre_shares_major;
    const refVals = isImdbMode ? EMP.genre_5yr.epoch_1982_1989_imdb : EMP.genre_5yr.epoch_1982_1989_top100;
    const refLabel = isImdbMode ? "Весь IMDb (1982-1989)" : "Топ-100 (1982-1989)";

    const W = 520, H = 182;
    const padL = 88, padR = 82, padT = 19, padB = 5;
    const plotW = W - padL - padR;
    const rowH = (H - padT - padB) / genres.length;
    const maxPct = 60;
    const wOf = (v) => (Math.min(v, maxPct) / maxPct) * plotW;

    const svg = svgEl("svg", {
      viewBox: "0 0 " + W + " " + H,
      preserveAspectRatio: "xMidYMid meet",
      role: "img",
      "aria-label": "Сравнение жанровых долей модели и эмпирики 1982-1989",
    });

    svg.appendChild(svgEl("rect", { x: padL, y: 4, width: 12, height: 8, rx: 2, fill: "var(--accent-emerald)" }));
    svg.appendChild(svgEl("text", { x: padL + 17, y: 11.5, "font-size": 10.2, "font-weight": 600, fill: "var(--ink-body)" }, "Модель v1.1"));
    svg.appendChild(svgEl("rect", { x: padL + 104, y: 4, width: 12, height: 8, rx: 2, fill: isImdbMode ? "var(--accent-violet)" : "var(--accent-cobalt)", opacity: 0.55 }));
    svg.appendChild(svgEl("text", { x: padL + 121, y: 11.5, "font-size": 10.2, "font-weight": 600, fill: "var(--ink-body)" }, refLabel));

    genres.forEach((g, idx) => {
      const y = padT + idx * rowH;
      const sv = simVals[g] || 0;
      const rv = refVals[g] || 0;

      svg.appendChild(
        svgEl("text", { x: padL - 8, y: y + rowH * 0.58, "text-anchor": "end", "font-size": 10.6, "font-weight": 600, fill: "var(--ink-title)" }, genreLabel(g))
      );
      svg.appendChild(
        svgEl("rect", { x: padL, y: y + 2.5, width: wOf(sv), height: 7.2, rx: 2.5, fill: "var(--accent-emerald)" })
      );
      svg.appendChild(
        svgEl("rect", {
          x: padL,
          y: y + 10.8,
          width: wOf(rv),
          height: 6.2,
          rx: 2,
          fill: isImdbMode ? "var(--accent-violet)" : "var(--accent-cobalt)",
          opacity: 0.52,
        })
      );
      svg.appendChild(
        svgEl(
          "text",
          {
            x: padL + Math.max(wOf(sv), wOf(rv)) + 6,
            y: y + rowH * 0.62,
            "font-size": 9.8,
            "font-weight": 600,
            fill: "var(--ink-muted)",
          },
          sv.toFixed(1) + "% / " + rv.toFixed(1) + "%"
        )
      );
    });

    wrap.appendChild(svg);
  }

  // --- Модальное окно: Данные 1982-2020 и Общие параметры среды ---
  function renderEmpiricalDialogContent() {
    const dm = DOCS.data_and_market;
    const genreTitle = document.getElementById("emp-genre-title");
    if (genreTitle) genreTitle.textContent = dm.genre_heading;
    const genreSub = document.getElementById("emp-genre-subtitle");
    if (genreSub) {
      genreSub.textContent =
        dm.genre_sub + " (" + fmtInt(CL.total_top100) + " / " + fmtInt(CL.imdb_1000v_total) + ")";
    }
    const seasonTitle = document.getElementById("emp-season-title");
    if (seasonTitle) seasonTitle.textContent = dm.seasonality_heading;
    const seasonSub = document.getElementById("emp-season-subtitle");
    if (seasonSub) {
      seasonSub.textContent =
        "Корр. 1982-1998 и 2002-2019: " +
        EMP.seasonality.corr_early_vs_late.toFixed(2) +
        ", размах пик/дно: " +
        EMP.seasonality.peak_to_trough.toFixed(2) +
        "x";
    }
    const mpaaTitle = document.getElementById("emp-mpaa-title");
    if (mpaaTitle) mpaaTitle.textContent = dm.mpaa_heading;
    const mpaaSub = document.getElementById("emp-mpaa-subtitle");
    if (mpaaSub) mpaaSub.textContent = dm.mpaa_short;

    const cleanEl = document.getElementById("empirical-cleanliness");
    cleanEl.innerHTML =
      '<div class="clean-stat is-highlight">' +
      '  <span class="clean-stat-val">' + fmtInt(CL.tv_movies) + " телефильмов</span>" +
      '  <span class="clean-stat-lbl">Подтверждена чистота киновыборки по IMDb</span>' +
      "</div>" +
      '<div class="clean-stat">' +
      '  <span class="clean-stat-val">' + fmtInt(CL.confirmed_movies) + " + " + fmtInt(CL.theatrical_specials) + "</span>" +
      '  <span class="clean-stat-lbl">Кинофильмы + спецпоказы (' + fmtInt(CL.total_top100) + ")</span>" +
      "</div>" +
      '<div class="clean-stat">' +
      '  <span class="clean-stat-val">' + fmtInt(CL.imdb_1000v_total) + " фильмов</span>" +
      '  <span class="clean-stat-lbl">База IMDb от 1\u00A0000 голосов (1982-2020)</span>' +
      "</div>" +
      '<div class="clean-stat">' +
      '  <span class="clean-stat-val">' + fmtInt(CL.pre1982_credits) + " записей</span>" +
      '  <span class="clean-stat-lbl">Предыстория до 1982 г. (' + fmtInt(CL.pre1982_unique_people) + " чел.)</span>" +
      "</div>" +
      '<div class="clean-stat">' +
      '  <span class="clean-stat-val">' + CL.crew_medians["1982-1989"] + " -&gt; " + CL.crew_medians["2000-2009"] + " -&gt; " + CL.crew_medians["2010-2019"] + "</span>" +
      '  <span class="clean-stat-lbl">Медиана TMDB: <span class="nowrap-tok">1980-е</span> / <span class="nowrap-tok">2000-е</span> / <span class="nowrap-tok">2010-е</span> (' + fmtInt(CL.crew_films) + " / " + fmtInt(CL.total_top100) + ")</span>" +
      "</div>";

    const pillsEl = document.getElementById("emp-genre-pills");
    pillsEl.innerHTML = EMP.genre_5yr.genres
      .map(
        (g) =>
          '<button type="button" class="chip-btn" data-emp-genre="' +
          g +
          '" aria-pressed="' +
          (g === state.empGenre ? "true" : "false") +
          '">' +
          escapeHtml(genreLabel(g)) +
          "</button>"
      )
      .join("");
    pillsEl.querySelectorAll(".chip-btn").forEach((btn) => {
      btn.addEventListener("click", function () {
        const nextGenre = btn.dataset.empGenre;
        if (!EMP.genre_5yr.genres.includes(nextGenre)) return;
        state.empGenre = nextGenre;
        pillsEl.querySelectorAll(".chip-btn").forEach((b) => {
          b.setAttribute("aria-pressed", b.dataset.empGenre === state.empGenre ? "true" : "false");
        });
        renderEmpGenreChart();
        persistState();
      });
    });

    renderEmpGenreChart();
    renderEmpSeasonChart();
    renderEmpMpaaChart();
    renderGlobalParamsTab();
  }

  function renderEmpGenreChart() {
    const wrap = document.getElementById("emp-genre-chart");
    wrap.innerHTML = "";

    const periods = EMP.genre_5yr.periods;
    const g = state.empGenre;
    const gRu = genreLabel(g);
    const sTop = EMP.genre_5yr.top100[g];
    const sImdb = EMP.genre_5yr.imdb[g];

    const W = 340, H = 192;
    const padL = 34, padR = 46, padT = 22, padB = 30;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const yMax = Math.max(25, Math.ceil((Math.max(...sTop, ...sImdb) + 5) / 10) * 10);

    const xOf = (i) => padL + (i / (periods.length - 1)) * plotW;
    const yOf = (v) => padT + ((yMax - v) / yMax) * plotH;

    const svg = svgEl("svg", {
      viewBox: "0 0 " + W + " " + H,
      preserveAspectRatio: "xMidYMid meet",
      role: "img",
      "aria-label": "Доля жанра " + gRu + " по пятилеткам: Топ-100 и все фильмы IMDb",
    });

    const step = yMax > 50 ? 20 : 10;
    for (let yv = 0; yv <= yMax; yv += step) {
      const py = yOf(yv);
      svg.appendChild(svgEl("line", { x1: padL, y1: py, x2: W - padR, y2: py, stroke: "var(--border)", "stroke-width": 1 }));
      svg.appendChild(svgEl("text", { x: padL - 5, y: py + 3.5, "text-anchor": "end", "font-size": 9.5, fill: "var(--ink-muted)" }, yv + "%"));
    }

    periods.forEach((p, i) => {
      if (i === 0 || i === 2 || i === 4 || i === periods.length - 1) {
        svg.appendChild(
          svgEl("text", { x: xOf(i), y: H - 9, "text-anchor": i === 0 ? "start" : i === periods.length - 1 ? "end" : "middle", "font-size": 9, fill: "var(--ink-muted)" }, p.slice(0, 4))
        );
      }
    });

    const dTop = sTop.map((v, i) => (i === 0 ? "M " : " L ") + xOf(i).toFixed(1) + " " + yOf(v).toFixed(1)).join("");
    const dImdb = sImdb.map((v, i) => (i === 0 ? "M " : " L ") + xOf(i).toFixed(1) + " " + yOf(v).toFixed(1)).join("");

    svg.appendChild(svgEl("path", { d: dImdb, fill: "none", stroke: "var(--accent-violet)", "stroke-width": 2, "stroke-dasharray": "5 3" }));
    svg.appendChild(svgEl("path", { d: dTop, fill: "none", stroke: "var(--accent-cobalt)", "stroke-width": 2.4 }));

    sTop.forEach((v, i) => {
      svg.appendChild(svgEl("circle", { cx: xOf(i), cy: yOf(v), r: 2.8, fill: "var(--accent-cobalt)" }));
    });
    sImdb.forEach((v, i) => {
      svg.appendChild(svgEl("circle", { cx: xOf(i), cy: yOf(v), r: 2.4, fill: "var(--accent-violet)" }));
    });

    const lastI = periods.length - 1;
    let yT = yOf(sTop[lastI]) + 3.5;
    let yI = yOf(sImdb[lastI]) + 3.5;
    const minGap = 12;
    if (Math.abs(yT - yI) < minGap) {
      const mid = (yT + yI) / 2;
      if (yT <= yI) {
        yT = mid - minGap / 2;
        yI = mid + minGap / 2;
      } else {
        yI = mid - minGap / 2;
        yT = mid + minGap / 2;
      }
    }
    const clampY = (y) => Math.max(padT + 8, Math.min(H - padB - 2, y));
    yT = clampY(yT);
    yI = clampY(yI);
    if (Math.abs(yT - yI) < minGap) {
      if (yT <= yI) yI = Math.min(H - padB - 2, yT + minGap);
      else yT = Math.min(H - padB - 2, yI + minGap);
    }

    svg.appendChild(svgEl("text", { x: xOf(lastI) + 6, y: yT.toFixed(1), "text-anchor": "start", "font-size": 9.8, "font-weight": 700, fill: "var(--accent-cobalt)" }, sTop[lastI] + "%"));
    svg.appendChild(svgEl("text", { x: xOf(lastI) + 6, y: yI.toFixed(1), "text-anchor": "start", "font-size": 9.8, "font-weight": 700, fill: "var(--accent-violet)" }, sImdb[lastI] + "%"));

    svg.appendChild(svgEl("line", { x1: padL + 2, y1: 10, x2: padL + 16, y2: 10, stroke: "var(--accent-cobalt)", "stroke-width": 2.4 }));
    svg.appendChild(svgEl("text", { x: padL + 20, y: 13.5, "font-size": 9.8, "font-weight": 600, fill: "var(--ink-body)" }, "Топ-100"));
    svg.appendChild(svgEl("line", { x1: padL + 84, y1: 10, x2: padL + 98, y2: 10, stroke: "var(--accent-violet)", "stroke-width": 2, "stroke-dasharray": "4 3" }));
    svg.appendChild(svgEl("text", { x: padL + 102, y: 13.5, "font-size": 9.8, "font-weight": 600, fill: "var(--ink-body)" }, "Весь IMDb (" + fmtInt(CL.imdb_1000v_total) + ")"));

    wrap.appendChild(svg);
  }

  function renderEmpSeasonChart() {
    const wrap = document.getElementById("emp-season-chart");
    wrap.innerHTML = "";

    const early = EMP.seasonality.market_index_early;
    const late = EMP.seasonality.market_index_late;
    const W = 340, H = 216;
    const padL = 32, padR = 14, padT = 24, padB = 28;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const yMin = 0.35, yMax = 2.05;

    const xOf = (i) => padL + (i / 51) * plotW;
    const yOf = (v) => padT + ((yMax - v) / (yMax - yMin)) * plotH;

    const svg = svgEl("svg", {
      viewBox: "0 0 " + W + " " + H,
      preserveAspectRatio: "xMidYMid meet",
      role: "img",
      "aria-label": "Сезонность кинорынка США по 52 неделям: 1982-1998 и 2002-2019",
    });

    [0.5, 1.0, 1.5, 2.0].forEach((yv) => {
      const py = yOf(yv);
      svg.appendChild(svgEl("line", { x1: padL, y1: py, x2: W - padR, y2: py, stroke: yv === 1.0 ? "var(--border-strong)" : "var(--border)", "stroke-dasharray": yv === 1.0 ? "4 3" : null }));
      svg.appendChild(svgEl("text", { x: padL - 5, y: py + 3.5, "text-anchor": "end", "font-size": 9.5, fill: "var(--ink-muted)" }, yv.toFixed(1)));
    });

    [
      { i: 0, t: "н.1" },
      { i: 25, t: "н.26 (лето)" },
      { i: 36, t: "н.37" },
      { i: 51, t: "н.52" },
    ].forEach((k) => {
      svg.appendChild(svgEl("text", { x: xOf(k.i), y: H - 8, "text-anchor": k.i === 0 ? "start" : k.i === 51 ? "end" : "middle", "font-size": 9.2, fill: "var(--ink-muted)" }, k.t));
    });

    const dE = early.map((v, i) => (i === 0 ? "M " : " L ") + xOf(i).toFixed(1) + " " + yOf(v).toFixed(1)).join("");
    const dL = late.map((v, i) => (i === 0 ? "M " : " L ") + xOf(i).toFixed(1) + " " + yOf(v).toFixed(1)).join("");

    svg.appendChild(svgEl("path", { d: dE, fill: "none", stroke: "var(--accent-cobalt)", "stroke-width": 2 }));
    svg.appendChild(svgEl("path", { d: dL, fill: "none", stroke: "var(--accent-emerald)", "stroke-width": 2 }));

    svg.appendChild(svgEl("line", { x1: padL + 2, y1: 11, x2: padL + 16, y2: 11, stroke: "var(--accent-cobalt)", "stroke-width": 2.2 }));
    svg.appendChild(svgEl("text", { x: padL + 20, y: 14.5, "font-size": 9.6, "font-weight": 600, fill: "var(--ink-body)" }, "1982-1998"));
    svg.appendChild(svgEl("line", { x1: padL + 92, y1: 11, x2: padL + 106, y2: 11, stroke: "var(--accent-emerald)", "stroke-width": 2.2 }));
    svg.appendChild(svgEl("text", { x: padL + 110, y: 14.5, "font-size": 9.6, "font-weight": 600, fill: "var(--ink-body)" }, "2002-2019 (корр. " + EMP.seasonality.corr_early_vs_late.toFixed(2) + ")"));

    wrap.appendChild(svg);
  }

  function renderEmpMpaaChart() {
    const wrap = document.getElementById("emp-mpaa-chart");
    wrap.innerHTML = "";

    const yrs = EMP.mpaa_by_year.years;
    const ser = EMP.mpaa_by_year.series;
    const W = 340, H = 216;
    const padL = 34, padR = 14, padT = 24, padB = 28;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const yMax = 65;

    const xOf = (i) => padL + (i / (yrs.length - 1)) * plotW;
    const yOf = (v) => padT + ((yMax - v) / yMax) * plotH;

    const svg = svgEl("svg", {
      viewBox: "0 0 " + W + " " + H,
      preserveAspectRatio: "xMidYMid meet",
      role: "img",
      "aria-label": "Динамика долей рейтингов MPAA в топ-100 США за 1982-2019 годы",
    });

    [0, 20, 40, 60].forEach((yv) => {
      const py = yOf(yv);
      svg.appendChild(svgEl("line", { x1: padL, y1: py, x2: W - padR, y2: py, stroke: "var(--border)" }));
      svg.appendChild(svgEl("text", { x: padL - 5, y: py + 3.5, "text-anchor": "end", "font-size": 9.5, fill: "var(--ink-muted)" }, yv + "%"));
    });

    [1982, 1990, 2000, 2010, 2019].forEach((yr) => {
      const i = yrs.indexOf(yr);
      if (i >= 0) {
        svg.appendChild(svgEl("text", { x: xOf(i), y: H - 8, "text-anchor": yr === 1982 ? "start" : yr === 2019 ? "end" : "middle", "font-size": 9.2, fill: "var(--ink-muted)" }, String(yr)));
      }
    });

    const idx84 = yrs.indexOf(1984);
    if (idx84 >= 0) {
      const x84 = xOf(idx84);
      svg.appendChild(svgEl("line", { x1: x84, y1: padT, x2: x84, y2: H - padB, stroke: "var(--accent-indigo)", "stroke-width": 1.3, "stroke-dasharray": "4 3" }));
      svg.appendChild(svgEl("text", { x: x84 + 4, y: padT + 11, "font-size": 9, "font-weight": 700, fill: "var(--accent-indigo)" }, "1984: PG-13"));
    }

    const lines = [
      { key: "R", color: "var(--accent-crimson)" },
      { key: "PG-13", color: "var(--accent-indigo)" },
      { key: "PG", color: "var(--accent-amber)" },
      { key: "G", color: "var(--accent-emerald)" },
    ];

    lines.forEach((ln) => {
      const d = ser[ln.key].map((v, i) => (i === 0 ? "M " : " L ") + xOf(i).toFixed(1) + " " + yOf(v).toFixed(1)).join("");
      svg.appendChild(svgEl("path", { d: d, fill: "none", stroke: ln.color, "stroke-width": ln.key === "PG-13" ? 2.4 : 1.75 }));
    });

    let lx = padL + 2;
    lines.forEach((ln) => {
      svg.appendChild(svgEl("line", { x1: lx, y1: 11, x2: lx + 12, y2: 11, stroke: ln.color, "stroke-width": 2.3 }));
      svg.appendChild(svgEl("text", { x: lx + 16, y: 14.5, "font-size": 9.5, "font-weight": 700, fill: "var(--ink-body)" }, ln.key));
      lx += ln.key === "PG-13" ? 58 : 44;
    });

    wrap.appendChild(svg);
  }

  function renderGlobalParamsTab() {
    const container = document.getElementById("global-params-content");
    const rp = DATA.reference_params;

    const mainRows = rp.global_market_params
      .map(
        (row) =>
          "<tr>" +
          "<td><strong>" + escapeHtml(row.param) + "</strong></td>" +
          '<td class="tabular-nums">' +
          escapeHtml(row.value).replace(/ -&gt; /g, ' <span class="nowrap-tok">-&gt;</span> ') +
          "</td>" +
          "<td>" + escapeHtml(row.source) + "</td>" +
          "<td>" + renderBadgesHtml(row.badges, row.citation_id, row.param) + "</td>" +
          "</tr>"
      )
      .join("");

    const milestoneRows = rp.vogel_milestones
      .map(
        (m) =>
          "<tr>" +
          "<td><strong>" + m.year + "</strong></td>" +
          '<td class="num">$' + m.negative_musd.toFixed(1) + " млн</td>" +
          '<td class="num">$' + m.pa_musd.toFixed(1) + " млн (" + m.pa_ratio_pct + "%)</td>" +
          '<td class="num">' + m.rental_share_pct.toFixed(1) + "%</td>" +
          '<td class="num">' + m.theater_window_pct.toFixed(1) + "%</td>" +
          '<td class="num">$' + m.total_receipts_busd.toFixed(1) + " млрд</td>" +
          "</tr>"
      )
      .join("");

    const stubRows = rp.v1_stub_params
      .map(
        (row) =>
          "<tr>" +
          "<td><strong>" + escapeHtml(row.param) + "</strong></td>" +
          '<td class="tabular-nums"><div class="stub-val-cell"><strong>' + escapeHtml(row.value) + "</strong>" + renderBadgesHtml(row.badges, row.citation_id, row.param) + "</div></td>" +
          "<td>" + escapeHtml(row.role) + "</td>" +
          "</tr>"
      )
      .join("");

    const litAboutShort = String(rp.meta.literature_about || "").split(".")[0] + ".";
    const legendRowsHtml = (rp.verification_legend || [])
      .map(
        (item) =>
          '        <div class="vbadge-legend-row">' +
          '<span class="' + badgeClass(item.badge) + '">' + escapeHtml(item.badge) + "</span>" +
          "<span>" + escapeHtml(item.text) + "</span>" +
          "</div>"
      )
      .join("");

    // Двухколоночная раскладка: все таблицы видны на одном экране без вертикальной прокрутки
    container.innerHTML =
      '<div class="params-two-col">' +
      '  <div class="params-col">' +
      '    <div class="params-section">' +
      '      <div class="params-section-head">' +
      '        <h2 class="params-section-title">Отраслевые параметры среды (V.1-V.3)</h2>' +
      '        <span class="pill pill-muted mono-pill">literature_params.json</span>' +
      "      </div>" +
      '      <p class="params-section-note">' + escapeHtml(litAboutShort) + "</p>" +
      '      <div class="table-scroll">' +
      '        <table class="data-table">' +
      '          <caption class="visually-hidden">Отраслевые параметры среды</caption>' +
      "          <thead><tr>" +
      '            <th scope="col">Параметр</th>' +
      '            <th scope="col">Значение</th>' +
      '            <th scope="col">Первоисточник</th>' +
      '            <th scope="col">Метка</th>' +
      "          </tr></thead>" +
      "          <tbody>" + mainRows + "</tbody>" +
      "        </table>" +
      "      </div>" +
      "    </div>" +
      '    <div class="params-section">' +
      '      <div class="params-section-head">' +
      '        <h2 class="params-section-title">' + escapeHtml(rp.meta.vogel_tables_label) + "</h2>" +
      "        " + renderBadgesHtml(["Литература"], rp.meta.vogel_milestones_citation_id, rp.meta.vogel_tables_label) +
      "      </div>" +
      '      <div class="table-scroll">' +
      '        <table class="data-table">' +
      '          <caption class="visually-hidden">' + escapeHtml(rp.meta.vogel_tables_label) + "</caption>" +
      "          <thead><tr>" +
      '            <th scope="col">Год</th>' +
      '            <th scope="col" class="num">Бюджет MPAA</th>' +
      '            <th scope="col" class="num">Маркетинг и копии (%)</th>' +
      '            <th scope="col" class="num">Доля проката</th>' +
      '            <th scope="col" class="num">Кинотеатры</th>' +
      '            <th scope="col" class="num">Мировые окна</th>' +
      "          </tr></thead>" +
      "          <tbody>" + milestoneRows + "</tbody>" +
      "        </table>" +
      "      </div>" +
      "    </div>" +
      "  </div>" +
      '  <div class="params-col">' +
      '    <div class="params-section stub-box">' +
      '      <div class="params-section-head">' +
      '        <h2 class="params-section-title">Технические параметры временной заглушки v1.1</h2>' +
      "        " + renderStatusPillHtml("В v1.1 заглушка проката") +
      "      </div>" +
      '      <p class="params-section-note">' + escapeHtml(rp.meta.stub_caveat) + "</p>" +
      '      <div class="table-scroll">' +
      '        <table class="data-table">' +
      '          <caption class="visually-hidden">Технические параметры заглушки проката v1.1</caption>' +
      "          <thead><tr>" +
      '            <th scope="col">Параметр</th>' +
      '            <th scope="col">Значение и метка</th>' +
      '            <th scope="col">Назначение в прогоне</th>' +
      "          </tr></thead>" +
      "          <tbody>" + stubRows + "</tbody>" +
      "        </table>" +
      "      </div>" +
      "    </div>" +
      '    <div class="vbadge-legend-card">' +
      '      <h2 class="params-section-title">Обозначения верификации параметров</h2>' +
      '      <div class="vbadge-legend-grid">' +
      legendRowsHtml +
      "      </div>" +
      "    </div>" +
      "  </div>" +
      "</div>";

    wirePdfCitationButtons(container);
  }

  // --- Инициализация диалога ---
  function syncDialogOpenState() {
    const dialog = document.getElementById("data-dialog");
    if (!dialog) return;
    const isOpen = Boolean(dialog.open);
    if (state.dialogOpen !== isOpen) {
      state.dialogOpen = isOpen;
      persistState();
    }
  }

  function initDataDialog() {
    const dialog = document.getElementById("data-dialog");
    const openBtn = document.getElementById("open-data-dialog");

    if (!("commandForElement" in HTMLButtonElement.prototype)) {
      openBtn.addEventListener("click", function () {
        if (!dialog.open) dialog.showModal();
        syncDialogOpenState();
      });
    } else {
      openBtn.addEventListener("click", function () {
        queueMicrotask(syncDialogOpenState);
      });
    }

    if (!("closedBy" in HTMLDialogElement.prototype)) {
      const outside = (e) => {
        const r = dialog.getBoundingClientRect();
        return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      };
      let pressedOutside = false;
      dialog.addEventListener("pointerdown", (e) => {
        const citeDialog = document.getElementById("pdf-citation-dialog");
        if (citeDialog && citeDialog.open) {
          pressedOutside = false;
          return;
        }
        pressedOutside = outside(e);
      });
      dialog.addEventListener("pointerup", (e) => {
        const citeDialog = document.getElementById("pdf-citation-dialog");
        if (citeDialog && citeDialog.open) return;
        if (pressedOutside && outside(e)) dialog.close();
      });
    }

    dialog.addEventListener("toggle", syncDialogOpenState);
    dialog.addEventListener("close", function () {
      dialog.returnValue = "";
      syncDialogOpenState();
    });

    if (typeof MutationObserver === "function") {
      const observer = new MutationObserver(syncDialogOpenState);
      observer.observe(dialog, { attributes: true, attributeFilter: ["open"] });
    }

    wireTablist("dialog-tablist", function (tab) {
      state.dialogTab = tab.dataset.dtab === "params" ? "params" : "empirical";
      document.getElementById("dpanel-empirical").hidden = state.dialogTab !== "empirical";
      document.getElementById("dpanel-params").hidden = state.dialogTab !== "params";
      persistState();
    });
  }

  function applyRestoredState(params, syncUrl) {
    isApplyingState = true;
    try {
      stopPlayback();

      const rawMv = params ? params.get("mv") : null;
      state.macroVersion = rawMv && Object.prototype.hasOwnProperty.call(MACRO_SPECS, rawMv) ? rawMv : "v1";

      const rawNode = params ? params.get("node") : null;
      state.macroSelectedNode = isSelectableMacroNode(state.macroVersion, rawNode) ? rawNode : null;

      const rawView = params ? params.get("view") : null;
      state.view = rawView === "producer" ? "producer" : "macro";

      const rawPel = params ? params.get("pel") : null;
      state.producerEntryLabel = (rawPel && CODE_TO_ENTRY_LABEL[rawPel]) || DEFAULT_ENTRY_LABEL;

      const rawPtab = params ? params.get("ptab") : null;
      state.producerTab = rawPtab === "sim" ? "sim" : "schema";

      const rawBlock = params ? params.get("block") : null;
      state.producerSelectedBlock = isValidProducerBlock(rawBlock) ? rawBlock : "capital";

      const rawItab = params ? params.get("itab") : null;
      state.producerInspectorTab = normalizeInspectorTab(rawItab);

      const rawSc = params ? params.get("sc") : null;
      state.scenario = rawSc && Object.prototype.hasOwnProperty.call(DATA.scenarios, rawSc) ? rawSc : "base";

      state.week = params ? parseValidWeek(params.get("w")) : WEEKS_TOTAL;

      const rawDlg = params ? params.get("dlg") : null;
      state.dialogOpen = rawDlg === "1" || rawDlg === "true";

      const rawDtab = params ? params.get("dtab") : null;
      state.dialogTab = rawDtab === "params" ? "params" : "empirical";

      const rawEg = params ? params.get("eg") : null;
      state.empGenre = rawEg && EMP.genre_5yr.genres.includes(rawEg) ? rawEg : DEFAULT_EMP_GENRE;

      // Синхронизация табов и панелей диалога
      syncTablistSelection("dialog-tablist", (tab) => tab.dataset.dtab === state.dialogTab);
      document.getElementById("dpanel-empirical").hidden = state.dialogTab !== "empirical";
      document.getElementById("dpanel-params").hidden = state.dialogTab !== "params";
      renderEmpiricalDialogContent();

      // Синхронизация макро-уровня
      syncTablistSelection("macro-tablist", (tab) => tab.dataset.version === state.macroVersion);
      renderMacroDiagram(state.macroVersion);

      // Синхронизация слайдера симуляции
      const scrubber = document.getElementById("week-scrubber");
      if (scrubber) {
        scrubber.max = String(WEEKS_TOTAL);
        scrubber.value = String(state.week);
      }

      // Применение активного экрана (макро или производитель)
      if (state.view === "producer") {
        openProducerView(state.producerEntryLabel, { skipFocus: true, skipPersist: true });
      } else {
        backToMacroView({ skipPersist: true });
      }

      // Состояние модального окна
      const citeDialog = document.getElementById("pdf-citation-dialog");
      if (citeDialog && citeDialog.open) {
        citeDialog.close();
      }
      const dialog = document.getElementById("data-dialog");
      if (dialog) {
        if (state.dialogOpen && !dialog.open) {
          dialog.showModal();
        } else if (!state.dialogOpen && dialog.open) {
          dialog.close();
        }
      }
    } finally {
      isApplyingState = false;
    }

    const qs = serializeStateParams();
    lastSerializedState = qs;
    writeStorageState(qs);
    if (syncUrl) {
      try {
        if ((window.location.hash || "").replace(/^#/, "") !== qs) {
          history.replaceState(null, "", "#" + qs);
        }
      } catch (e) {
        // без падения
      }
    }
  }

  function hydrateStaticDocs() {
    const siteTitle = document.getElementById("site-title");
    if (siteTitle) siteTitle.textContent = DOCS.site.title;
    const siteSub = document.getElementById("site-subtitle");
    if (siteSub) siteSub.textContent = DOCS.site.subtitle;

    const prodTopTitle = document.getElementById("producer-topbar-title");
    if (prodTopTitle) prodTopTitle.textContent = NODE_META.producer.title;
    const prodStageTitle = document.getElementById("producer-stage-title");
    if (prodStageTitle) prodStageTitle.textContent = DOCS.producer.title;
    const ptabSim = document.getElementById("ptab-sim");
    if (ptabSim) ptabSim.textContent = "Живой прогон (" + DATA.meta.epoch + ")";

    document.querySelectorAll(".scenario-btn").forEach((btn) => {
      const sc = DATA.scenarios[btn.dataset.scenario];
      if (sc) btn.textContent = sc.title;
    });

    const simCapTitle = document.getElementById("sim-capital-title");
    if (simCapTitle) simCapTitle.textContent = "Капитал " + STUDIO_COUNT + " крупных студий (" + DATA.meta.epoch + ")";
    const simGenreTitle = document.getElementById("sim-genre-title");
    if (simGenreTitle) simGenreTitle.textContent = "Жанровая структура релизов (" + DATA.meta.epoch + ")";

    const dlgTitle = document.getElementById("data-dialog-title");
    if (dlgTitle) dlgTitle.textContent = DOCS.data_and_market.title;
    const dlgSub = document.getElementById("data-dialog-subtitle");
    if (dlgSub) dlgSub.textContent = DOCS.data_and_market.window_summary;
  }

  // --- Старт приложения ---
  function init() {
    hydrateStaticDocs();
    initTheme();
    initDataDialog();
    initPdfCitationDialog();

    // Вкладки макроуровня V.1 / V.2 / V.3
    wireTablist("macro-tablist", function (tab) {
      const ver = tab.dataset.version;
      state.macroVersion = ver;
      state.macroSelectedNode = null;
      if (state.view === "producer") {
        backToMacroView({ skipPersist: true });
      }
      renderMacroDiagram(ver);
      updatePageTitle();
      persistState();
      announce("Показана макросхема " + MACRO_SPECS[ver].code);
    });

    // Вкладки внутри Производителя
    wireTablist("producer-tablist", function (tab) {
      state.producerTab = tab.dataset.ptab === "sim" ? "sim" : "schema";
      const isSchema = state.producerTab === "schema";
      document.getElementById("panel-producer-schema").hidden = !isSchema;
      document.getElementById("panel-producer-sim").hidden = isSchema;
      if (isSchema) {
        stopPlayback();
      } else {
        renderSimulationView();
      }
      updatePageTitle();
      persistState();
    });

    document.getElementById("back-to-macro").addEventListener("click", function () {
      backToMacroView();
    });

    const scrubber = document.getElementById("week-scrubber");
    if (scrubber) {
      scrubber.max = String(WEEKS_TOTAL);
      scrubber.value = String(WEEKS_TOTAL);
    }

    // Сценарии и плеер симуляции
    document.querySelectorAll(".scenario-btn").forEach((btn) => {
      btn.addEventListener("click", function () {
        stopPlayback();
        state.scenario = btn.dataset.scenario;
        state.week = WEEKS_TOTAL;
        renderSimulationView();
        persistState();
        announce("Выбран сценарий: " + DATA.scenarios[state.scenario].title);
      });
    });

    document.getElementById("sim-play-btn").addEventListener("click", function () {
      if (state.playing) stopPlayback();
      else startPlayback();
    });

    document.getElementById("sim-reset-btn").addEventListener("click", function () {
      stopPlayback();
      state.week = 1;
      document.getElementById("week-scrubber").value = "1";
      renderSimulationDynamic();
      persistState();
    });

    document.getElementById("week-scrubber").addEventListener("input", function (e) {
      stopPlayback();
      state.week = Number(e.target.value);
      renderSimulationDynamic();
      persistState();
    });

    const initialParams = readParamsFromHash() || readParamsFromStorage();
    applyRestoredState(initialParams, Boolean(initialParams));

    window.addEventListener("hashchange", function () {
      const raw = (window.location.hash || "").replace(/^#/, "");
      if (!raw || raw === "main-content" || raw === lastSerializedState) return;
      const params = readParamsFromHash();
      if (!params) return;
      applyRestoredState(params, false);
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
