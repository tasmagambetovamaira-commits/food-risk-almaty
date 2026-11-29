"""
D4. Скачивает источники балансов ресурсов и использования овощей в data/raw/balance/.

  а1  БНС «Баланс ресурсов и использования основных продуктов сельского хозяйства РК (2025 год)» — картофель
      2021–2025, тыс. тонн → bns_balance_potato_2021-2025.xlsx
  а2  БНС «Ресурсы и использование отдельных видов продукции (товаров) и сырья в РК (январь–сентябрь 2026)» —
      экспорт/импорт капусты, моркови, лука, картофеля, тонны → bns_balance_resources_use_2025-2026m09.xlsx
  в   БНС динамическая таблица «Экспорт и импорт продукции растениеводства» — ТН ВЭД 4 знака, 2015–2025 +
      январь–сентябрь 2026, тонны → bns_trade_plants_hs4_2015-2026m09.xls
  г   FAOSTAT Food Balances (bulk, Азия) — архив как есть + выборка строк по Казахстану
      → faostat_fbs_asia.zip, faostat_fbs_kaz_{годы}.csv
  б   МСХ РК, gov.kz «Прогноз балансов лука репчатого и картофеля» — HTML и PDF страницы:
      moa_balance_onion_potato_{дата публикации}.html/.pdf; перепечатка выпуска 29.10.2026 с gurk.kz
      (оригинал на gov.kz не найден ни в русской, ни в казахской ленте) — moa_secondary_balance_onion_potato_….
      Дата публикации берётся со страницы, не дата выгрузки.

Существующие файлы не перезаписываются. Ссылка и дата выгрузки каждого файла — data/raw/balance/sources.csv.
PDF печатается headless Chrome из сохранённого HTML (переменная CHROME, по умолчанию — Google Chrome на macOS);
страница-заглушка шлюза («доступ временно ограничен») считается ошибкой и не сохраняется.

Запуск: python src/download_balance.py [--out DIR]

AI-assisted: see AI_USE entry A22; reviewed and tested by Майра, Айтуар.
"""

import argparse
import csv
import io
import os
import re
import subprocess
import time
import zipfile
from datetime import date
from html import unescape
from pathlib import Path

import requests

OUT = Path("data/raw/balance")
API = "https://stat.gov.kz/api/iblock/element/{id}/file/ru/"
CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
TABLES = [  # (имя без расширения, ссылка, описание)
    ("bns_balance_potato_2021-2025", API.format(id=335599),
     "БНС: Баланс ресурсов и использования основных продуктов сельского хозяйства РК (2025 год)"),
    ("bns_balance_resources_use_2025-2026m09", API.format(id=355047),
     "БНС: Ресурсы и использование отдельных видов продукции (товаров) и сырья в РК (январь-сентябрь 2026)"),
    ("bns_trade_plants_hs4_2015-2026m09", API.format(id=4099),
     "БНС: динамическая таблица «Экспорт и импорт продукции растениеводства»"),
]
FAO_ZIP = ("faostat_fbs_asia", "https://bulks-faostat.fao.org/production/FoodBalanceSheets_E_Asia.zip",
           "FAOSTAT Food Balances (2010-), bulk, Asia")
PAGES = [  # (префикс, ссылка, описание)
    ("moa_balance_onion_potato", "https://www.gov.kz/memleket/entities/moa/press/news/details/1041861?lang=ru", "МСХ РК, gov.kz"),
    ("moa_balance_onion_potato", "https://www.gov.kz/memleket/entities/moa/press/news/details/1057427?lang=ru", "МСХ РК, gov.kz"),
    ("moa_balance_onion_potato", "https://www.gov.kz/memleket/entities/moa/press/news/details/1077804?lang=ru", "МСХ РК, gov.kz"),
    ("moa_balance_onion_potato", "https://www.gov.kz/memleket/entities/moa/press/news/details/1111895?lang=ru", "МСХ РК, gov.kz"),
    ("moa_secondary_balance_onion_potato",
     "https://gurk.kz/news/prognoz-balansov-luka-repchatogo-i-kartofelya-v-kazahstane-29-10-2026",
     "перепечатка выпуска МСХ РК на gurk.kz (оригинал на gov.kz не найден)"),
]
MONTHS = {"января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6, "июля": 7, "августа": 8,
          "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12,
          "Января": 1, "Февраля": 2, "Марта": 3, "Апреля": 4, "Мая": 5, "Июня": 6, "Июля": 7, "Августа": 8,
          "Сентября": 9, "Октября": 10, "Ноября": 11, "Декабря": 12}
EXT = {"application/vnd.ms-excel": "xls", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx"}


def page_date(html_text):
    """Дата публикации со страницы: «25 ноября 2025 12:07» (gov.kz) или «29 Октября 2026 года» (gurk.kz)."""
    txt = unescape(re.sub(r"\s+", " ", re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", html_text, flags=re.S)))
    m = (re.search(r"(\d{1,2}) ([А-Яа-я]+) (20\d\d) \d\d:\d\d", txt)
         or re.search(r"(\d{1,2}) ([А-Яа-я]+) (20\d\d) года", txt))
    if not m or m.group(2) not in MONTHS:
        raise ValueError("не нашёл дату публикации на странице")
    return date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)))


