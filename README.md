# Агентная модель кинопроката

Агентное моделирование и эмпирические пайплайны данных для исследования кинопроката, динамики рынка и регуляторной политики в индустрии кино.

Разрабатывается в Университете ИТМО ("ИИ и поведенческая экономика").

---

## Структура репозитория

```
motion-picture-abm/
├── data/
│   ├── processed/                 # Полные датасеты 1981-2020 (см. раздел «Датасеты»)
│   │   ├── bom_weekly_1981_2020.csv
│   │   ├── imdb_movies_1982_2020.csv
│   │   └── the_numbers_profiles_1982_2020.csv
│   └── raw/                       # HTML/TSV-кэш источников (в .gitignore, регенерируется скриптами)
├── docs/
│   ├── agents-production-consumption.md  # Мой блок: агенты кинопроизводства и потребления
│   └── schemes/                   # Концептуальные схемы архитектуры симуляции
│       └── cinema_methodology_v1_v3.md   # Формальные спецификации и Mermaid-модели (V.1-V.3)
├── papers/                        # База литературы: 23 PDF (моделирование кинорынка, динамика мнений, эмпирика проката)
├── scripts/                       # Краулеры и парсеры данных
│   ├── crawl_bom_weekly.py               # Краулер полного недельного ряда Box Office Mojo (1981-2020)
│   ├── extract_weekly_boxoffice.py       # Парсер недельных таблиц BOM (модуль для crawl_bom_weekly)
│   ├── crawl_the_numbers.py              # Краулер профилей The Numbers (топ-N за год, 1982-2020)
│   ├── parse_the_numbers.py              # Парсер профилей The Numbers (модуль для crawl_the_numbers)
│   └── crawl_imdb_full.py                # Загрузчик и процессор полных датасетов IMDb (1982-2020, с режиссёрами и топ-5 актёрами)
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Датасеты (data/processed/)

Полные датасеты, собранные краулерами из `scripts/`. Сырой HTML/TSV-кэш (`data/raw/`, ~2,3 ГБ) в репозиторий не входит и регенерируется скриптами с возобновлением по кэшу.

| Файл | Строк | Покрытие | Ключевые поля |
|---|---|---|---|
| `bom_weekly_1981_2020.csv` | 138 577 (2 063 недели) | Недельные чарты Box Office Mojo, 1981W05-2020W52 | `week_id`, `rank`, `weekly_gross_usd`, `decay_rate_pct`, `theaters_count`, `theaters_change`, `per_theater_avg_usd`, `total_gross_usd`, `week_in_release`, `distributor` |
| `imdb_movies_1982_2020.csv` | 348 592 фильмов | Официальные датасеты IMDb, 1982-2020; режиссёры у 94,7%, топ-5 актёров у 73,4% | `tconst`, `primary_title`, `year`, `runtime_minutes`, `genres`, `average_rating`, `num_votes`, `directors`, `top5_cast` |
| `the_numbers_profiles_1982_2020.csv` | 3 900 фильмов | Профили The Numbers (топ года), 1982-2020 | `production_budget_usd`, `opening_weekend_usd`, `domestic_gross_usd`, `international_gross_usd`, `worldwide_gross_usd`, `domestic_share_pct`, `legs`, `opening_theaters`, `max_theaters`, `mpaa_rating` |
| `dataset_full_with_tropes.csv` | 3 900 | 98,6% с тропами | Объединённый: 33 признака + `tmdb_id`, `tmdb_title`, `n_keywords`, `keyword_names` |

Три датасета стыкуются по названию/году: IMDb даёт метаданные и спросовые сигналы (рейтинги, голоса, режиссёры и составы), The Numbers — экономику фильма (бюджет,legs, доли территорий), BOM — недельную динамику проката (сход, экраны, ранги).

---

## Тропы фильмов (TMDB keywords)

К 3900 фильмам добавлены тропы (keyword-теги TMDB): основной охват — по `imdb_tconst` (`fetch_tropes.py`), добор для 319 фильмов без tconst — по названию (`fetch_tropes_fillgap.py`). Итог — `dataset_full_with_tropes.csv` (признаки + тропы в одной таблице, 98,6% покрыто).

Промежуточные артефакты (`feature_table_*.csv`, `tropes.csv`, `tropes_fillgap.csv`, `gap_films.json`) в репозиторий не входят — воспроизводятся пайплайном.

```bash
python scripts/run_pipeline.py              # проверка готового датасета (validate)
python scripts/run_pipeline.py --full       # полный прогон (нужен ключ TMDB + локальный прокси)
python scripts/run_pipeline.py --smoke 5    # проверка API (ключ/прокси) на 5 фильмах
python scripts/run_pipeline.py --step NAME  # один шаг независимо
```

Ключ TMDB хранится вне репо (`~/.openclaw/credentials/tmdb-api-key`), запросы идут через локальный прокси (`TMDB_PROXY`, по умолчанию `http://127.0.0.1:7890`).

---

## Источники данных

1. **Box Office Mojo**:
   - Недельные кассовые сборы (`weekly_gross_usd`)
   - Число кинотеатров и изменения росписи экранов (`theaters_count`, `theaters_change`)
   - Скорость схода сборов (`decay_rate_pct`)
   - Театральный дистрибьютор (`distributor`)

2. **The Numbers (OpusData)**:
   - Производственные бюджеты (`production_budget_usd`)
   - Сбор стартового уикенда (`opening_weekend_usd`)
   - Накопленные сборы США и мира (`domestic_gross_usd`, `worldwide_gross_usd`)
   - Множитель живучести проката (`legs` = Total Gross / Opening Weekend)

3. **IMDb (официальные датасеты)**:
   - Основное и оригинальное названия, год выпуска (`primaryTitle`, `startYear`)
   - Векторы жанров (`genres`)
   - Хронометраж в минутах (`runtimeMinutes`)
   - Средневзвешенный пользовательский рейтинг и число голосов (`averageRating`, `numVotes`)
   - Режиссёры (`title.crew`) и топ-5 актёров в порядке IMDb (`title.principals` + `name.basics`)

---

## Установка и быстрый старт

### 1. Требования и окружение
- Python 3.12+

```bash
# Создать и активировать виртуальное окружение
python3 -m venv .venv
source .venv/bin/activate

# Установить зависимости
pip install -r requirements.txt
```

### 2. Недельный прокат (Box Office Mojo)
```bash
# Полный недельный ряд 1981-2020 -> data/processed/bom_weekly_1981_2020.csv (кэш в data/raw/bom_weekly/)
python3 scripts/crawl_bom_weekly.py
```

### 3. Финансовые метрики (The Numbers)
```bash
# Топ-100 профилей за каждый год 1982-2020 -> data/processed/the_numbers_profiles_1982_2020.csv
python3 scripts/crawl_the_numbers.py --start-year 1982 --end-year 2020 --top-n 100
```

### 4. Метаданные фильмов (IMDb)
```bash
# Полный датасет фильмов 1982-2020 -> data/processed/imdb_movies_1982_2020.csv
python3 scripts/crawl_imdb_full.py --min-year 1982 --max-year 2020
```