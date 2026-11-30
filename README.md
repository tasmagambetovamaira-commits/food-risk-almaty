# food-risk-almaty
Food price risk in the off-season: forecast for Almaty stabilization fund
# Food price risk in the off-season (Almaty)

Прогноз роста цен на продукты в январе–апреле 2027 года
для решения стабфонда СПК «Алматы» о закупках и выпуске запасов.

Сайт: (появится на шаге 17)

## Как запустить
(появится по мере работы)

## Команда
- Майра и Айтуар
## Сайт

**Публичный URL:** https://tasmagambetovamaira-commits.github.io/food-risk-almaty/site/

Страницы:
- **Главная** (`index.html`) — ответ стабфонду, ключевые числа, история в пять шагов, шесть вопросов, ограничения.
- **Прогноз** (`forecast.html`) — весна 2027 против порога, замороженный прогноз на ноябрь (Reality Check), наукаст
  по недельным ценам (экспериментально), сравнение моделей, сценарий курса.
- **Продукты** (`products.html`) — четыре овоща и семь товаров: цены в тенге, прогноз весны, светофор цен, наукаст,
  лучшее правило, окупаемость.
- **Калькулятор** (`calculator.html`) — порог окупаемости закупки по стоимости хранения, ползунки.
- **Ценность** (`value.html`) — сколько стоили бы решения на прошлых вёснах, кривая ценности, города.
- **Методы** (`methods.html`) — данные, модели, проверка, решения и отклонения, ограничения.

Архитектура: код в `src/` пишет `model/artifact.json` (полный); `src/export_artifact.py` раскладывает его по
страницам в `site/data/core.js` + файл раздела. Сайт ничего не считает, кроме калькулятора (та же формула, что
`src/calculator.py`). Проверки сайта: `python tests/check_site.py` (размер страниц, числа вне артефакта) и
`python tests/check_calculator.py` (при запущенном `make serve`).

```bash
make update   # сырые данные -> обработка -> бэктест -> model/artifact.json
make serve    # открыть http://localhost:8000/site/
```

## Загрузка данных

Сырые данные скачиваются скриптами `src/download_*.py` в `data/raw/` (существующие файлы не перезаписываются),
разбираются скриптами `src/prepare_*.py` в `data/processed/`. Откуда каждый файл — `ledger/evidence_ledger.csv`
и `data/raw/balance/sources.csv`.

Скрипты обращаются к госсайтам (stat.gov.kz, gov.kz) с паузами; при частых запросах gov.kz временно блокирует IP
(вместо страницы приходит заглушка «доступ временно ограничен» — скрипт такую страницу не сохраняет).

«Талдау» скачивается без браузера, через его внутренний API (Update Drill — одна команда):

```bash
.venv/bin/python src/download_taldau.py --preset cpi_food --regions almaty,astana,shymkent
.venv/bin/python src/download_taldau.py --preset harvest_701275
# любой показатель: --index --period --measure --terms --dics --name (коды — src/taldau_api.py)
```

## Зависимости

- Python 3.11+ и пакеты из `requirements.txt`: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
- **bsdtar с поддержкой RAR (libarchive ≥ 3.6)** — для разбора месячных розничных цен D2 за 2016–2022:
  42 файла БНС лежат в RAR-архивах, `src/prepare_retail.py` распаковывает их во временную папку.
  Системный `bsdtar` на macOS (libarchive 3.5) такие архивы не читает: «Parsing filters is unsupported».
  Без нового bsdtar `src/prepare_retail.py` на чистом клоне падает на первом же файле 2016 года.

  Путь к bsdtar задаётся переменной `BSDTAR`; по умолчанию — `/opt/anaconda3/bin/bsdtar`, если он есть, иначе `bsdtar` из `PATH`.

  macOS (Homebrew; libarchive ставится keg-only, поэтому путь указываем явно):

  ```bash
  brew install libarchive
  export BSDTAR="$(brew --prefix libarchive)/bin/bsdtar"
  "$BSDTAR" --version          # должно быть libarchive 3.6 или новее
  .venv/bin/python src/prepare_retail.py
  ```

  Linux: `sudo apt install libarchive-tools` (пакет даёт `bsdtar`; в Ubuntu 22.04+ — libarchive 3.6+).