class _Resp:
    def __init__(self, content):
        self.content, self.text = content, content.decode("utf-8", errors="replace")


def get(s, url, timeout, tries=3):
    """gov.kz рвёт TLS-соединение с python-клиентом (WAF) — повторяем с паузой, затем пробуем curl."""
    for k in range(tries):
        try:
            r = s.get(url, timeout=timeout)
            r.raise_for_status()
            return r
        except requests.RequestException:
            time.sleep(5 * (k + 1))
    out = subprocess.run(["curl", "-sSfL", "-m", str(timeout), "-A", "Mozilla/5.0", url],
                         capture_output=True, check=True)
    return _Resp(out.stdout)


def html_to_pdf(html_path, pdf):
    """PDF печатаем из сохранённого HTML, а не повторным запросом к сайту (gov.kz блокирует частые запросы)."""
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--offline",
                    f"--print-to-pdf={pdf.resolve()}", html_path.resolve().as_uri()],
                   check=True, capture_output=True, timeout=180)


def log(a, name, url, what):
    p = a.out / "sources.csv"
    new = not p.exists()
    with p.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        if new:
            w.writerow(["file", "url", "downloaded", "description"])
        w.writerow([name, url, date.today().isoformat(), what])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0 (research script)"})
    done, have, failed = [], [], []

    for stem, url, what in TABLES:
        if list(a.out.glob(stem + ".xls*")):
            have.append(stem); continue
        try:
            r = s.get(url, timeout=180); r.raise_for_status()
            ext = EXT.get(r.headers.get("Content-Type", "").split(";")[0].strip()) or \
                ("xlsx" if r.content[:2] == b"PK" else "xls" if r.content[:4] == b"\xd0\xcf\x11\xe0" else None)
            if not ext:
                raise ValueError("не Excel")
            (a.out / f"{stem}.{ext}").write_bytes(r.content); log(a, f"{stem}.{ext}", url, what); done.append(f"{stem}.{ext}")
        except Exception as e:  # noqa: BLE001
            failed.append(f"{stem}: {e}")
        time.sleep(0.5)

    stem, url, what = FAO_ZIP
    zp = a.out / f"{stem}.zip"
    try:
        if zp.exists():
            have.append(zp.name)
        else:
            r = s.get(url, timeout=300); r.raise_for_status()
            zp.write_bytes(r.content); log(a, zp.name, url, what); done.append(zp.name)
        if not list(a.out.glob("faostat_fbs_kaz_*.csv")):
            with zipfile.ZipFile(zp) as z:
                main_csv = next(n for n in z.namelist() if re.fullmatch(r"FoodBalanceSheets_E_Asia\.csv", n))
                rows = list(csv.reader(io.TextIOWrapper(z.open(main_csv), encoding="latin-1")))
            hdr = rows[0]
            kaz = [r for r in rows[1:] if r[hdr.index("Area")] == "Kazakhstan"]
            if not kaz:
                raise ValueError("в архиве нет строк Kazakhstan")
            yrs = sorted(int(m.group(1)) for c in hdr if (m := re.fullmatch(r"Y(\d{4})", c)))   # широкий формат: Y2010…
            name = f"faostat_fbs_kaz_{yrs[0]}-{yrs[-1]}.csv"
            with (a.out / name).open("w", encoding="utf-8", newline="") as f:
                csv.writer(f, lineterminator="\n").writerows([hdr] + kaz)
            log(a, name, url + " :: " + main_csv, "строки Area = Kazakhstan из архива FAOSTAT (без изменений)")
            done.append(f"{name} ({len(kaz)} строк)")
    except Exception as e:  # noqa: BLE001
        failed.append(f"FAOSTAT: {e}")

    src = a.out / "sources.csv"
    known = {row["url"] for row in csv.DictReader(src.open(encoding="utf-8"))} if src.exists() else set()
    for prefix, url, what in PAGES:
        if url in known:          # уже сохранена: не дёргаем gov.kz ещё раз (он рвёт соединение при частых запросах)
            have.append(url); continue
        try:
            r = get(s, url, 120)
            if re.search(r"временно ограничен|support\.sts\.kz", r.text):
                raise ValueError("вместо страницы — заглушка Единого шлюза доступа к Интернету (IP временно заблокирован)")
            d = page_date(r.text)
            stem = f"{prefix}_{d.isoformat()}"
            if (a.out / f"{stem}.html").exists():
                have.append(stem); continue
            (a.out / f"{stem}.html").write_text(r.text, encoding="utf-8")
            pdf = a.out / f"{stem}.pdf"
            html_to_pdf(a.out / f"{stem}.html", pdf)
            log(a, f"{stem}.html", url, f"{what}; опубликовано {d}")
            log(a, f"{stem}.pdf", url, f"{what}; опубликовано {d}; PDF напечатан headless Chrome из сохранённого HTML")
            done.append(f"{stem}.html/.pdf (опубликовано {d})")
        except Exception as e:  # noqa: BLE001
            failed.append(f"{url}: {e}")
        time.sleep(10)

    print(f"Скачано {len(done)}, уже были {len(have)}, ошибок {len(failed)}")
    for x in done:
        print("  +", x)
    for x in failed:
        print("  ОШИБКА", x)


if __name__ == "__main__":
    main()
