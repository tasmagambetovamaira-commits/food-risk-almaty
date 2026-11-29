"""
Скачивает месячные средние розничные цены БНС на продукты по городам РК, 2016–2026.

Источник: https://stat.gov.kz/ru/industries/economy/prices/spreadsheets/ (периодичность «Месяц»):
  - name=27147 «Розничные цены на основные продовольственные товары в Республике Казахстан» — 2016–2022;
  - name=19087 «Розничные цены на отдельные товары и услуги в Республике Казахстан» — 2023–2026
    (продовольственные товары — лист «1»; разбор — src/prepare_retail.py).
Каждая страница отдаёт весь список одним HTML; месяц — из названия «(Декабрь 2022 года)».

Результат: data/raw/retail_monthly/bns_retail_food_ГГГГ-ММ.(xls|xlsx|rar).
  - 2016 — часть 2022 на сайте лежат в RAR-архивах: сохраняем архив как есть (байт в байт),
    распаковка — в src/prepare_retail.py;
  - декабрь 2022 — из обоих наименований: …_2022-12_food.xls и …_2022-12_goods_services.xlsx
    (проверка стыка источников).
Существующие файлы не перезаписываются. В конце — список пропущенных месяцев.

Запуск: python src/download_retail.py [--out DIR] [--only 2016-01 2022-12 ...]

AI-assisted: see AI_USE entry A20; reviewed and tested by Майра, Айтуар.
"""

import argparse
import html
import re
import sys
import time
from pathlib import Path

import requests

BASE = "https://stat.gov.kz"
LIST_URL = BASE + "/ru/industries/economy/prices/spreadsheets/?name={name}"
FILE_URL = BASE + "/api/iblock/element/{id}/file/ru/"
OUT = Path("data/raw/retail_monthly")
FOOD, GOODS = "27147", "19087"
SOURCES = {FOOD: (2016, 2022), GOODS: (2023, 2026)}   # годы, которые берём из каждого наименования
JUNCTION = "2022-12"                                  # этот месяц качаем из обоих
TITLE_KEY = {FOOD: "основные продовольственные товары в Республике Казахстан",
             GOODS: "отдельные товары и услуги в Республике Казахстан"}
HEADERS = {"User-Agent": "Mozilla/5.0 (research script)"}
PAUSE = 0.5

MONTHS = {"январ": 1, "феврал": 2, "март": 3, "апрел": 4, "май": 5, "мая": 5, "июн": 6, "июл": 7,
          "август": 8, "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12}
EXT = {"application/vnd.ms-excel": "xls",
       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
       "application/x-rar-compressed": "rar", "application/vnd.rar": "rar", "application/x-rar": "rar"}
MAGIC = [(b"PK\x03\x04", "xlsx"), (b"\xd0\xcf\x11\xe0", "xls"), (b"Rar!", "rar")]


def parse_month(title):
    """«…(Декабрь 2022 года)», «( июнь 2024 г.)», «(Октябрь 2022г.)» → '2022-12'."""
    m = re.search(r"\(\s*([А-Яа-яЁё]+)\s+(\d{4})", title)
    if not m:
        raise ValueError(f"нет месяца в названии: {title!r}")
    word = m.group(1).lower()
    mm = next((v for k, v in MONTHS.items() if word.startswith(k)), None)
    if mm is None:
        raise ValueError(f"не распознан месяц «{m.group(1)}» в {title!r}")
    return f"{m.group(2)}-{mm:02d}"


def list_files(session, name):
    """[(месяц 'ГГГГ-ММ', id, название)] из списка наименования."""
    r = session.get(LIST_URL.format(name=name), timeout=60)
    r.raise_for_status()
    out = []
    for raw_id, raw in re.findall(r'<div class="divTableCell">\s*<a href="/api/iblock/element/(\d+)/file/ru/">'
                                  r'\s*(.*?)\s*</a>', r.text, re.S):
        title = html.unescape(re.sub(r"\s+", " ", re.sub("<[^>]+>", "", raw))).strip()
        if TITLE_KEY[name] in title:
            out.append((parse_month(title), raw_id, title))
    if not out:
        sys.exit(f"Наименование {name}: на странице нет файлов — проверьте разметку stat.gov.kz")
    return out


def plan(session):
    """{(месяц, суффикс): (id, название, источник)} — что качать."""
    todo = {}
    for name, (y0, y1) in SOURCES.items():
        seen = {}
        for month, id_, title in list_files(session, name):
            if month in seen:
                sys.exit(f"Наименование {name}: месяц {month} встречается дважды (id {seen[month]} и {id_})")
            seen[month] = id_
            y = int(month[:4])
            if y0 <= y <= y1:
                todo[(month, "")] = (id_, title, name)
            if month == JUNCTION:
                todo[(month, "_food" if name == FOOD else "_goods_services")] = (id_, title, name)
        print(f"Наименование {name}: {len(seen)} файлов на сайте, берём {y0}–{y1}"
              + (f" и {JUNCTION}" if name == GOODS else ""))
    todo.pop((JUNCTION, ""), None)   # декабрь 2022 — только с суффиксами
    return todo


def missing_months(months):
    have = sorted(months)
    y, m = map(int, have[0].split("-"))
    last, gaps = have[-1], []
    while f"{y}-{m:02d}" <= last:
        if f"{y}-{m:02d}" not in months:
            gaps.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return gaps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--only", nargs="*", help="скачать только эти месяцы ГГГГ-ММ (для проверки)")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    s.headers.update(HEADERS)
    todo = plan(s)

    got, skipped, failed = 0, 0, []
    for (month, suffix), (id_, title, name) in sorted(todo.items()):
        if a.only and month not in a.only:
            continue
        stem = f"bns_retail_food_{month}{suffix}"
        if list(a.out.glob(stem + ".*")):
            skipped += 1
            continue
        try:
            r = s.get(FILE_URL.format(id=id_), timeout=180)
            r.raise_for_status()
            ext = EXT.get(r.headers.get("Content-Type", "").split(";")[0].strip())
            ext = ext or next((e for sig, e in MAGIC if r.content.startswith(sig)), None)
            if ext is None:
                raise ValueError(f"неизвестный тип файла: {r.headers.get('Content-Type')!r}")
            path = a.out / f"{stem}.{ext}"
            tmp = path.with_name(path.name + ".part")
            tmp.write_bytes(r.content)
            tmp.rename(path)
            got += 1
        except Exception as e:  # noqa: BLE001 — сообщаем и продолжаем
            failed.append((month, suffix, id_, str(e)))
        time.sleep(PAUSE)

    print(f"Скачано: {got}, уже были: {skipped}, ошибок: {len(failed)}")
    for month, suffix, id_, e in failed:
        print(f"  ОШИБКА {month}{suffix} (id {id_}): {e}")
    months = {m for m, _ in todo}
    gaps = missing_months(months)
    print(f"Месяцы на сайте: {min(months)} … {max(months)}; пропущенные ({len(gaps)}): " + (", ".join(gaps) or "нет"))


if __name__ == "__main__":
    main()
