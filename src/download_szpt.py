"""
Скачивает недельные выпуски БНС «Индекс цен и средние цены на социально-значимые
продовольственные товары в Республике Казахстан» за 2022–2026.

Источник: https://stat.gov.kz/ru/industries/economy/prices/spreadsheets/?name=19060
Страница отдаёт весь список выпусков одним HTML (без пагинации): строка = ссылка
/api/iblock/element/{ID}/file/ru/ + название с датой «(на 25 ноября 2026г.)» или «(15.11.2022г.)».
Формат файла (xls или xlsx) определяется по Content-Type ответа.

Результат: data/raw/szpt_weekly/bns_szpt_weekly_ГГГГ-ММ-ДД.(xls|xlsx). Дата — «по состоянию на …»
из заголовка листа средних цен ВНУТРИ файла: в названии на сайте у части выпусков стоит дата
публикации (четверг), а не дата наблюдения (вторник), разница 1–2 дня.
Существующие файлы не перезаписываются: выпуск считается скачанным, если есть файл с датой
наблюдения за 0–3 дня до даты в названии на сайте (выпуски идут раз в 6–9 дней, путаницы нет).

Запуск: python src/download_szpt.py [--out DIR] [--limit N]

AI-assisted: see AI_USE entry A20; reviewed and tested by Майра, Айтуар.
"""

import argparse
import html
import io
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import requests

from prepare_szpt import find_sheets, sheet_date  # та же логика поиска листа и даты, что в разборе

BASE = "https://stat.gov.kz"
LIST_URL = BASE + "/ru/industries/economy/prices/spreadsheets/?name=19060"
FILE_URL = BASE + "/api/iblock/element/{id}/file/ru/"
OUT = Path("data/raw/szpt_weekly")
YEARS = range(2022, 2027)
HEADERS = {"User-Agent": "Mozilla/5.0 (research script)"}
PAUSE = 0.5  # секунды между запросами — не нагружаем сервер

MONTHS = {"января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6, "июля": 7,
          "августа": 8, "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12}
EXT = {"application/vnd.ms-excel": "xls",
       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx"}


def parse_title_date(title):
    """Дата «по состоянию на» из названия выпуска: «(на 25 ноября 2026г.)» или «(15.11.2022г.)»."""
    m = re.search(r"(\d{1,2})\s+([а-я]+)\s+(\d{4})", title)
    if m and m.group(2) in MONTHS:
        return date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)))
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", title)
    if m:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    raise ValueError(f"Не нашёл дату в названии: {title!r}")


def list_releases(session):
    """[(дата, id, название)] всех выпусков на странице, по возрастанию даты."""
    r = session.get(LIST_URL, timeout=60)
    r.raise_for_status()
    links = re.findall(r'<a href="/api/iblock/element/(\d+)/file/ru/">\s*(.*?)\s*</a>', r.text, re.S)
    out = {}
    for id_, raw in links:
        title = html.unescape(re.sub(r"\s+", " ", re.sub("<[^>]+>", "", raw))).strip()
        if "социально-значимые" not in title:
            continue
        d = parse_title_date(title)
        if d.year in YEARS:
            out[(d, id_)] = title
    if not out:
        sys.exit("На странице не найдено ни одного выпуска — проверьте разметку stat.gov.kz")
    return sorted((d, id_, t) for (d, id_), t in out.items())


def missing_weeks(dates):
    """Пропуски в недельном ряду: соседние выпуски дальше, чем на 8 дней."""
    gaps = []
    for a, b in zip(dates, dates[1:]):
        if (b - a).days > 8:
            d = a + timedelta(days=7)
            while (b - d).days >= 4:
                gaps.append(d)
                d += timedelta(days=7)
    return gaps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--limit", type=int, default=0, help="скачать только N выпусков (для проверки)")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    s = requests.Session()
    s.headers.update(HEADERS)
    releases = list_releases(s)
    dates = [d for d, _, _ in releases]
    if len(set(dates)) != len(dates):
        dup = sorted({d for d in dates if dates.count(d) > 1})
        sys.exit(f"Несколько выпусков с одной датой: {dup} — разберитесь вручную")
    print(f"Выпусков на странице за {YEARS.start}–{YEARS.stop - 1}: {len(releases)} "
          f"({dates[0]} … {dates[-1]})")

    todo = releases[:args.limit] if args.limit else releases
    have = {date.fromisoformat(m.group()) for f in args.out.glob("bns_szpt_weekly_*.xls*")
            if (m := re.search(r"\d{4}-\d{2}-\d{2}", f.name))}
    got, skipped, failed, shifted = 0, 0, [], []
    for d, id_, title in todo:
        if any(0 <= (d - h).days <= 3 for h in have):
            skipped += 1
            continue
        try:
            r = s.get(FILE_URL.format(id=id_), timeout=120)
            r.raise_for_status()
            ctype = r.headers.get("Content-Type", "").split(";")[0].strip()
            ext = EXT.get(ctype)
            if ext is None:  # запасной вариант — по сигнатуре файла
                ext = "xlsx" if r.content[:2] == b"PK" else "xls" if r.content[:4] == b"\xd0\xcf\x11\xe0" else None
            if ext is None:
                raise ValueError(f"неизвестный тип файла: {ctype!r}")
            obs = sheet_date(find_sheets(io.BytesIO(r.content))["price"][2])
            if not 0 <= (d - obs).days <= 3:
                raise ValueError(f"дата в файле {obs} далеко от даты на сайте {d}")
            if obs in have:
                raise ValueError(f"выпуск с датой наблюдения {obs} уже есть")
            if obs != d:
                shifted.append((d, obs))
            path = args.out / f"bns_szpt_weekly_{obs.isoformat()}.{ext}"
            tmp = path.with_suffix(path.suffix + ".part")
            tmp.write_bytes(r.content)
            tmp.rename(path)
            have.add(obs)
            got += 1
        except Exception as e:  # noqa: BLE001 — сообщаем и продолжаем
            failed.append((d, id_, str(e)))
        time.sleep(PAUSE)

    print(f"Скачано: {got}, уже были: {skipped}, ошибок: {len(failed)}")
    for d, id_, e in failed:
        print(f"  ОШИБКА {d} (id {id_}): {e}")
    if shifted:
        print(f"Дата на сайте ≠ дате наблюдения в файле ({len(shifted)}), имя — по файлу: "
              + ", ".join(f"{a}→{b}" for a, b in shifted))
    obs_dates = sorted(have)
    gaps = missing_weeks(obs_dates)
    first = obs_dates[0]
    print(f"Пропущенные недели внутри ряда ({len(gaps)}): " + (", ".join(map(str, gaps)) or "нет"))
    if first > date(YEARS.start, 1, 10):
        print(f"Ряд на странице начинается с {first}: недель {YEARS.start} года до этой даты нет в источнике.")


if __name__ == "__main__":
    main()
